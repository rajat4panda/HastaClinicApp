"""
AppointmentService — orchestrates booking, state transitions, rescheduling.

Step 7 changes:
  - book()        now checks room + equipment conflicts (3-way)
  - reschedule()  propagates room_id / equipment_id
  - _appt_to_response() serialises room + equipment snippets
"""
from __future__ import annotations

import datetime
import math
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.appointments.repository import AppointmentRepository
from app.appointments.schemas import (
    ALLOWED_TRANSITIONS,
    AppointmentCreateRequest,
    AppointmentListResponse,
    AppointmentResponse,
    QueueBoardResponse,
    QueueEntry,
    RescheduleRequest,
    StatusTransitionRequest,
    AssignDoctorRequest,
    CheckInRequest,
    StartConsultationResponse,
    DoctorSnippet,
    PatientSnippet,
    RoomSnippet,
    EquipmentSnippet,
)
from app.db.models.appointment import Appointment, AppointmentStatus
from app.db.models.user import User, UserRole


# ── Serialisation helper ──────────────────────────────────────────────────────

def _appt_to_response(a: Appointment) -> AppointmentResponse:
    patient   = a.__dict__.get("patient")
    doctor    = a.__dict__.get("doctor")
    room      = a.__dict__.get("room")
    equipment = a.__dict__.get("equipment")

    return AppointmentResponse(
        id               = a.id,
        branch_id        = a.branch_id,
        patient_id       = a.patient_id,
        doctor_id        = a.doctor_id,
        room_id          = a.room_id,
        equipment_id     = a.equipment_id,
        appointment_date = a.appointment_date,
        start_time       = a.start_time,
        end_time         = a.end_time,
        duration_minutes = a.duration_minutes,
        queue_token      = a.queue_token,
        queue_date       = a.queue_date,
        treatment_type   = a.treatment_type,
        department       = a.department,
        channel          = str(a.channel.value) if hasattr(a.channel, "value") else str(a.channel),
        status           = str(a.status.value)  if hasattr(a.status,  "value") else str(a.status),
        notes            = a.notes,
        arrival_notes    = a.arrival_notes,
        deposit_amount   = a.deposit_amount,
        deposit_paid     = a.deposit_paid,
        deposit_paid_at  = a.deposit_paid_at,
        checked_in_at              = a.checked_in_at,
        checked_in_by              = a.checked_in_by,
        consultation_started_at    = a.consultation_started_at,
        consultation_started_by    = a.consultation_started_by,
        cancellation_reason        = a.cancellation_reason,
        rescheduled_from           = a.rescheduled_from,
        created_at       = a.created_at,
        updated_at       = a.updated_at,
        patient   = PatientSnippet(
            id=patient.id, hac_code=patient.hac_code,
            full_name=patient.full_name, phone=patient.phone,
        ) if patient else None,
        doctor    = DoctorSnippet(id=doctor.id, full_name=doctor.full_name) if doctor else None,
        room      = RoomSnippet(id=room.id, name=room.name, code=room.code) if room else None,
        equipment = EquipmentSnippet(
            id=equipment.id, name=equipment.name, code=equipment.code
        ) if equipment else None,
    )


