"""
Customer Appointments API — Step C5.
Mounted under /api/v1/customer/appointments/*

Endpoints:
  GET  /              → Paginated list of the customer's appointments (all statuses)
  GET  /{id}          → Single appointment detail
  POST /{id}/cancel   → Cancel a BOOKED or CONFIRMED appointment
  POST /{id}/check-in → Self check-in on the day of a BOOKED/CONFIRMED appointment
"""
from __future__ import annotations

import math
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.customer.deps import get_current_customer
from app.core.database import get_db
from app.core.redis_client import get_redis
from app.db.models.appointment import Appointment, AppointmentStatus
from app.db.models.customer import Customer
from app.db.models.customer_patient import CustomerPatient
from app.db.models.patient import Patient
from app.db.models.user import User

router = APIRouter(prefix="/appointments", tags=["Customer — Appointments"])

# ── Statuses the customer can cancel ──────────────────────────────────────────
CANCELLABLE = {AppointmentStatus.BOOKED, AppointmentStatus.CONFIRMED}

# ── Statuses the customer can self check-in from ──────────────────────────────
CHECKINABLE = {AppointmentStatus.BOOKED, AppointmentStatus.CONFIRMED}

# ── Schemas ───────────────────────────────────────────────────────────────────

class DoctorSnippet(BaseModel):
    id:        UUID
    full_name: str

    model_config = {"from_attributes": True}


class AppointmentItem(BaseModel):
    id:               UUID
    appointment_date: str          # "2026-04-20"
    start_time:       str          # "10:00"
    end_time:         str          # "10:30"
    treatment_type:   Optional[str]
    department:       Optional[str]
    status:           str
    doctor:           Optional[DoctorSnippet]
    service_id:       Optional[UUID]   # S21 — enables the in-place reschedule slot picker
    duration_minutes: Optional[int]    # S21
    notes:            Optional[str]
    queue_token:      Optional[int]
    prep_instructions: Optional[str]  # P2-12
    aftercare_notes:   Optional[str]  # P2-13

    model_config = {"from_attributes": True}


class AppointmentListResponse(BaseModel):
    items:     List[AppointmentItem]
    total:     int
    page:      int
    page_size: int
    pages:     int


class RescheduleIn(BaseModel):
    # ISO-8601 slot start, e.g. "2026-04-20T10:30:00" — as returned by
    # GET /customer/booking/slots (the SlotOut.slot_datetime field).
    slot_datetime: str


# ── Helpers ───────────────────────────────────────────────────────────────────

def _fmt_time(t) -> str:
    """Convert time object or string to HH:MM."""
    if t is None:
        return "--:--"
    if hasattr(t, "strftime"):
        return t.strftime("%H:%M")
    return str(t)[:5]


def _to_item(a: Appointment) -> AppointmentItem:
    doctor_obj = a.__dict__.get("doctor")
    return AppointmentItem(
        id               = a.id,
        appointment_date = a.appointment_date.isoformat() if a.appointment_date else "",
        start_time       = _fmt_time(a.start_time),
        end_time         = _fmt_time(a.end_time),
        treatment_type   = a.treatment_type,
        department       = a.department,
        status           = a.status.value if hasattr(a.status, "value") else str(a.status),
        doctor           = DoctorSnippet(
                               id=doctor_obj.id,
                               full_name=doctor_obj.full_name,
                           ) if doctor_obj else None,
        service_id       = a.service_id,
        duration_minutes = a.duration_minutes,
        notes            = a.notes or None,
        queue_token      = a.queue_token,
        prep_instructions = a.prep_instructions or None,  # P2-12
        aftercare_notes   = a.aftercare_notes or None,    # P2-13
    )


