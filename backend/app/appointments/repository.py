"""
AppointmentRepository — all DB access for the appointment domain.

Step 7 additions:
  - has_room_conflict()      — checks room double-booking
  - has_equipment_conflict() — checks equipment double-booking
  - create()                 — accepts room_id, equipment_id, deposit_amount
  - reschedule()             — propagates room_id, equipment_id

Redis slot lock pattern (unchanged):
  Key:  slot:{branch_id}:{date}:{doctor_id}:{HH:MM}
  TTL:  90 seconds
  NX:   set only if not exists
"""
from __future__ import annotations

import datetime
from typing import Optional
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy import and_, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.appointment import Appointment, AppointmentStatus
from app.db.models.user import User, UserRole

_INACTIVE = ["CANCELLED", "NO_SHOW"]


class AppointmentRepository:
    SLOT_LOCK_TTL = 90  # seconds

    def __init__(self, session: AsyncSession, redis: Redis) -> None:
        self._session = session
        self._redis   = redis

    # ── Redis slot locking ────────────────────────────────────────────────────

    def _slot_key(
        self,
        branch_id:  UUID,
        date:       datetime.date,
        start_time: datetime.time,
        doctor_id:  Optional[UUID] = None,
    ) -> str:
        doc = str(doctor_id) if doctor_id else "any"
        return f"slot:{branch_id}:{date.isoformat()}:{doc}:{start_time.strftime('%H:%M')}"

    async def acquire_slot_lock(
        self,
        branch_id:      UUID,
        date:           datetime.date,
        start_time:     datetime.time,
        appointment_id: UUID,
        doctor_id:      Optional[UUID] = None,
    ) -> bool:
        key    = self._slot_key(branch_id, date, start_time, doctor_id)
        result = await self._redis.set(key, str(appointment_id), nx=True, ex=self.SLOT_LOCK_TTL)
        return result is not None

    async def release_slot_lock(
        self,
        branch_id:  UUID,
        date:       datetime.date,
        start_time: datetime.time,
        doctor_id:  Optional[UUID] = None,
    ) -> None:
        key = self._slot_key(branch_id, date, start_time, doctor_id)
        await self._redis.delete(key)

    async def is_slot_locked(
        self,
        branch_id:  UUID,
        date:       datetime.date,
        start_time: datetime.time,
        doctor_id:  Optional[UUID] = None,
    ) -> bool:
        key = self._slot_key(branch_id, date, start_time, doctor_id)
        return bool(await self._redis.exists(key))

    # ── Queue token ───────────────────────────────────────────────────────────

    async def next_queue_token(self, branch_id: UUID, date: datetime.date) -> int:
        result = await self._session.execute(
            select(func.coalesce(func.max(Appointment.queue_token), 0))
            .where(
                and_(
                    Appointment.branch_id == branch_id,
                    Appointment.queue_date == date,
                    Appointment.status.notin_(_INACTIVE),
                )
            )
        )
        return result.scalar_one() + 1

    # ── Conflict checks (Step 7: 3-way) ──────────────────────────────────────

    async def has_conflict(
        self,
        branch_id:  UUID,
        date:       datetime.date,
        start_time: datetime.time,
        end_time:   datetime.time,
        doctor_id:  Optional[UUID] = None,
        exclude_id: Optional[UUID] = None,
    ) -> bool:
        """Doctor-slot conflict check (original)."""
        filters = [
            Appointment.branch_id        == branch_id,
            Appointment.appointment_date == date,
            Appointment.status.notin_(_INACTIVE),
            Appointment.start_time       < end_time,
            Appointment.end_time         > start_time,
        ]
        if doctor_id:
            filters.append(Appointment.doctor_id == doctor_id)
        if exclude_id:
            filters.append(Appointment.id != exclude_id)

        result = await self._session.execute(
            select(func.count()).select_from(Appointment).where(and_(*filters))
        )
        return result.scalar_one() > 0

    async def has_room_conflict(
        self,
        branch_id:  UUID,
        date:       datetime.date,
        start_time: datetime.time,
        end_time:   datetime.time,
        room_id:    UUID,
        exclude_id: Optional[UUID] = None,
    ) -> bool:
        """Room double-booking check (Step 7)."""
        filters = [
            Appointment.branch_id        == branch_id,
            Appointment.appointment_date == date,
            Appointment.room_id          == room_id,
            Appointment.status.notin_(_INACTIVE),
            Appointment.start_time       < end_time,
            Appointment.end_time         > start_time,
        ]
        if exclude_id:
            filters.append(Appointment.id != exclude_id)

        result = await self._session.execute(
            select(func.count()).select_from(Appointment).where(and_(*filters))
        )
        return result.scalar_one() > 0

    async def has_equipment_conflict(
        self,
        branch_id:    UUID,
        date:         datetime.date,
        start_time:   datetime.time,
        end_time:     datetime.time,
        equipment_id: UUID,
        exclude_id:   Optional[UUID] = None,
    ) -> bool:
        """Equipment double-booking check (Step 7)."""
        filters = [
            Appointment.branch_id        == branch_id,
            Appointment.appointment_date == date,
            Appointment.equipment_id     == equipment_id,
            Appointment.status.notin_(_INACTIVE),
            Appointment.start_time       < end_time,
            Appointment.end_time         > start_time,
        ]
        if exclude_id:
            filters.append(Appointment.id != exclude_id)

        result = await self._session.execute(
            select(func.count()).select_from(Appointment).where(and_(*filters))
        )
        return result.scalar_one() > 0

    # ── Staff helpers ─────────────────────────────────────────────────────────

    async def list_doctors(self, branch_id: UUID) -> list[User]:
        result = await self._session.execute(
            select(User)
            .where(User.branch_id == branch_id, User.role == UserRole.DOCTOR,
                   User.is_active.is_(True))
            .order_by(User.full_name)
        )
        return list(result.scalars().all())

    async def get_doctor_for_branch(self, doctor_id: UUID, branch_id: UUID) -> User | None:
        result = await self._session.execute(
            select(User).where(
                User.id == doctor_id, User.branch_id == branch_id,
                User.role == UserRole.DOCTOR, User.is_active.is_(True),
            )
        )
        return result.scalar_one_or_none()

    # ── State transitions ─────────────────────────────────────────────────────

    async def assign_doctor(self, appt: Appointment, doctor_id: UUID) -> Appointment:
        appt.doctor_id = doctor_id
        self._session.add(appt)
        await self._session.flush()
        return appt

    async def check_in(
        self, appt: Appointment, checked_in_by: UUID, arrival_notes: str | None = None
    ) -> Appointment:
        from datetime import datetime, timezone
        if appt.queue_token is None:
            appt.queue_token = await self.next_queue_token(appt.branch_id, appt.appointment_date)
            appt.queue_date  = appt.appointment_date
        appt.status        = AppointmentStatus.CHECKED_IN
        appt.checked_in_at = datetime.now(timezone.utc)
        appt.checked_in_by = checked_in_by
        appt.arrival_notes = arrival_notes
        self._session.add(appt)
        await self._session.flush()
        return appt

    async def start_consultation(self, appt: Appointment, started_by: UUID) -> Appointment:
        from datetime import datetime, timezone
        appt.status                   = AppointmentStatus.IN_PROGRESS
        appt.consultation_started_at  = datetime.now(timezone.utc)
        appt.consultation_started_by  = started_by
        self._session.add(appt)
        await self._session.flush()
        return appt

    # ── Create ────────────────────────────────────────────────────────────────

    async def create(
        self,
        *,
        branch_id:        UUID,
        patient_id:       UUID,
        appointment_date: datetime.date,
        start_time:       datetime.time,
        duration_minutes: int = 30,
        doctor_id:        Optional[UUID] = None,
        room_id:          Optional[UUID] = None,       # Step 7
        equipment_id:     Optional[UUID] = None,       # Step 7
        deposit_amount:   float = 0,                   # Step 7
        treatment_type:   Optional[str] = None,
        department:       Optional[str] = None,
        service_id:       Optional[UUID] = None,        # S19
        channel:          str = "WALK_IN",
        notes:            Optional[str] = None,
    ) -> Appointment:
        import datetime as dt
        end_dt   = (
            dt.datetime.combine(dt.date.today(), start_time)
            + dt.timedelta(minutes=duration_minutes)
        )
        token = await self.next_queue_token(branch_id, appointment_date)

        appt = Appointment(
            branch_id        = branch_id,
            patient_id       = patient_id,
            doctor_id        = doctor_id,
            room_id          = room_id,          # Step 7
            equipment_id     = equipment_id,     # Step 7
            deposit_amount   = deposit_amount,   # Step 7
            appointment_date = appointment_date,
            start_time       = start_time,
            end_time         = end_dt.time(),
            duration_minutes = duration_minutes,
            queue_token      = token,
            queue_date       = appointment_date,
            treatment_type   = treatment_type,
            department       = department,
            service_id       = service_id,                # S19
            channel          = channel,
            status           = AppointmentStatus.BOOKED,
            notes            = notes,
        )
        self._session.add(appt)
        await self._session.flush()
        return appt

    # ── Read ──────────────────────────────────────────────────────────────────

    async def get_by_id(
        self, appt_id: UUID, branch_id: Optional[UUID] = None
    ) -> Optional[Appointment]:
        stmt = (
            select(Appointment)
            .options(
                selectinload(Appointment.patient),
                selectinload(Appointment.doctor),
                selectinload(Appointment.room),       # Step 7
                selectinload(Appointment.equipment),  # Step 7
            )
            .where(Appointment.id == appt_id)
        )
        if branch_id:
            stmt = stmt.where(Appointment.branch_id == branch_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_appointments(
        self,
        *,
        branch_id:  Optional[UUID],
        page:       int = 1,
        page_size:  int = 20,
        date:       Optional[datetime.date] = None,
        date_from:  Optional[datetime.date] = None,
        date_to:    Optional[datetime.date] = None,
        doctor_id:  Optional[UUID] = None,
        patient_id: Optional[UUID] = None,
        status:     Optional[str]  = None,
    ) -> tuple[list[Appointment], int]:
        stmt = (
            select(Appointment)
            .options(
                selectinload(Appointment.patient),
                selectinload(Appointment.doctor),
                selectinload(Appointment.room),
                selectinload(Appointment.equipment),
            )
        )
        count_stmt = select(func.count()).select_from(Appointment)

        filters = []
        if branch_id:
            filters.append(Appointment.branch_id == branch_id)
        # `date` is the legacy single-day filter and wins over a range
        # if both are supplied — the frontend never sends both.
        if date:
            filters.append(Appointment.appointment_date == date)
        else:
            if date_from:
                filters.append(Appointment.appointment_date >= date_from)
            if date_to:
                filters.append(Appointment.appointment_date <= date_to)
        if doctor_id:
            filters.append(Appointment.doctor_id == doctor_id)
        if patient_id:
            filters.append(Appointment.patient_id == patient_id)
        if status:
            filters.append(Appointment.status == status)

        if filters:
            stmt       = stmt.where(and_(*filters))
            count_stmt = count_stmt.where(and_(*filters))

        total  = (await self._session.execute(count_stmt)).scalar_one()
        offset = (page - 1) * page_size
        stmt   = stmt.order_by(
            Appointment.appointment_date.desc(), Appointment.start_time
        ).offset(offset).limit(page_size)

        result = await self._session.execute(stmt)
        return list(result.scalars().all()), total

    async def get_queue(self, branch_id: UUID, date: datetime.date) -> list[Appointment]:
        result = await self._session.execute(
            select(Appointment)
            .options(
                selectinload(Appointment.patient),
                selectinload(Appointment.doctor),
                selectinload(Appointment.room),
            )
            .where(
                and_(
                    Appointment.branch_id == branch_id,
                    Appointment.queue_date == date,
                    Appointment.status.notin_(_INACTIVE),
                )
            )
            .order_by(Appointment.queue_token)
        )
        return list(result.scalars().all())

    # ── Update ────────────────────────────────────────────────────────────────

    async def transition_status(
        self,
        appt:                Appointment,
        new_status:          str,
        cancellation_reason: Optional[str] = None,
    ) -> Appointment:
        appt.status = new_status
        if cancellation_reason:
            appt.cancellation_reason = cancellation_reason
        await self._session.flush()
        return appt

    async def reschedule(
        self,
        original:         Appointment,
        *,
        appointment_date: datetime.date,
        start_time:       datetime.time,
        duration_minutes: int,
        doctor_id:        Optional[UUID] = None,
        room_id:          Optional[UUID] = None,
        equipment_id:     Optional[UUID] = None,
        notes:            Optional[str]  = None,
    ) -> Appointment:
        import datetime as dt
        end_dt = (
            dt.datetime.combine(dt.date.today(), start_time)
            + dt.timedelta(minutes=duration_minutes)
        )
        token = await self.next_queue_token(original.branch_id, appointment_date)

        original.status              = "CANCELLED"
        original.cancellation_reason = "Rescheduled"
        await self._session.flush()

        new_appt = Appointment(
            branch_id        = original.branch_id,
            patient_id       = original.patient_id,
            doctor_id        = doctor_id    or original.doctor_id,
            room_id          = room_id      or original.room_id,       # Step 7
            equipment_id     = equipment_id or original.equipment_id,  # Step 7
            appointment_date = appointment_date,
            start_time       = start_time,
            end_time         = end_dt.time(),
            duration_minutes = duration_minutes,
            queue_token      = token,
            queue_date       = appointment_date,
            treatment_type   = original.treatment_type,
            service_id       = original.service_id,                     # S19
            department       = original.department,
            channel          = original.channel,
            status           = AppointmentStatus.BOOKED,
            notes            = notes or original.notes,
            rescheduled_from = original.id,
        )
        self._session.add(new_appt)
        await self._session.flush()
        return new_appt

    # ── Reminder query ────────────────────────────────────────────────────────

    async def get_appointments_for_reminder(
        self, window_start: datetime.datetime, window_end: datetime.datetime
    ) -> list[Appointment]:
        result = await self._session.execute(
            select(Appointment)
            .options(
                selectinload(Appointment.patient),
                selectinload(Appointment.branch),   # P2-10: needed for branch_name in message
                selectinload(Appointment.doctor),   # P2-10: needed for doctor_name in message
            )
            .where(
                and_(
                    Appointment.status == "CONFIRMED",
                    func.cast(
                        func.concat(
                            Appointment.appointment_date.cast(text("text")),
                            " ",
                            Appointment.start_time.cast(text("text")),
                        ),
                        text("timestamp"),
                    ).between(window_start, window_end),
                )
            )
        )
        return list(result.scalars().all())
