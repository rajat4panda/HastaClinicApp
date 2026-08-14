"""
StaffRepository — all DB access for the staff domain (Step 7).
Covers: Room, Equipment, StaffSchedule, StaffLeave, User (staff list).
"""
from __future__ import annotations

import datetime
from typing import Optional
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.staff import Equipment, Room, StaffLeave, StaffSchedule
from app.db.models.user import User, UserRole


class StaffRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── Staff list ────────────────────────────────────────────────────────────

    async def list_staff(
        self,
        branch_id: UUID,
        role: Optional[str] = None,
        active_only: bool = True,
    ) -> list[User]:
        stmt = (
            select(User)
            .options(selectinload(User.schedules))
            .where(User.branch_id == branch_id)
        )
        if active_only:
            stmt = stmt.where(User.is_active.is_(True))
        if role:
            stmt = stmt.where(User.role == role)
        result = await self._session.execute(stmt.order_by(User.full_name))
        return list(result.scalars().all())

    async def get_staff_member(self, user_id: UUID, branch_id: UUID) -> Optional[User]:
        result = await self._session.execute(
            select(User)
            .options(selectinload(User.schedules))
            .where(User.id == user_id, User.branch_id == branch_id)
        )
        return result.scalar_one_or_none()

    async def update_staff_member(
        self, user: User, data: dict
    ) -> User:
        for k, v in data.items():
            if v is not None:
                setattr(user, k, v)
        self._session.add(user)
        await self._session.flush()
        return user

    # ── Rooms ─────────────────────────────────────────────────────────────────

    async def list_rooms(self, branch_id: UUID, active_only: bool = True) -> list[Room]:
        stmt = select(Room).where(Room.branch_id == branch_id)
        if active_only:
            stmt = stmt.where(Room.is_active.is_(True))
        result = await self._session.execute(stmt.order_by(Room.name))
        return list(result.scalars().all())

    async def get_room(self, room_id: UUID, branch_id: UUID) -> Optional[Room]:
        result = await self._session.execute(
            select(Room).where(Room.id == room_id, Room.branch_id == branch_id)
        )
        return result.scalar_one_or_none()

    async def create_room(self, branch_id: UUID, data: dict) -> Room:
        room = Room(branch_id=branch_id, **data)
        self._session.add(room)
        await self._session.flush()
        return room

    async def update_room(self, room: Room, data: dict) -> Room:
        for k, v in data.items():
            if v is not None:
                setattr(room, k, v)
        self._session.add(room)
        await self._session.flush()
        return room

    # ── Equipment ─────────────────────────────────────────────────────────────

    async def list_equipment(self, branch_id: UUID, active_only: bool = True) -> list[Equipment]:
        stmt = select(Equipment).where(Equipment.branch_id == branch_id)
        if active_only:
            stmt = stmt.where(Equipment.is_active.is_(True))
        result = await self._session.execute(stmt.order_by(Equipment.name))
        return list(result.scalars().all())

    async def get_equipment(self, equip_id: UUID, branch_id: UUID) -> Optional[Equipment]:
        result = await self._session.execute(
            select(Equipment).where(Equipment.id == equip_id, Equipment.branch_id == branch_id)
        )
        return result.scalar_one_or_none()

    async def create_equipment(self, branch_id: UUID, data: dict) -> Equipment:
        equip = Equipment(branch_id=branch_id, **data)
        self._session.add(equip)
        await self._session.flush()
        return equip

    async def update_equipment(self, equip: Equipment, data: dict) -> Equipment:
        for k, v in data.items():
            if v is not None:
                setattr(equip, k, v)
        self._session.add(equip)
        await self._session.flush()
        return equip

    # ── Staff schedules ───────────────────────────────────────────────────────

    async def get_schedules_for_user(self, user_id: UUID) -> list[StaffSchedule]:
        result = await self._session.execute(
            select(StaffSchedule)
            .where(StaffSchedule.user_id == user_id)
            .order_by(StaffSchedule.day_of_week)
        )
        return list(result.scalars().all())

    async def upsert_schedules(
        self, user_id: UUID, branch_id: UUID, slots: list[dict]
    ) -> list[StaffSchedule]:
        """Replace the entire weekly schedule for a user (delete + re-insert)."""
        existing = await self._session.execute(
            select(StaffSchedule).where(StaffSchedule.user_id == user_id)
        )
        for row in existing.scalars().all():
            await self._session.delete(row)
        await self._session.flush()

        result = []
        for slot in slots:
            sched = StaffSchedule(user_id=user_id, branch_id=branch_id, **slot)
            self._session.add(sched)
            result.append(sched)
        await self._session.flush()
        return result

    # ── Staff leaves ──────────────────────────────────────────────────────────

    async def list_leaves(
        self,
        branch_id: UUID,
        user_id: Optional[UUID] = None,
        from_date: Optional[datetime.date] = None,
        to_date: Optional[datetime.date] = None,
    ) -> list[StaffLeave]:
        stmt = select(StaffLeave).where(StaffLeave.branch_id == branch_id)
        if user_id:
            stmt = stmt.where(StaffLeave.user_id == user_id)
        if from_date:
            stmt = stmt.where(StaffLeave.leave_date >= from_date)
        if to_date:
            stmt = stmt.where(StaffLeave.leave_date <= to_date)
        result = await self._session.execute(stmt.order_by(StaffLeave.leave_date))
        return list(result.scalars().all())

    async def get_leave(self, leave_id: UUID, branch_id: UUID) -> Optional[StaffLeave]:
        result = await self._session.execute(
            select(StaffLeave).where(
                StaffLeave.id == leave_id, StaffLeave.branch_id == branch_id
            )
        )
        return result.scalar_one_or_none()

    async def create_leave(self, branch_id: UUID, data: dict) -> StaffLeave:
        leave = StaffLeave(branch_id=branch_id, **data)
        self._session.add(leave)
        await self._session.flush()
        return leave

    async def approve_leave(
        self, leave: StaffLeave, approved: bool, approved_by: UUID
    ) -> StaffLeave:
        leave.approved    = approved
        leave.approved_by = approved_by
        self._session.add(leave)
        await self._session.flush()
        return leave

    async def delete_leave(self, leave: StaffLeave) -> None:
        await self._session.delete(leave)
        await self._session.flush()

    # ── Availability helpers ──────────────────────────────────────────────────

    async def get_schedule_for_day(
        self, user_id: UUID, day_of_week: int
    ) -> Optional[StaffSchedule]:
        result = await self._session.execute(
            select(StaffSchedule).where(
                StaffSchedule.user_id == user_id,
                StaffSchedule.day_of_week == day_of_week,
                StaffSchedule.is_active.is_(True),
            )
        )
        return result.scalar_one_or_none()

    async def get_leave_for_date(
        self, user_id: UUID, date: datetime.date
    ) -> Optional[StaffLeave]:
        result = await self._session.execute(
            select(StaffLeave).where(
                StaffLeave.user_id == user_id,
                StaffLeave.leave_date == date,
            )
        )
        return result.scalar_one_or_none()
