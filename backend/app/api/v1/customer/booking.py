"""
Customer Booking API — Step C4 + P2-04.
Mounted under /api/v1/customer/booking/*

Browse endpoints (doctors, slots, lock) are public — no auth needed.
The final POST /  requires a valid customer JWT.

Flow (no deposit):
  GET  /doctors?branch_id=&service_id=   → list available doctors
  GET  /slots?doctor_id=&service_id=&date=YYYY-MM-DD → time slots
  POST /slots/lock                       → hold a slot for 5 min (no deposit)
                                           or 15 min (deposit required)
  POST /                                 → confirm booking → BookingOut (confirmed)

Flow (deposit required, P2-04):
  GET  /doctors  (same)
  GET  /slots    (same)
  POST /slots/lock           → SlotLockOut (TTL extended to settings.DEPOSIT_SLOT_LOCK_TTL_SECONDS)
  POST /                     → BookingDepositOut {appointment_id, order_id, …}
  [customer pays in app]
  GET  /{appointment_id}/deposit-status → DepositStatusOut  (polls until CONFIRMED)
  [webhook fires → Celery task flips appointment BOOKED → CONFIRMED]

P2-04 changes:
  - Service.deposit_type is checked; FIXED/PERCENT triggers deposit path.
  - Deposit amount is computed via _compute_deposit_amount().
  - Appointment is persisted with deposit_amount set but deposit_paid=False.
  - A PaymentIntent is created via PaymentIntentService.
  - Slot lock TTL for deposit flows is 15 min (settings.DEPOSIT_SLOT_LOCK_TTL_SECONDS).
  - New response schema BookingDepositOut returned when deposit required.
  - New endpoint GET /{appointment_id}/deposit-status for frontend polling.
  - BookingIn accepts optional idempotency_key for safe retries.
"""
from __future__ import annotations

import hashlib
import random
import string
import uuid
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, field_validator
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.customer.deps import get_current_customer
from app.core.config import settings
from app.core.database import get_db
from app.core.redis_client import get_redis
from app.db.models.appointment import Appointment, AppointmentStatus, BookingChannel
from app.db.models.branch import Branch
from app.db.models.customer_patient import CustomerPatient
from app.db.models.patient import Patient
from app.db.models.payment_intent import PaymentIntentStatus
from app.db.models.service import DepositType, Service
from app.db.models.user import User, UserRole
from app.services.payment_intent_service import PaymentIntentService

router = APIRouter(prefix="/booking", tags=["Customer — Booking"])

# ─── Constants ────────────────────────────────────────────────────────────────
# Slot-lock TTLs live in app.core.config.settings so they can be tuned per
# environment. See SLOT_LOCK_TTL_SECONDS / DEPOSIT_SLOT_LOCK_TTL_SECONDS.
SLOT_LOCK_PREFIX      = "hasta:slot_lock"
BUSINESS_OPEN         = time(9, 0)
BUSINESS_CLOSE        = time(19, 0)

# Roles that can be booked as practitioners
BOOKABLE_ROLES = [UserRole.DOCTOR, UserRole.BRANCH_MGR, UserRole.SUPER_ADMIN]


# ─── Deposit helpers ──────────────────────────────────────────────────────────

def _compute_deposit_amount(svc: Service) -> Decimal:
    """
    Return the deposit amount in rupees for the given service.

    NONE    → Decimal("0")
    FIXED   → svc.deposit_value (exact rupees)
    PERCENT → svc.price × (deposit_value / 100), rounded to paise (HALF_UP)
    """
    deposit_type = DepositType(svc.deposit_type) if svc.deposit_type else DepositType.NONE

    if deposit_type == DepositType.NONE:
        return Decimal("0")

    if deposit_type == DepositType.FIXED:
        return Decimal(str(svc.deposit_value))

    # PERCENT
    pct = Decimal(str(svc.deposit_value)) / Decimal("100")
    amount = Decimal(str(svc.price)) * pct
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _requires_deposit(svc: Service) -> bool:
    deposit_type = DepositType(svc.deposit_type) if svc.deposit_type else DepositType.NONE
    return deposit_type != DepositType.NONE


# ─── Schemas ──────────────────────────────────────────────────────────────────

class DoctorOut(BaseModel):
    id:               UUID
    full_name:        str
    # P2-06: real specialization from DB; falls back to role-derived label
    specialization:   Optional[str] = None
    bio:              Optional[str] = None
    years_experience: Optional[int] = None
    photo_url:        Optional[str] = None
    languages:        Optional[str] = None  # comma-separated codes e.g. "en,ml,hi"

    model_config = {"from_attributes": True}