async def _get_linked_patient_ids(db: AsyncSession, customer: Customer) -> list[UUID]:
    """Return every patient-record UUID linked to this customer.

    A customer may be a patient at more than one branch (the patients
    table has a composite (branch_id, phone) index, not a unique phone
    constraint). The old implementation did
    ``SELECT Patient WHERE phone = customer.phone LIMIT 1`` which
    arbitrarily picked ONE branch's row — meaning appointments at
    every OTHER branch were invisible to the customer app.

    P1-07 fixed that by adding ``customer_patients`` (join table).
    This helper reads from it; the list may be empty (brand-new
    customer), one-element (single-branch customer), or many-element
    (multi-branch customer).
    """
    result = await db.execute(
        select(CustomerPatient.patient_id).where(CustomerPatient.customer_id == customer.id)
    )
    return [row[0] for row in result.all()]


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get(
    "",
    response_model=AppointmentListResponse,
    summary="List customer's appointments",
)
async def list_my_appointments(
    tab:       str = Query("upcoming", pattern="^(upcoming|past|all)$"),
    page:      int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    db:        AsyncSession  = Depends(get_db),
    customer:  Customer      = Depends(get_current_customer),
):
    """
    Returns appointments for the logged-in customer.
    - tab=upcoming  → BOOKED, CONFIRMED, CHECKED_IN, IN_PROGRESS (sorted soonest first)
    - tab=past      → COMPLETED, CANCELLED, NO_SHOW (sorted most-recent first)
    - tab=all       → everything (sorted most-recent first)
    """
    patient_ids = await _get_linked_patient_ids(db, customer)
    if not patient_ids:
        return AppointmentListResponse(items=[], total=0, page=1, page_size=page_size, pages=0)

    # ── Build base query ──────────────────────────────────────────────────────
    base_q = (
        select(Appointment)
        .options(selectinload(Appointment.doctor))
        .where(Appointment.patient_id.in_(patient_ids))
    )

    UPCOMING_STATUSES = [
        AppointmentStatus.BOOKED,
        AppointmentStatus.CONFIRMED,
        AppointmentStatus.CHECKED_IN,
        AppointmentStatus.IN_PROGRESS,
    ]
    PAST_STATUSES = [
        AppointmentStatus.COMPLETED,
        AppointmentStatus.CANCELLED,
        AppointmentStatus.NO_SHOW,
    ]

    if tab == "upcoming":
        base_q = base_q.where(Appointment.status.in_(UPCOMING_STATUSES))
        base_q = base_q.order_by(
            Appointment.appointment_date.asc(),
            Appointment.start_time.asc(),
        )
    elif tab == "past":
        base_q = base_q.where(Appointment.status.in_(PAST_STATUSES))
        base_q = base_q.order_by(
            Appointment.appointment_date.desc(),
            Appointment.start_time.desc(),
        )
    else:
        base_q = base_q.order_by(
            Appointment.appointment_date.desc(),
            Appointment.start_time.desc(),
        )

    # ── Count total ───────────────────────────────────────────────────────────
    count_result = await db.execute(base_q)
    all_items    = count_result.scalars().all()
    total        = len(all_items)
    pages        = max(1, math.ceil(total / page_size))

    # ── Paginate in-memory (simple for typical appointment counts) ────────────
    offset     = (page - 1) * page_size
    page_items = all_items[offset : offset + page_size]

    return AppointmentListResponse(
        items     = [_to_item(a) for a in page_items],
        total     = total,
        page      = page,
        page_size = page_size,
        pages     = pages,
    )


@router.get(
    "/{appt_id}",
    response_model=AppointmentItem,
    summary="Get single appointment detail",
)
async def get_my_appointment(
    appt_id:  UUID,
    db:       AsyncSession = Depends(get_db),
    customer: Customer     = Depends(get_current_customer),
):
    patient_ids = await _get_linked_patient_ids(db, customer)
    if not patient_ids:
        raise HTTPException(status_code=404, detail="Appointment not found")

    result = await db.execute(
        select(Appointment)
        .options(selectinload(Appointment.doctor))
        .where(
            and_(
                Appointment.id == appt_id,
                Appointment.patient_id.in_(patient_ids),
            )
        )
    )
    appt = result.scalars().first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")

    return _to_item(appt)


@router.post(
    "/{appt_id}/cancel",
    response_model=AppointmentItem,
    summary="Cancel an upcoming appointment",
)
async def cancel_my_appointment(
    appt_id:  UUID,
    db:       AsyncSession = Depends(get_db),
    customer: Customer     = Depends(get_current_customer),
):
    """
    Only BOOKED or CONFIRMED appointments may be cancelled by the customer.
    CHECKED_IN / IN_PROGRESS require staff action.
    """
    patient_ids = await _get_linked_patient_ids(db, customer)
    if not patient_ids:
        raise HTTPException(status_code=404, detail="Appointment not found")

    result = await db.execute(
        select(Appointment)
        .options(selectinload(Appointment.doctor))
        .where(
            and_(
                Appointment.id == appt_id,
                Appointment.patient_id.in_(patient_ids),
            )
        )
    )
    appt = result.scalars().first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")

    if appt.status not in CANCELLABLE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel an appointment with status '{appt.status.value}'. "
                   "Only BOOKED or CONFIRMED appointments can be cancelled.",
        )

    appt.status = AppointmentStatus.CANCELLED
    await db.commit()
    await db.refresh(appt)

    return _to_item(appt)


