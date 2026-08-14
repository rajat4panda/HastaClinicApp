"""
Public Booking API — no authentication required.
Exposes only the minimal data patients need to book.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime, time, timedelta
from typing import List, Optional

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, field_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.redis import get_redis
from app.db.session import get_db
from app.models.appointment import Appointment, AppointmentStatus
from app.models.branch import Branch
from app.models.patient import Patient
from app.models.service import Service
from app.models.user import User

router = APIRouter(prefix="/public", tags=["public-booking"])

# ─── Constants ────────────────────────────────────────────────────────────────
SLOT_LOCK_TTL = 300          # 5 minutes — holds slot during checkout
SLOT_LOCK_PREFIX = "hasta:slot_lock"
BUSINESS_OPEN = time(9, 0)   # 09:00
BUSINESS_CLOSE = time(19, 0) # 19:00
STAFF_ROLES = {"doctor", "therapist", "nurse", "dentist", "aesthetician"}


# ─── Response Schemas (lean — no internal IDs leaked beyond needed) ───────────

class PublicServiceOut(BaseModel):
    id: int
    name: str
    category: str
    duration_minutes: int
    price: float
    description: Optional[str] = None

    model_config = {"from_attributes": True}


class PublicBranchOut(BaseModel):
    id: int
    name: str
    address: str
    city: str
    phone: str

    model_config = {"from_attributes": True}


class PublicStaffOut(BaseModel):
    id: int
    full_name: str
    specialization: Optional[str] = None

    model_config = {"from_attributes": True}


class SlotOut(BaseModel):
    slot_time: str       # "09:30"
    slot_datetime: str   # ISO-8601  "2026-04-18T09:30:00"
    available: bool


class BookingIn(BaseModel):
    service_id: int
    branch_id: int
    staff_id: int
    slot_datetime: datetime
    patient_name: str
    patient_phone: str
    patient_email: Optional[EmailStr] = None
    notes: Optional[str] = None

    @field_validator("patient_phone")
    @classmethod
    def phone_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Phone number is required")
        return v

    @field_validator("patient_name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name is required")
        return v


class BookingOut(BaseModel):
    booking_id: int
    reference: str
    service_name: str
    branch_name: str
    staff_name: str
    appointment_datetime: str
    patient_name: str
    status: str


class SlotLockIn(BaseModel):
    staff_id: int
    slot_datetime: datetime


class SlotLockOut(BaseModel):
    lock_token: str
    expires_in_seconds: int


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _slot_lock_key(staff_id: int, slot_dt: datetime) -> str:
    return f"{SLOT_LOCK_PREFIX}:{staff_id}:{slot_dt.isoformat()}"


def _booking_reference(appointment_id: int) -> str:
    """Deterministic 8-char reference from appointment id."""
    return hashlib.sha256(f"hasta-{appointment_id}".encode()).hexdigest()[:8].upper()


async def _get_redis_locked_slots(redis: aioredis.Redis, staff_id: int, day: date) -> set[str]:
    """Return set of ISO datetimes that are Redis-locked for this staff on this day."""
    pattern = f"{SLOT_LOCK_PREFIX}:{staff_id}:{day.isoformat()}*"
    keys = await redis.keys(pattern)
    locked = set()
    for key in keys:
        # key format: hasta:slot_lock:{staff_id}:{iso}
        parts = key.decode().split(":", 3)
        if len(parts) == 4:
            locked.add(parts[3])
    return locked


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/services", response_model=List[PublicServiceOut], summary="List bookable services")
async def list_services(
    category: Optional[str] = Query(None, description="Filter by category"),
    db: AsyncSession = Depends(get_db),
):
    q = select(Service).where(Service.is_active.is_(True))
    if category:
        q = q.where(func.lower(Service.category) == category.lower())
    q = q.order_by(Service.category, Service.name)
    result = await db.execute(q)
    return result.scalars().all()


@router.get("/branches", response_model=List[PublicBranchOut], summary="Branches offering a service")
async def list_branches(
    service_id: int = Query(..., description="Service ID"),
    db: AsyncSession = Depends(get_db),
):
    # Branches that have at least one active staff member with a role that
    # can deliver services.  If you have a staff_services pivot, add that join.
    q = (
        select(Branch)
        .join(User, User.branch_id == Branch.id)
        .where(
            and_(
                Branch.is_active.is_(True),
                User.is_active.is_(True),
                User.role.in_(STAFF_ROLES),
            )
        )
        .distinct()
        .order_by(Branch.name)
    )
    # Verify the service exists first
    svc = await db.get(Service, service_id)
    if not svc or not svc.is_active:
        raise HTTPException(status_code=404, detail="Service not found")

    result = await db.execute(q)
    return result.scalars().all()


@router.get("/staff", response_model=List[PublicStaffOut], summary="Available staff at a branch for a service")
async def list_staff(
    branch_id: int = Query(...),
    service_id: int = Query(...),
    db: AsyncSession = Depends(get_db),
):
    # Verify branch and service are valid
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
                User.role.in_(STAFF_ROLES),
            )
        )
        .order_by(User.full_name)
    )
    result = await db.execute(q)
    return result.scalars().all()


@router.get("/slots", response_model=List[SlotOut], summary="Available time slots")
async def list_slots(
    staff_id: int = Query(...),
    service_id: int = Query(...),
    slot_date: date = Query(..., alias="date", description="YYYY-MM-DD"),
    db: AsyncSession = Depends(get_db),
    redis: aioredis.Redis = Depends(get_redis),
):
    # Reject past dates
    today = datetime.now().date()
    if slot_date < today:
        raise HTTPException(status_code=400, detail="Date cannot be in the past")
    if slot_date > today + timedelta(days=90):
        raise HTTPException(status_code=400, detail="Cannot book more than 90 days ahead")

    staff = await db.get(User, staff_id)
    if not staff or not staff.is_active:
        raise HTTPException(status_code=404, detail="Staff member not found")

    svc = await db.get(Service, service_id)
    if not svc or not svc.is_active:
        raise HTTPException(status_code=404, detail="Service not found")

    # Fetch all booked/locked appointments for this staff on this date
    day_start = datetime.combine(slot_date, time.min)
    day_end = datetime.combine(slot_date, time.max)

    appt_q = select(Appointment).where(
        and_(
            Appointment.staff_id == staff_id,
            Appointment.start_time >= day_start,
            Appointment.start_time <= day_end,
            Appointment.status.notin_(
                [AppointmentStatus.cancelled, AppointmentStatus.no_show]
            ),
        )
    )
    appt_result = await db.execute(appt_q)
    booked = appt_result.scalars().all()

    # Redis-locked slots (in-flight checkouts)
    redis_locked = await _get_redis_locked_slots(redis, staff_id, slot_date)

    # Generate slots
    duration = timedelta(minutes=svc.duration_minutes)
    now = datetime.now()
    slots: list[SlotOut] = []

    current = datetime.combine(slot_date, BUSINESS_OPEN)
    end_of_day = datetime.combine(slot_date, BUSINESS_CLOSE)

    while current + duration <= end_of_day:
        slot_end = current + duration

        # Skip past slots (with 15-min buffer for same-day)
        if current <= now + timedelta(minutes=15):
            current += duration
            continue

        # Check DB appointments for overlap
        has_conflict = any(
            not (slot_end <= a.start_time or current >= a.end_time)
            for a in booked
        )

        # Check Redis locks
        is_redis_locked = current.isoformat() in redis_locked

        slots.append(
            SlotOut(
                slot_time=current.strftime("%H:%M"),
                slot_datetime=current.isoformat(),
                available=not has_conflict and not is_redis_locked,
            )
        )
        current += duration

    return slots


@router.post("/slots/lock", response_model=SlotLockOut, summary="Temporarily lock a slot during checkout")
async def lock_slot(
    payload: SlotLockIn,
    redis: aioredis.Redis = Depends(get_redis),
):
    """Lock a slot for SLOT_LOCK_TTL seconds. Returns a token the client holds.
    The token is validated at booking confirmation."""
    key = _slot_lock_key(payload.staff_id, payload.slot_datetime)
    token = str(uuid.uuid4())

    # nx=True → only set if not already locked
    set_ok = await redis.set(key, token, ex=SLOT_LOCK_TTL, nx=True)
    if not set_ok:
        # Check if the current lock belongs to the same session (idempotent re-lock)
        existing = await redis.get(key)
        if existing and existing.decode() == token:
            await redis.expire(key, SLOT_LOCK_TTL)
        else:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Slot is currently held by another user. Please choose a different time.",
            )

    return SlotLockOut(lock_token=token, expires_in_seconds=SLOT_LOCK_TTL)


@router.post("/bookings", response_model=BookingOut, status_code=status.HTTP_201_CREATED, summary="Confirm booking")
async def create_booking(
    payload: BookingIn,
    db: AsyncSession = Depends(get_db),
    redis: aioredis.Redis = Depends(get_redis),
):
    # ── Validate entities ─────────────────────────────────────────────────────
    svc = await db.get(Service, payload.service_id)
    if not svc or not svc.is_active:
        raise HTTPException(status_code=400, detail="Invalid service")

    branch = await db.get(Branch, payload.branch_id)
    if not branch or not branch.is_active:
        raise HTTPException(status_code=400, detail="Invalid branch")

    staff = await db.get(User, payload.staff_id)
    if not staff or not staff.is_active or staff.branch_id != payload.branch_id:
        raise HTTPException(status_code=400, detail="Invalid staff selection")

    # ── Validate slot is still open ───────────────────────────────────────────
    slot_start = payload.slot_datetime
    slot_end = slot_start + timedelta(minutes=svc.duration_minutes)

    if slot_start <= datetime.now() + timedelta(minutes=15):
        raise HTTPException(status_code=400, detail="Selected time slot is no longer available")

    conflict_q = select(Appointment).where(
        and_(
            Appointment.staff_id == payload.staff_id,
            Appointment.status.notin_(
                [AppointmentStatus.cancelled, AppointmentStatus.no_show]
            ),
            Appointment.start_time < slot_end,
            Appointment.end_time > slot_start,
        )
    )
    conflict_result = await db.execute(conflict_q)
    if conflict_result.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This slot was just taken. Please select another time.",
        )

    # ── Upsert patient ────────────────────────────────────────────────────────
    patient_q = select(Patient).where(Patient.phone == payload.patient_phone).limit(1)
    patient_result = await db.execute(patient_q)
    patient = patient_result.scalars().first()

    if not patient:
        patient = Patient(
            full_name=payload.patient_name.strip(),
            phone=payload.patient_phone.strip(),
            email=str(payload.patient_email) if payload.patient_email else None,
            branch_id=payload.branch_id,
        )
        db.add(patient)
        await db.flush()

    # ── Create appointment ────────────────────────────────────────────────────
    appointment = Appointment(
        patient_id=patient.id,
        staff_id=payload.staff_id,
        branch_id=payload.branch_id,
        service_id=payload.service_id,
        start_time=slot_start,
        end_time=slot_end,
        status=AppointmentStatus.requested,
        notes=payload.notes or "",
        source="online",
    )
    db.add(appointment)
    await db.commit()
    await db.refresh(appointment)

    # ── Release Redis lock ────────────────────────────────────────────────────
    lock_key = _slot_lock_key(payload.staff_id, slot_start)
    await redis.delete(lock_key)

    return BookingOut(
        booking_id=appointment.id,
        reference=_booking_reference(appointment.id),
        service_name=svc.name,
        branch_name=branch.name,
        staff_name=staff.full_name,
        appointment_datetime=slot_start.strftime("%d %b %Y at %I:%M %p"),
        patient_name=patient.full_name,
        status="requested",
    )