class SlotOut(BaseModel):
    slot_time:          str    # "09:30"
    slot_datetime:      str    # "2026-04-18T09:30:00"
    available:          bool
    deposit_required:   bool = False    # P2-04: informs the frontend
    deposit_amount:     Optional[Decimal] = None


class SlotLockIn(BaseModel):
    doctor_id:     UUID
    slot_datetime: str
    service_id:    Optional[UUID] = None  # P2-04: needed to set correct TTL


class SlotLockOut(BaseModel):
    lock_token:         str
    expires_in_seconds: int
    deposit_required:   bool = False     # P2-04: tells frontend whether to show Checkout
    deposit_amount:     Optional[Decimal] = None


class BookingIn(BaseModel):
    service_id:      UUID
    branch_id:       UUID
    doctor_id:       UUID
    slot_datetime:   str
    patient_name:    str
    patient_phone:   str
    patient_email:   Optional[str] = None
    notes:           Optional[str] = None
    idempotency_key: Optional[str] = None  # P2-04: safe retry on deposit flows

    @field_validator("patient_name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name is required")
        return v

    @field_validator("patient_phone")
    @classmethod
    def phone_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Phone is required")
        return v


class BookingOut(BaseModel):
    """Returned when no deposit is required — booking is immediately CONFIRMED."""
    booking_id:           UUID
    reference:            str
    service_name:         str
    branch_name:          str
    doctor_name:          str
    appointment_datetime: str
    patient_name:         str
    status:               str
    deposit_required:     bool = False  # always False in this path


class BookingDepositOut(BaseModel):
    """
    Returned when a deposit IS required (P2-04).

    The appointment is BOOKED (not CONFIRMED) until the webhook fires after
    the customer completes payment through Razorpay Checkout. The frontend
    should display the Razorpay Checkout modal using razorpay_order_id and
    then poll GET /{appointment_id}/deposit-status until status == 'CONFIRMED'.
    """
    booking_id:           UUID
    reference:            str
    service_name:         str
    branch_name:          str
    doctor_name:          str
    appointment_datetime: str
    patient_name:         str
    status:               str          # always 'BOOKED' at this point

    # Razorpay Checkout parameters
    deposit_required:     bool = True
    deposit_amount:       Decimal
    razorpay_key_id:      str           # public key — safe to send to frontend
    razorpay_order_id:    str
    payment_intent_id:    UUID
    slot_expires_in:      int           # seconds until slot lock expires


class DepositStatusOut(BaseModel):
    """Polling response for GET /{appointment_id}/deposit-status."""
    appointment_id: UUID
    status:         str          # BOOKED | CONFIRMED | CANCELLED
    deposit_paid:   bool
    message:        str


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _slot_key(doctor_id: UUID, slot_dt: str) -> str:
    return f"{SLOT_LOCK_PREFIX}:{doctor_id}:{slot_dt}"


def _booking_reference(appt_id: UUID) -> str:
    return hashlib.sha256(f"hasta-{appt_id}".encode()).hexdigest()[:8].upper()


def _generate_hac_code() -> str:
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
    return f"HAC-{suffix}"


def _parse_slot_dt(slot_datetime: str) -> datetime:
    try:
        return datetime.fromisoformat(slot_datetime)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid slot_datetime format. Use ISO-8601.")


def _receipt(appointment_id: UUID) -> str:
    """Razorpay receipt — max 40 chars, unique per appointment."""
    return f"dep-{str(appointment_id)[:35]}"


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/doctors", response_model=List[DoctorOut], summary="Doctors available at a branch")
async def list_doctors(
    branch_id:  UUID = Query(...),
    service_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
):
    branch = await db.get(Branch, branch_id)
    if not branch or not branch.is_active:
        raise HTTPException(status_code=404, detail="Branch not found")

    svc = await db.get(Service, service_id)
    if not svc or not svc.is_active:
        raise HTTPException(status_code=404, detail="Service not found")

    q = (
        select(User)
        .where(
            and_(
                User.branch_id == branch_id,
                User.is_active.is_(True),
                User.role.in_(BOOKABLE_ROLES),
            )
        )
        .order_by(User.full_name)
    )
    result = await db.execute(q)
    users = result.scalars().all()

    return [
        DoctorOut(
            id=u.id,
            full_name=u.full_name,
            # P2-06: use the real specialization field if set; fall back to
            # role-derived label so existing records still render something.
            specialization=(
                u.specialization
                or u.role.value.replace("_", " ").title()
            ),
            bio=u.bio,
            years_experience=u.years_experience,
            photo_url=u.photo_url,
            languages=u.languages,
        )
        for u in users
    ]