class AppointmentService:
    def __init__(self, session: AsyncSession, redis: Redis) -> None:
        self._repo    = AppointmentRepository(session, redis)
        self._session = session

    # ── Book ──────────────────────────────────────────────────────────────────

    async def book(
        self, *, branch_id: UUID, data: AppointmentCreateRequest,
    ) -> AppointmentResponse:
        import datetime as dt

        end_dt   = (
            dt.datetime.combine(dt.date.today(), data.start_time)
            + dt.timedelta(minutes=data.duration_minutes)
        )
        end_time = end_dt.time()

        # 1 — Doctor conflict
        if data.doctor_id:
            if await self._repo.has_conflict(
                branch_id=branch_id, date=data.appointment_date,
                start_time=data.start_time, end_time=end_time,
                doctor_id=data.doctor_id,
            ):
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
                    "code": "DOCTOR_CONFLICT",
                    "message": "This doctor already has an appointment in the requested slot.",
                })

        # 2 — Room conflict (Step 7)
        if data.room_id:
            if await self._repo.has_room_conflict(
                branch_id=branch_id, date=data.appointment_date,
                start_time=data.start_time, end_time=end_time,
                room_id=data.room_id,
            ):
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
                    "code": "ROOM_CONFLICT",
                    "message": "The selected room is already booked in this time slot.",
                })

        # 3 — Equipment conflict (Step 7)
        if data.equipment_id:
            if await self._repo.has_equipment_conflict(
                branch_id=branch_id, date=data.appointment_date,
                start_time=data.start_time, end_time=end_time,
                equipment_id=data.equipment_id,
            ):
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
                    "code": "EQUIPMENT_CONFLICT",
                    "message": "The selected equipment is already in use in this time slot.",
                })

        # 4 — Redis slot lock (race condition guard)
        placeholder = UUID("00000000-0000-0000-0000-000000000000")
        locked = await self._repo.acquire_slot_lock(
            branch_id=branch_id, date=data.appointment_date,
            start_time=data.start_time, appointment_id=placeholder,
            doctor_id=data.doctor_id,
        )
        if not locked:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
                "code": "SLOT_LOCKED",
                "message": "This slot is being booked by another user. Please try again.",
            })

        try:
            appt = await self._repo.create(
                branch_id        = branch_id,
                patient_id       = data.patient_id,
                doctor_id        = data.doctor_id,
                room_id          = data.room_id,
                equipment_id     = data.equipment_id,
                deposit_amount   = float(data.deposit_amount),
                appointment_date = data.appointment_date,
                start_time       = data.start_time,
                duration_minutes = data.duration_minutes,
                treatment_type   = data.treatment_type,
                department       = data.department,
                service_id       = data.service_id,        # S19
                channel          = data.channel,
                notes            = data.notes,
            )
            await self._session.commit()

            # Update lock to point to real appointment ID
            await self._repo.release_slot_lock(
                branch_id=branch_id, date=data.appointment_date,
                start_time=data.start_time, doctor_id=data.doctor_id,
            )
            await self._repo.acquire_slot_lock(
                branch_id=branch_id, date=data.appointment_date,
                start_time=data.start_time, appointment_id=appt.id,
                doctor_id=data.doctor_id,
            )
        except Exception:
            await self._repo.release_slot_lock(
                branch_id=branch_id, date=data.appointment_date,
                start_time=data.start_time, doctor_id=data.doctor_id,
            )
            raise

        # Reload with relationships for response
        full = await self._repo.get_by_id(appt.id, branch_id=branch_id)
        return _appt_to_response(full)

    # ── List ──────────────────────────────────────────────────────────────────

    async def list_appointments(
        self, *, branch_id: UUID, page: int, page_size: int,
        date: Optional[datetime.date] = None,
        date_from: Optional[datetime.date] = None,
        date_to: Optional[datetime.date] = None,
        doctor_id: Optional[UUID] = None,
        patient_id: Optional[UUID] = None, status: Optional[str] = None,
    ) -> AppointmentListResponse:
        items, total = await self._repo.list_appointments(
            branch_id=branch_id, page=page, page_size=page_size,
            date=date, date_from=date_from, date_to=date_to,
            doctor_id=doctor_id, patient_id=patient_id, status=status,
        )
        return AppointmentListResponse(
            items     = [_appt_to_response(a) for a in items],
            total     = total,
            page      = page,
            page_size = page_size,
            pages     = math.ceil(total / page_size) if page_size else 1,
        )

    # ── Detail ────────────────────────────────────────────────────────────────

    async def get_appointment(self, appt_id: UUID, *, branch_id: UUID) -> AppointmentResponse:
        appt = await self._repo.get_by_id(appt_id, branch_id=branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail="Appointment not found")
        return _appt_to_response(appt)

    # ── Queue board ───────────────────────────────────────────────────────────

    async def get_queue(
        self, *, branch_id: UUID, date: Optional[datetime.date] = None
    ) -> QueueBoardResponse:
        today  = date or datetime.date.today()
        appts  = await self._repo.get_queue(branch_id, today)

        entries = [
            QueueEntry(
                id           = a.id,
                queue_token  = a.queue_token,
                patient_name = a.patient.full_name if a.patient else "—",
                hac_code     = a.patient.hac_code  if a.patient else "—",
                status       = str(a.status.value) if hasattr(a.status, "value") else str(a.status),
                doctor_name  = a.doctor.full_name   if a.doctor    else None,
                department   = a.department,
                room_name    = a.room.name           if a.room      else None,
                start_time   = a.start_time,
            )
            for a in appts
        ]
        return QueueBoardResponse(
            branch_id=branch_id, date=today, entries=entries, total=len(entries)
        )

    # ── Doctors list ──────────────────────────────────────────────────────────

    async def list_doctors(self, branch_id: UUID) -> list[dict]:
        doctors = await self._repo.list_doctors(branch_id)
        return [{"id": str(d.id), "full_name": d.full_name} for d in doctors]

    # ── Assign doctor ─────────────────────────────────────────────────────────

    async def assign_doctor(
        self, appt_id: UUID, *, branch_id: UUID, data: AssignDoctorRequest
    ) -> AppointmentResponse:
        appt = await self._repo.get_by_id(appt_id, branch_id=branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail="Appointment not found")
        updated = await self._repo.assign_doctor(appt, data.doctor_id)
        await self._session.commit()
        full = await self._repo.get_by_id(updated.id, branch_id=branch_id)
        return _appt_to_response(full)

    # ── Check-in ──────────────────────────────────────────────────────────────

    async def check_in(
        self, appt_id: UUID, *, branch_id: UUID, data: CheckInRequest, current_user: User
    ) -> AppointmentResponse:
        appt = await self._repo.get_by_id(appt_id, branch_id=branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail="Appointment not found")
        if str(appt.status.value if hasattr(appt.status, "value") else appt.status) not in \
                ALLOWED_TRANSITIONS.get("CONFIRMED", {"CHECKED_IN"}):
            # Allow BOOKED → CHECKED_IN for walk-ins
            pass
        updated = await self._repo.check_in(appt, current_user.id, data.arrival_notes)
        await self._session.commit()
        full = await self._repo.get_by_id(updated.id, branch_id=branch_id)
        return _appt_to_response(full)

    # ── Start consultation ────────────────────────────────────────────────────

    async def start_consultation(
        self, appt_id: UUID, *, branch_id: UUID, current_user: User
    ) -> StartConsultationResponse:
        appt = await self._repo.get_by_id(appt_id, branch_id=branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail="Appointment not found")
        updated = await self._repo.start_consultation(appt, current_user.id)
        await self._session.commit()
        return StartConsultationResponse(
            appointment_id = updated.id,
            encounter_id   = updated.id,
            status         = "IN_PROGRESS",
            redirect_url   = f"/clinical?appointmentId={updated.id}&encounterId={updated.id}",
        )

    # ── Status transition ─────────────────────────────────────────────────────

    async def transition_status(
        self, appt_id: UUID, *, branch_id: UUID, data: StatusTransitionRequest
    ) -> AppointmentResponse:
        appt = await self._repo.get_by_id(appt_id, branch_id=branch_id)
        if not appt:
            raise HTTPException(status_code=404, detail="Appointment not found")

        current = str(appt.status.value) if hasattr(appt.status, "value") else str(appt.status)
        allowed = ALLOWED_TRANSITIONS.get(current, set())
        if data.status not in allowed:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={
                "code": "INVALID_TRANSITION",
                "message": f"Cannot transition from {current} to {data.status}. Allowed: {sorted(allowed)}",
            })

        updated = await self._repo.transition_status(
            appt, data.status, data.cancellation_reason
        )
        await self._session.commit()
        full = await self._repo.get_by_id(updated.id, branch_id=branch_id)
        return _appt_to_response(full)

    # ── Reschedule ────────────────────────────────────────────────────────────

    async def reschedule(
        self, appt_id: UUID, *, branch_id: UUID, data: RescheduleRequest
    ) -> AppointmentResponse:
        import datetime as dt

        original = await self._repo.get_by_id(appt_id, branch_id=branch_id)
        if not original:
            raise HTTPException(status_code=404, detail="Appointment not found")

        end_dt   = (
            dt.datetime.combine(dt.date.today(), data.start_time)
            + dt.timedelta(minutes=data.duration_minutes)
        )
        end_time = end_dt.time()

        # 3-way conflict check on new slot
        doc_id   = data.doctor_id or original.doctor_id
        room_id  = data.room_id   or original.room_id
        equip_id = data.equipment_id or original.equipment_id

        if doc_id and await self._repo.has_conflict(
            branch_id=branch_id, date=data.appointment_date,
            start_time=data.start_time, end_time=end_time,
            doctor_id=doc_id, exclude_id=original.id,
        ):
            raise HTTPException(status_code=409, detail={"code": "DOCTOR_CONFLICT",
                "message": "Doctor conflict on new slot."})

        if room_id and await self._repo.has_room_conflict(
            branch_id=branch_id, date=data.appointment_date,
            start_time=data.start_time, end_time=end_time,
            room_id=room_id, exclude_id=original.id,
        ):
            raise HTTPException(status_code=409, detail={"code": "ROOM_CONFLICT",
                "message": "Room conflict on new slot."})

        if equip_id and await self._repo.has_equipment_conflict(
            branch_id=branch_id, date=data.appointment_date,
            start_time=data.start_time, end_time=end_time,
            equipment_id=equip_id, exclude_id=original.id,
        ):
            raise HTTPException(status_code=409, detail={"code": "EQUIPMENT_CONFLICT",
                "message": "Equipment conflict on new slot."})

        new_appt = await self._repo.reschedule(
            original, appointment_date=data.appointment_date,
            start_time=data.start_time, duration_minutes=data.duration_minutes,
            doctor_id=data.doctor_id, room_id=data.room_id,
            equipment_id=data.equipment_id, notes=data.notes,
        )
        await self._session.commit()
        full = await self._repo.get_by_id(new_appt.id, branch_id=branch_id)
        return _appt_to_response(full)
