"""
app/appointments/waitlist.py — P3-07

Waitlist service + FastAPI router mounted at /api/v1/waitlist.

Business rules:
  - One WAITING entry per patient per branch per preferred_date (enforced here)
  - Entries expire after 30 days automatically
  - When a cancellation frees a slot the Celery sweep matches waiting patients
    and notifies them via WhatsApp
"""
from __future__ import annotations

import datetime
import math
from datetime import timedelta, timezone
from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.appointment import Appointment, AppointmentStatus
from app.db.models.user import User, UserRole
from app.db.models.waitlist import WaitlistEntry, WaitlistStatus

# ── Type aliases ──────────────────────────────────────────────────────────────

BranchIdDep = Annotated[UUID, Depends(get_branch_id)]

# ── Schemas ───────────────────────────────────────────────────────────────────

class WaitlistCreateRequest(BaseModel):
    patient_id:     UUID
    doctor_id:      Optional[UUID] = None
    preferred_date: str            # ISO date string  e.g. "2026-06-01"
    preferred_time: Optional[str]  = None   # "10:00"
    treatment_type: Optional[str]  = None
    notes:          Optional[str]  = None


class WaitlistUpdateRequest(BaseModel):
    status: WaitlistStatus


class WaitlistEntryResponse(BaseModel):
    id:             UUID
    branch_id:      UUID
    patient_id:     UUID
    patient_name:   Optional[str]
    doctor_id:      Optional[UUID]
    doctor_name:    Optional[str]
    preferred_date: str
    preferred_time: Optional[str]
    treatment_type: Optional[str]
    notes:          Optional[str]
    status:         WaitlistStatus
    notified_at:    Optional[datetime.datetime]
    expires_at:     datetime.datetime
    created_at:     datetime.datetime


class WaitlistListResponse(BaseModel):
    items: list[WaitlistEntryResponse]
    total: int
    page:  int
    pages: int


# ── Helpers ───────────────────────────────────────────────────────────────────

def _to_response(e: WaitlistEntry) -> WaitlistEntryResponse:
    patient_name = None
    if hasattr(e, "patient") and e.patient:
        patient_name = getattr(e.patient, "full_name", None) or \
                       f"{e.patient.first_name} {e.patient.last_name}".strip()
    doctor_name = None
    if hasattr(e, "doctor") and e.doctor:
        doctor_name = e.doctor.full_name

    return WaitlistEntryResponse(
        id             = e.id,
        branch_id      = e.branch_id,
        patient_id     = e.patient_id,
        patient_name   = patient_name,
        doctor_id      = e.doctor_id,
        doctor_name    = doctor_name,
        preferred_date = e.preferred_date.isoformat() if e.preferred_date else "",
        preferred_time = e.preferred_time.strftime("%H:%M") if e.preferred_time else None,
        treatment_type = e.treatment_type,
        notes          = e.notes,
        status         = e.status,
        notified_at    = e.notified_at,
        expires_at     = e.expires_at,
        created_at     = e.created_at,
    )


_ALLOWED = [
    UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR,
    UserRole.FRONT_DESK,  UserRole.DOCTOR,
]

# ── Router ────────────────────────────────────────────────────────────────────

router = APIRouter(prefix="/waitlist", tags=["Waitlist"])


@router.post(
    "",
    response_model=WaitlistEntryResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*_ALLOWED))],
    summary="Add a patient to the waitlist",
)
async def add_to_waitlist(
    body:      WaitlistCreateRequest,
    branch_id: BranchIdDep,
    db:        AsyncSession = Depends(get_db),
    _:         User         = Depends(get_current_user),
):
    preferred = datetime.date.fromisoformat(body.preferred_date)

    # Enforce one active WAITING/NOTIFIED entry per patient per branch per date
    dup_stmt = select(WaitlistEntry).where(
        and_(
            WaitlistEntry.branch_id      == branch_id,
            WaitlistEntry.patient_id     == body.patient_id,
            WaitlistEntry.preferred_date == preferred,
            WaitlistEntry.status.in_([WaitlistStatus.WAITING, WaitlistStatus.NOTIFIED]),
        )
    )
    existing = (await db.execute(dup_stmt)).scalars().first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code":     "WAITLIST_DUPLICATE",
                "message":  "This patient already has an active waitlist entry for this date.",
                "entry_id": str(existing.id),
            },
        )

    preferred_time = None
    if body.preferred_time:
        preferred_time = datetime.time.fromisoformat(body.preferred_time)

    entry = WaitlistEntry(
        branch_id      = branch_id,
        patient_id     = body.patient_id,
        doctor_id      = body.doctor_id,
        preferred_date = preferred,
        preferred_time = preferred_time,
        treatment_type = body.treatment_type,
        notes          = body.notes,
        status         = WaitlistStatus.WAITING,
        expires_at     = datetime.datetime.now(timezone.utc) + timedelta(days=30),
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)

    result = await db.execute(
        select(WaitlistEntry)
        .options(selectinload(WaitlistEntry.patient), selectinload(WaitlistEntry.doctor))
        .where(WaitlistEntry.id == entry.id)
    )
    return _to_response(result.scalars().first())