@router.get("/slots", response_model=List[SlotOut], summary="Available time slots for a doctor")
async def list_slots(
    doctor_id:  UUID = Query(...),
    service_id: UUID = Query(...),
    slot_date:  date = Query(..., alias="date"),
    db:    AsyncSession = Depends(get_db),
    redis = Depends(get_redis),
):
    today = datetime.now().date()
    if slot_date < today:
        raise HTTPException(status_code=400, detail="Date cannot be in the past")
    if slot_date > today + timedelta(days=90):
        raise HTTPException(status_code=400, detail="Cannot book more than 90 days ahead")

    doctor = await db.get(User, doctor_id)
    if not doctor or not doctor.is_active:
        raise HTTPException(status_code=404, detail="Doctor not found")

    svc = await db.get(Service, service_id)
    if not svc or not svc.is_active:
        raise HTTPException(status_code=404, detail="Service not found")

    deposit_req = _requires_deposit(svc)
    deposit_amt = _compute_deposit_amount(svc) if deposit_req else None

    appt_q = select(Appointment).where(
        and_(
            Appointment.doctor_id == doctor_id,
            Appointment.appointment_date == slot_date,
            Appointment.status.notin_([AppointmentStatus.CANCELLED, AppointmentStatus.NO_SHOW]),
        )
    )
    appt_result = await db.execute(appt_q)
    booked = appt_result.scalars().all()

    pattern = f"{SLOT_LOCK_PREFIX}:{doctor_id}:{slot_date.isoformat()}*"
    locked_keys = await redis.keys(pattern)
    locked_iso_set = set()
    for key in locked_keys:
        parts = key.split(":", 3)
        if len(parts) == 4:
            locked_iso_set.add(parts[3])

    duration = timedelta(minutes=svc.duration_minutes)
    now = datetime.now()
    slots: list[SlotOut] = []

    current_dt = datetime.combine(slot_date, BUSINESS_OPEN)
    end_of_day  = datetime.combine(slot_date, BUSINESS_CLOSE)

    while current_dt + duration <= end_of_day:
        slot_end_dt  = current_dt + duration
        slot_start_t = current_dt.time()
        slot_end_t   = slot_end_dt.time()

        if current_dt <= now + timedelta(minutes=15):
            current_dt += duration
            continue

        has_conflict = any(
            not (slot_end_t <= a.start_time or slot_start_t >= a.end_time)
            for a in booked
            if a.start_time and a.end_time
        )
        is_locked = current_dt.isoformat() in locked_iso_set

        slots.append(SlotOut(
            slot_time=current_dt.strftime("%H:%M"),
            slot_datetime=current_dt.isoformat(),
            available=not has_conflict and not is_locked,
            deposit_required=deposit_req,
            deposit_amount=deposit_amt,
        ))
        current_dt += duration

    return slots


@router.post("/slots/lock", response_model=SlotLockOut, summary="Hold a slot")
async def lock_slot(
    payload: SlotLockIn,
    db:    AsyncSession = Depends(get_db),
    redis = Depends(get_redis),
):
    """
    Lock a slot for the customer while they fill in booking details.

    TTL is extended to 15 min when the service requires a deposit, giving
    the customer time to complete the Razorpay Checkout flow.
    P2-04: service_id is now accepted (optional for backwards compatibility)
    to determine the correct TTL and inform the frontend about deposit.
    """
    deposit_req = False
    deposit_amt = None
    ttl = settings.SLOT_LOCK_TTL_SECONDS

    if payload.service_id:
        svc = await db.get(Service, payload.service_id)
        if svc and svc.is_active and _requires_deposit(svc):
            deposit_req = True
            deposit_amt = _compute_deposit_amount(svc)
            ttl = settings.DEPOSIT_SLOT_LOCK_TTL_SECONDS

    key   = _slot_key(payload.doctor_id, payload.slot_datetime)
    token = str(uuid.uuid4())

    set_ok = await redis.set(key, token, ex=ttl, nx=True)
    if not set_ok:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Slot is currently held by another user. Please choose a different time.",
        )

    return SlotLockOut(
        lock_token=token,
        expires_in_seconds=ttl,
        deposit_required=deposit_req,
        deposit_amount=deposit_amt,
    )