@router.post(
    "/{appt_id}/check-in",
    response_model=AppointmentItem,
    summary="Self check-in on the day of the appointment",
)
async def check_in_my_appointment(
    appt_id:  UUID,
    db:       AsyncSession = Depends(get_db),
    customer: Customer     = Depends(get_current_customer),
):
    """
    Customer-facing self check-in (kiosk / arrival flow).

    Guards:
      * Appointment must belong to a patient linked to this customer.
      * Must be checked in on the appointment date (no early/late-day
        self check-in). Server date is used; clinics run in a single
        IST timezone so this matches the on-prem reception clock.
      * Status must be BOOKED or CONFIRMED. CHECKED_IN is treated as a
        no-op success (idempotent — double-tap on arrival is harmless).
        Any later status (IN_PROGRESS / COMPLETED / CANCELLED / NO_SHOW)
        requires front-desk handling.

    On success the appointment transitions to CHECKED_IN and is granted
    the next queue token for its branch+date — the same token logic the
    front-desk check-in uses, so a self-checked-in patient slots into the
    queue board identically. ``checked_in_by`` is left NULL to mark a
    self check-in (the column is nullable, FK ON DELETE SET NULL).
    """
    import datetime as _dt

    patient_ids = await _get_linked_patient_ids(db, customer)
    if not patient_ids:
        raise HTTPException(status_code=404, detail="Appointment not found")

    result = await db.execute(
        select(Appointment)
        .options(selectinload(Appointment.doctor))
        .where(
            and_(
                Appointment.id == appt_id,
                Appointment.patient_id.in_(patient_ids),
            )
        )
    )
    appt = result.scalars().first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")

    # Idempotent: already checked in → return current state.
    if appt.status == AppointmentStatus.CHECKED_IN:
        return _to_item(appt)

    if appt.status not in CHECKINABLE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot check in an appointment with status "
                   f"'{appt.status.value}'. Please see the front desk.",
        )

    if appt.appointment_date != _dt.date.today():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Self check-in is only available on the day of your appointment.",
        )

    # Assign the next queue token for this branch+date (mirrors the
    # front-desk check-in path) if one isn't already set.
    if appt.queue_token is None:
        next_token = await db.scalar(
            select(func.coalesce(func.max(Appointment.queue_token), 0) + 1).where(
                and_(
                    Appointment.branch_id == appt.branch_id,
                    Appointment.appointment_date == appt.appointment_date,
                )
            )
        )
        appt.queue_token = int(next_token or 1)
        if hasattr(appt, "queue_date"):
            appt.queue_date = appt.appointment_date

    appt.status        = AppointmentStatus.CHECKED_IN
    appt.checked_in_at  = _dt.datetime.now(_dt.timezone.utc)
    appt.checked_in_by  = None  # self check-in (no staff actor)
    if hasattr(appt, "arrival_notes"):
        appt.arrival_notes = "Self check-in (customer app)"

    await db.commit()
    await db.refresh(appt)

    return _to_item(appt)


@router.post(
    "/{appt_id}/reschedule",
    response_model=AppointmentItem,
    summary="Move an upcoming appointment to a new time slot",
)
async def reschedule_my_appointment(
    appt_id:  UUID,
    body:     RescheduleIn,
    db:       AsyncSession = Depends(get_db),
    redis     = Depends(get_redis),
    customer: Customer     = Depends(get_current_customer),
):
    """
    Customer self-reschedule, in place — replaces the S18 "route to booking
    wizard" fallback for appointments that carry a ``service_id`` (S19).

    Reuses the same machinery as the staff reschedule for full parity:
      * ``AppointmentRepository.has_conflict`` validates the new slot is free
        for the appointment's doctor (excluding this appointment itself).
      * ``AppointmentRepository.reschedule`` performs the clone-move — the
        original is marked CANCELLED ("Rescheduled") and a new BOOKED
        appointment is created with ``rescheduled_from`` set, a fresh queue
        token, and the same patient / doctor / service / branch. This keeps
        analytics and the reschedule audit trail consistent across staff and
        customer flows.

    Guards: ownership (linked patient), status BOOKED/CONFIRMED, slot at least
    15 minutes out and within 90 days. The doctor is kept the same — changing
    practitioner stays a front-desk action.
    """
    import datetime as _dt
    from app.appointments.repository import AppointmentRepository

    patient_ids = await _get_linked_patient_ids(db, customer)
    if not patient_ids:
        raise HTTPException(status_code=404, detail="Appointment not found")

    result = await db.execute(
        select(Appointment)
        .options(selectinload(Appointment.doctor))
        .where(and_(Appointment.id == appt_id, Appointment.patient_id.in_(patient_ids)))
    )
    appt = result.scalars().first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")

    if appt.status not in CANCELLABLE:  # same set: only upcoming appts can move
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot reschedule an appointment with status "
                   f"'{appt.status.value}'. Please contact the clinic.",
        )

    try:
        new_dt = _dt.datetime.fromisoformat(body.slot_datetime)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid slot_datetime. Use ISO-8601.")

    now = _dt.datetime.now()
    if new_dt <= now + _dt.timedelta(minutes=15):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Please choose a time at least 15 minutes from now.",
        )
    if new_dt.date() > now.date() + _dt.timedelta(days=90):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Appointments can only be booked up to 90 days ahead.",
        )

    duration  = appt.duration_minutes or 30
    new_date  = new_dt.date()
    new_start = new_dt.time()
    new_end   = (new_dt + _dt.timedelta(minutes=duration)).time()

    repo = AppointmentRepository(db, redis)

    if appt.doctor_id and await repo.has_conflict(
        branch_id=appt.branch_id, date=new_date,
        start_time=new_start, end_time=new_end,
        doctor_id=appt.doctor_id, exclude_id=appt.id,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That time is no longer available — please pick another slot.",
        )

    new_appt = await repo.reschedule(
        appt,
        appointment_date=new_date,
        start_time=new_start,
        duration_minutes=duration,
    )
    await db.commit()

    reloaded = await db.execute(
        select(Appointment)
        .options(selectinload(Appointment.doctor))
        .where(Appointment.id == new_appt.id)
    )
    return _to_item(reloaded.scalars().first())