@router.get(
    "",
    response_model=WaitlistListResponse,
    dependencies=[Depends(require_roles(*_ALLOWED))],
    summary="List waitlist entries for a branch",
)
async def list_waitlist(
    branch_id:     BranchIdDep,
    db:            AsyncSession = Depends(get_db),
    status_filter: Optional[WaitlistStatus] = Query(None, alias="status"),
    doctor_id:     Optional[UUID]           = Query(None),
    date:          Optional[str]            = Query(None, description="ISO date e.g. 2026-06-01"),
    page:          int                      = Query(1, ge=1),
    page_size:     int                      = Query(20, ge=1, le=100),
    _:             User                     = Depends(get_current_user),
):
    filters = [WaitlistEntry.branch_id == branch_id]
    if status_filter:
        filters.append(WaitlistEntry.status == status_filter)
    if doctor_id:
        filters.append(WaitlistEntry.doctor_id == doctor_id)
    if date:
        filters.append(WaitlistEntry.preferred_date == datetime.date.fromisoformat(date))

    count_stmt = select(func.count()).select_from(WaitlistEntry).where(and_(*filters))
    total = (await db.execute(count_stmt)).scalar_one()

    stmt = (
        select(WaitlistEntry)
        .options(selectinload(WaitlistEntry.patient), selectinload(WaitlistEntry.doctor))
        .where(and_(*filters))
        .order_by(WaitlistEntry.preferred_date.asc(), WaitlistEntry.created_at.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()

    return WaitlistListResponse(
        items = [_to_response(r) for r in rows],
        total = total,
        page  = page,
        pages = math.ceil(total / page_size) if total else 0,
    )


@router.get(
    "/{entry_id}",
    response_model=WaitlistEntryResponse,
    dependencies=[Depends(require_roles(*_ALLOWED))],
    summary="Get a single waitlist entry",
)
async def get_waitlist_entry(
    entry_id:  UUID,
    branch_id: BranchIdDep,
    db:        AsyncSession = Depends(get_db),
    _:         User         = Depends(get_current_user),
):
    result = await db.execute(
        select(WaitlistEntry)
        .options(selectinload(WaitlistEntry.patient), selectinload(WaitlistEntry.doctor))
        .where(WaitlistEntry.id == entry_id, WaitlistEntry.branch_id == branch_id)
    )
    entry = result.scalars().first()
    if not entry:
        raise HTTPException(status_code=404, detail="Waitlist entry not found")
    return _to_response(entry)


@router.patch(
    "/{entry_id}",
    response_model=WaitlistEntryResponse,
    dependencies=[Depends(require_roles(*_ALLOWED))],
    summary="Update waitlist entry status (e.g. CANCELLED, BOOKED)",
)
async def update_waitlist_entry(
    entry_id:  UUID,
    body:      WaitlistUpdateRequest,
    branch_id: BranchIdDep,
    db:        AsyncSession = Depends(get_db),
    _:         User         = Depends(get_current_user),
):
    result = await db.execute(
        select(WaitlistEntry)
        .options(selectinload(WaitlistEntry.patient), selectinload(WaitlistEntry.doctor))
        .where(WaitlistEntry.id == entry_id, WaitlistEntry.branch_id == branch_id)
    )
    entry = result.scalars().first()
    if not entry:
        raise HTTPException(status_code=404, detail="Waitlist entry not found")

    entry.status = body.status
    if body.status == WaitlistStatus.NOTIFIED:
        entry.notified_at = datetime.datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(entry)
    return _to_response(entry)


@router.post(
    "/notify-from-cancellation",
    status_code=202,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.FRONT_DESK))],
    summary="Trigger waitlist sweep after a slot becomes free",
)
async def notify_from_cancellation(
    branch_id:      BranchIdDep,
    appointment_id: UUID        = Query(..., description="The cancelled appointment whose slot is now free"),
    db:             AsyncSession = Depends(get_db),
    _:              User         = Depends(get_current_user),
):
    appt_result = await db.execute(
        select(Appointment).where(
            Appointment.id        == appointment_id,
            Appointment.branch_id == branch_id,
            Appointment.status    == AppointmentStatus.CANCELLED,
        )
    )
    appt = appt_result.scalars().first()
    if not appt:
        raise HTTPException(
            status_code=404,
            detail="Cancelled appointment not found in this branch",
        )

    try:
        from app.tasks.reminder_tasks import sweep_waitlist_for_slot
        sweep_waitlist_for_slot.delay(str(appointment_id), str(branch_id))
    except Exception:
        pass

    return {"status": "queued", "appointment_id": str(appointment_id)}