@router.post(
    "/",
    status_code=status.HTTP_201_CREATED,
    summary="Confirm appointment booking",
    response_model=BookingOut | BookingDepositOut,
)
async def create_booking(
    payload: BookingIn,
    db:    AsyncSession = Depends(get_db),
    redis = Depends(get_redis),
    customer = Depends(get_current_customer),
):
    """
    Book an appointment.

    No deposit required → returns BookingOut, appointment immediately CONFIRMED.
    Deposit required    → returns BookingDepositOut with a Razorpay order_id.
                          Frontend must launch Razorpay Checkout modal.
                          Appointment stays BOOKED until webhook confirms payment.
    """
    # ── Validate entities ──────────────────────────────────────────────────────
    svc = await db.get(Service, payload.service_id)
    if not svc or not svc.is_active:
        raise HTTPException(status_code=400, detail="Invalid service")

    branch = await db.get(Branch, payload.branch_id)
    if not branch or not branch.is_active:
        raise HTTPException(status_code=400, detail="Invalid branch")

    doctor = await db.get(User, payload.doctor_id)
    if not doctor or not doctor.is_active or doctor.branch_id != payload.branch_id:
        raise HTTPException(status_code=400, detail="Invalid doctor selection")

    # ── Parse slot datetime ────────────────────────────────────────────────────
    slot_dt       = _parse_slot_dt(payload.slot_datetime)
    slot_date     = slot_dt.date()
    slot_start_t  = slot_dt.time()
    slot_end_t    = (slot_dt + timedelta(minutes=svc.duration_minutes)).time()

    if slot_dt <= datetime.now() + timedelta(minutes=15):
        raise HTTPException(status_code=400, detail="Selected time slot is no longer available")

    # ── DB conflict check ──────────────────────────────────────────────────────
    conflict_q = select(Appointment).where(
        and_(
            Appointment.doctor_id == payload.doctor_id,
            Appointment.appointment_date == slot_date,
            Appointment.status.notin_([AppointmentStatus.CANCELLED, AppointmentStatus.NO_SHOW]),
            Appointment.start_time < slot_end_t,
            Appointment.end_time   > slot_start_t,
        )
    )
    conflict_result = await db.execute(conflict_q)
    if conflict_result.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This slot was just taken. Please select another time.",
        )

    # ── Upsert patient (match by phone) ───────────────────────────────────────
    patient_q = select(Patient).where(
        and_(Patient.phone == payload.patient_phone.strip(), Patient.branch_id == payload.branch_id)
    ).limit(1)
    patient_result = await db.execute(patient_q)
    patient = patient_result.scalars().first()

    if not patient:
        parts      = payload.patient_name.strip().split(" ", 1)
        first_name = parts[0]
        last_name  = parts[1] if len(parts) > 1 else "-"

        for _ in range(10):
            hac = _generate_hac_code()
            existing = await db.execute(select(Patient).where(Patient.hac_code == hac))
            if not existing.scalars().first():
                break

        patient = Patient(
            branch_id=payload.branch_id,
            hac_code=hac,
            first_name=first_name,
            last_name=last_name,
            phone=payload.patient_phone.strip(),
            email=payload.patient_email or None,
        )
        db.add(patient)
        await db.flush()

    # ── Ensure customer ↔ patient link (P1-07) ────────────────────────────────
    link_exists = await db.execute(
        select(CustomerPatient).where(
            and_(
                CustomerPatient.customer_id == customer.id,
                CustomerPatient.patient_id  == patient.id,
            )
        )
    )
    if not link_exists.scalars().first():
        db.add(CustomerPatient(
            customer_id=customer.id,
            patient_id=patient.id,
            link_source="booking_flow",
        ))
        await db.flush()

    # ── Determine deposit requirement (P2-04) ─────────────────────────────────
    deposit_required = _requires_deposit(svc)
    deposit_amount   = _compute_deposit_amount(svc) if deposit_required else Decimal("0")

    # ── Create appointment ─────────────────────────────────────────────────────
    appointment = Appointment(
        branch_id        = payload.branch_id,
        patient_id       = patient.id,
        doctor_id        = payload.doctor_id,
        appointment_date = slot_date,
        start_time       = slot_start_t,
        end_time         = slot_end_t,
        duration_minutes = svc.duration_minutes,
        treatment_type   = svc.name,
        service_id       = svc.id,                 # S19
        channel          = BookingChannel.WEB,
        # Deposit flow: appointment stays BOOKED until payment captured.
        # No-deposit flow: immediately CONFIRMED.
        status           = AppointmentStatus.BOOKED,
        notes            = payload.notes or "",
        deposit_amount   = deposit_amount,
        deposit_paid     = False,
        # P2-12: snapshot prep instructions so they're always available
        # even if the service content changes later.
        prep_instructions = svc.preparation_notes,
        # P2-13: snapshot aftercare notes at booking time
        aftercare_notes   = svc.aftercare_notes,
    )
    db.add(appointment)
    await db.flush()   # need appointment.id for the PaymentIntent

    # ── No deposit path ────────────────────────────────────────────────────────
    if not deposit_required:
        appointment.status = AppointmentStatus.CONFIRMED
        await db.commit()
        await db.refresh(appointment)

        lock_key = _slot_key(payload.doctor_id, payload.slot_datetime)
        await redis.delete(lock_key)

        # P2-12: fire booking confirmation WhatsApp (best-effort, non-blocking)
        try:
            from app.tasks.reminder_tasks import send_booking_confirmation_task
            send_booking_confirmation_task.delay(str(appointment.id))
        except Exception:
            pass  # never block the response on a notification failure

        return BookingOut(
            booking_id           = appointment.id,
            reference            = _booking_reference(appointment.id),
            service_name         = svc.name,
            branch_name          = branch.name,
            doctor_name          = doctor.full_name,
            appointment_datetime = slot_dt.strftime("%d %b %Y at %I:%M %p"),
            patient_name         = patient.full_name,
            status               = appointment.status.value,
            deposit_required     = False,
        )

    # ── Deposit path (P2-04) ──────────────────────────────────────────────────
    # Create a Razorpay order. If this fails (network / misconfiguration), the
    # whole transaction rolls back — the appointment row is NOT committed.
    # The customer can safely retry; idempotency_key prevents duplicate orders.
    intent_service = PaymentIntentService(db=db)

    # Build a stable idempotency key from the payload if not explicitly provided.
    # Using appointment.id is the safest anchor — it's already flushed.
    idempotency_key = (
        payload.idempotency_key
        or f"appt-deposit-{appointment.id}"
    )

    intent = await intent_service.create_for_appointment_deposit(
        branch_id=payload.branch_id,
        appointment_id=appointment.id,
        customer_id=customer.id,
        patient_id=patient.id,
        amount=deposit_amount,
        receipt=_receipt(appointment.id),
        idempotency_key=idempotency_key,
    )

    await db.commit()
    await db.refresh(appointment)

    # Do NOT delete the Redis slot lock here — the slot stays locked until
    # the webhook confirms payment (or the 15-min TTL expires, releasing it).

    return BookingDepositOut(
        booking_id           = appointment.id,
        reference            = _booking_reference(appointment.id),
        service_name         = svc.name,
        branch_name          = branch.name,
        doctor_name          = doctor.full_name,
        appointment_datetime = slot_dt.strftime("%d %b %Y at %I:%M %p"),
        patient_name         = patient.full_name,
        status               = appointment.status.value,
        deposit_required     = True,
        deposit_amount       = deposit_amount,
        razorpay_key_id      = settings.RAZORPAY_KEY_ID,
        razorpay_order_id    = intent.gateway_order_id,
        payment_intent_id    = intent.id,
        slot_expires_in      = settings.DEPOSIT_SLOT_LOCK_TTL_SECONDS,
    )


