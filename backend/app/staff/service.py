"""
StaffService — business logic for the staff domain (Step 7).
"""
from __future__ import annotations

import datetime
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.staff.repository import StaffRepository
from app.staff.schemas import (
    EquipmentCreate, EquipmentResponse, EquipmentUpdate,
    RoomCreate, RoomResponse, RoomUpdate,
    StaffAvailabilityResponse, StaffLeaveCreate, StaffLeaveResponse,
    StaffMemberResponse, StaffMemberUpdate,
    StaffScheduleResponse, StaffScheduleUpsert,
)


def _room_to_resp(r) -> RoomResponse:
    return RoomResponse.model_validate(r)


def _equip_to_resp(e) -> EquipmentResponse:
    return EquipmentResponse.model_validate(e)


def _schedule_to_resp(s) -> StaffScheduleResponse:
    return StaffScheduleResponse.model_validate(s)


def _leave_to_resp(l) -> StaffLeaveResponse:
    return StaffLeaveResponse.model_validate(l)


def _staff_to_resp(u) -> StaffMemberResponse:
    return StaffMemberResponse(
        id=u.id,
        full_name=u.full_name,
        email=u.email,
        phone=u.phone,
        role=u.role.value if hasattr(u.role, "value") else str(u.role),
        is_active=u.is_active,
        branch_id=u.branch_id,
        schedules=[_schedule_to_resp(s) for s in (u.schedules or [])],
    )