@router.get(
    "/{appointment_id}/deposit-status",
    response_model=DepositStatusOut,
    summary="Poll deposit payment status",
)
async def get_deposit_status(
    appointment_id: UUID,
    db: AsyncSession = Depends(get_db),
    customer = Depends(get_current_customer),
):
    """
    Frontend polls this endpoint after launching Razorpay Checkout.

    Returns the current appointment status so the frontend knows when to
    show the 'Booking confirmed' screen. The webhook handler (payment_tasks)
    transitions the appointment to CONFIRMED asynchronously — typical latency
    is under 5 seconds after payment, but the frontend should poll with
    exponential backoff up to ~2 minutes.

    Only the owning customer can poll (via CustomerPatient link check).
    """
    appt = await db.get(Appointment, appointment_id)
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found")

    # Verify this customer owns this appointment.
    link_q = await db.execute(
        select(CustomerPatient).where(
            and_(
                CustomerPatient.customer_id == customer.id,
                CustomerPatient.patient_id  == appt.patient_id,
            )
        )
    )
    if not link_q.scalars().first():
        raise HTTPException(status_code=403, detail="Not authorised to view this appointment")

    status_messages = {
        AppointmentStatus.BOOKED:    "Awaiting payment confirmation",
        AppointmentStatus.CONFIRMED: "Booking confirmed — your appointment is set",
        AppointmentStatus.CANCELLED: "Booking was cancelled",
    }

    return DepositStatusOut(
        appointment_id = appt.id,
        status         = appt.status.value,
        deposit_paid   = appt.deposit_paid,
        message        = status_messages.get(appt.status, appt.status.value),
    )