class StaffService:
    def __init__(self, session: AsyncSession) -> None:
        self._repo    = StaffRepository(session)
        self._session = session

    # ── Staff members ─────────────────────────────────────────────────────────

    async def list_staff(
        self, branch_id: UUID, role: Optional[str] = None
    ) -> list[StaffMemberResponse]:
        users = await self._repo.list_staff(branch_id, role=role)
        return [_staff_to_resp(u) for u in users]

    async def get_staff_member(self, user_id: UUID, branch_id: UUID) -> StaffMemberResponse:
        user = await self._repo.get_staff_member(user_id, branch_id)
        if not user:
            raise HTTPException(status_code=404, detail="Staff member not found")
        return _staff_to_resp(user)

    async def update_staff_member(
        self, user_id: UUID, branch_id: UUID, data: StaffMemberUpdate
    ) -> StaffMemberResponse:
        user = await self._repo.get_staff_member(user_id, branch_id)
        if not user:
            raise HTTPException(status_code=404, detail="Staff member not found")
        updated = await self._repo.update_staff_member(
            user, data.model_dump(exclude_none=True)
        )
        await self._session.commit()
        return _staff_to_resp(updated)

    # ── Rooms ─────────────────────────────────────────────────────────────────

    async def list_rooms(self, branch_id: UUID) -> list[RoomResponse]:
        rooms = await self._repo.list_rooms(branch_id)
        return [_room_to_resp(r) for r in rooms]

    async def create_room(self, branch_id: UUID, data: RoomCreate) -> RoomResponse:
        room = await self._repo.create_room(branch_id, data.model_dump())
        await self._session.commit()
        return _room_to_resp(room)

    async def update_room(
        self, room_id: UUID, branch_id: UUID, data: RoomUpdate
    ) -> RoomResponse:
        room = await self._repo.get_room(room_id, branch_id)
        if not room:
            raise HTTPException(status_code=404, detail="Room not found")
        updated = await self._repo.update_room(room, data.model_dump(exclude_none=True))
        await self._session.commit()
        return _room_to_resp(updated)

    # ── Equipment ─────────────────────────────────────────────────────────────

    async def list_equipment(self, branch_id: UUID) -> list[EquipmentResponse]:
        items = await self._repo.list_equipment(branch_id)
        return [_equip_to_resp(e) for e in items]

    async def create_equipment(self, branch_id: UUID, data: EquipmentCreate) -> EquipmentResponse:
        equip = await self._repo.create_equipment(branch_id, data.model_dump())
        await self._session.commit()
        return _equip_to_resp(equip)

    async def update_equipment(
        self, equip_id: UUID, branch_id: UUID, data: EquipmentUpdate
    ) -> EquipmentResponse:
        equip = await self._repo.get_equipment(equip_id, branch_id)
        if not equip:
            raise HTTPException(status_code=404, detail="Equipment not found")
        updated = await self._repo.update_equipment(equip, data.model_dump(exclude_none=True))
        await self._session.commit()
        return _equip_to_resp(updated)

    # ── Schedules ─────────────────────────────────────────────────────────────

    async def get_schedules(self, user_id: UUID, branch_id: UUID) -> list[StaffScheduleResponse]:
        user = await self._repo.get_staff_member(user_id, branch_id)
        if not user:
            raise HTTPException(status_code=404, detail="Staff member not found")
        schedules = await self._repo.get_schedules_for_user(user_id)
        return [_schedule_to_resp(s) for s in schedules]

    async def upsert_schedules(
        self, user_id: UUID, branch_id: UUID, data: StaffScheduleUpsert
    ) -> list[StaffScheduleResponse]:
        user = await self._repo.get_staff_member(user_id, branch_id)
        if not user:
            raise HTTPException(status_code=404, detail="Staff member not found")
        slots = [s.model_dump() for s in data.slots]
        schedules = await self._repo.upsert_schedules(user_id, branch_id, slots)
        await self._session.commit()
        return [_schedule_to_resp(s) for s in schedules]

    # ── Leaves ────────────────────────────────────────────────────────────────

    async def list_leaves(
        self,
        branch_id: UUID,
        user_id: Optional[UUID] = None,
        from_date: Optional[datetime.date] = None,
        to_date: Optional[datetime.date] = None,
    ) -> list[StaffLeaveResponse]:
        leaves = await self._repo.list_leaves(branch_id, user_id, from_date, to_date)
        return [_leave_to_resp(l) for l in leaves]

    async def create_leave(
        self, branch_id: UUID, data: StaffLeaveCreate
    ) -> StaffLeaveResponse:
        leave = await self._repo.create_leave(branch_id, data.model_dump())
        await self._session.commit()
        return _leave_to_resp(leave)

    async def approve_leave(
        self, leave_id: UUID, branch_id: UUID, approved: bool, approver_id: UUID
    ) -> StaffLeaveResponse:
        leave = await self._repo.get_leave(leave_id, branch_id)
        if not leave:
            raise HTTPException(status_code=404, detail="Leave record not found")
        updated = await self._repo.approve_leave(leave, approved, approver_id)
        await self._session.commit()
        return _leave_to_resp(updated)

    async def delete_leave(self, leave_id: UUID, branch_id: UUID) -> None:
        leave = await self._repo.get_leave(leave_id, branch_id)
        if not leave:
            raise HTTPException(status_code=404, detail="Leave record not found")
        await self._repo.delete_leave(leave)
        await self._session.commit()

    # ── Availability ──────────────────────────────────────────────────────────

    async def get_availability(
        self, branch_id: UUID, user_id: UUID, date: datetime.date
    ) -> StaffAvailabilityResponse:
        from sqlalchemy import and_, select
        from app.db.models.appointment import Appointment, AppointmentStatus

        user = await self._repo.get_staff_member(user_id, branch_id)
        if not user:
            raise HTTPException(status_code=404, detail="Staff member not found")

        # ISO weekday: Monday=1 … Sunday=7 → our index 0–6
        day_of_week  = date.isoweekday() - 1
        schedule     = await self._repo.get_schedule_for_day(user_id, day_of_week)
        leave        = await self._repo.get_leave_for_date(user_id, date)

        # Booked slots for the day
        result = await self._session.execute(
            select(Appointment).where(
                and_(
                    Appointment.branch_id       == branch_id,
                    Appointment.doctor_id       == user_id,
                    Appointment.appointment_date == date,
                    Appointment.status.notin_(["CANCELLED", "NO_SHOW"]),
                )
            ).order_by(Appointment.start_time)
        )
        booked = [
            {
                "start":          str(a.start_time),
                "end":            str(a.end_time),
                "appointment_id": str(a.id),
            }
            for a in result.scalars().all()
        ]

        return StaffAvailabilityResponse(
            user_id=user_id,
            full_name=user.full_name,
            date=date,
            day_of_week=day_of_week,
            is_working_day=schedule is not None and schedule.is_active,
            schedule_start=schedule.start_time if schedule else None,
            schedule_end=schedule.end_time   if schedule else None,
            is_on_leave=leave is not None,
            leave_reason=leave.reason if leave else None,
            booked_slots=booked,
        )
