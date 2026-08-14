"""
Staff module Pydantic v2 schemas — Step 7.
Covers: Room, Equipment, StaffSchedule, StaffLeave, StaffMember (list view).
"""
from __future__ import annotations

import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ── Room ──────────────────────────────────────────────────────────────────────

class RoomCreate(BaseModel):
    name:      str = Field(..., max_length=200)
    code:      str = Field(..., max_length=20)
    floor:     Optional[str] = Field(None, max_length=50)
    capacity:  int = Field(1, ge=1)
    is_active: bool = True
    notes:     Optional[str] = None


class RoomUpdate(BaseModel):
    name:      Optional[str] = Field(None, max_length=200)
    floor:     Optional[str] = Field(None, max_length=50)
    capacity:  Optional[int] = Field(None, ge=1)
    is_active: Optional[bool] = None
    notes:     Optional[str] = None


class RoomResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:        UUID
    branch_id: UUID
    name:      str
    code:      str
    floor:     Optional[str]
    capacity:  int
    is_active: bool
    notes:     Optional[str]
    created_at: datetime.datetime
    updated_at: datetime.datetime


# ── Equipment ─────────────────────────────────────────────────────────────────

class EquipmentCreate(BaseModel):
    name:      str = Field(..., max_length=200)
    code:      str = Field(..., max_length=20)
    category:  Optional[str] = Field(None, max_length=100)
    is_active: bool = True
    notes:     Optional[str] = None


class EquipmentUpdate(BaseModel):
    name:      Optional[str] = Field(None, max_length=200)
    category:  Optional[str] = Field(None, max_length=100)
    is_active: Optional[bool] = None
    notes:     Optional[str] = None


class EquipmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:        UUID
    branch_id: UUID
    name:      str
    code:      str
    category:  Optional[str]
    is_active: bool
    notes:     Optional[str]
    created_at: datetime.datetime
    updated_at: datetime.datetime


# ── StaffSchedule ─────────────────────────────────────────────────────────────

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class ScheduleSlot(BaseModel):
    """One day's schedule within a bulk upsert."""
    day_of_week: int = Field(..., ge=0, le=6, description="0=Mon … 6=Sun")
    start_time:  datetime.time
    end_time:    datetime.time
    is_active:   bool = True

    @field_validator("end_time")
    @classmethod
    def end_after_start(cls, v: datetime.time, info) -> datetime.time:
        start = info.data.get("start_time")
        if start and v <= start:
            raise ValueError("end_time must be after start_time")
        return v


class StaffScheduleUpsert(BaseModel):
    """Replace the full weekly schedule for a staff member."""
    slots: list[ScheduleSlot] = Field(..., min_length=1, max_length=7)


class StaffScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:          UUID
    user_id:     UUID
    branch_id:   UUID
    day_of_week: int
    day_name:    str = ""
    start_time:  datetime.time
    end_time:    datetime.time
    is_active:   bool

    def model_post_init(self, __context) -> None:
        if not self.day_name:
            object.__setattr__(self, "day_name", DAY_NAMES[self.day_of_week])


# ── StaffLeave ────────────────────────────────────────────────────────────────

class StaffLeaveCreate(BaseModel):
    user_id:    UUID
    leave_date: datetime.date
    from_time:  Optional[datetime.time] = None   # None = full day
    to_time:    Optional[datetime.time] = None
    reason:     Optional[str] = Field(None, max_length=300)

    @field_validator("to_time")
    @classmethod
    def to_after_from(cls, v, info) -> Optional[datetime.time]:
        from_t = info.data.get("from_time")
        if v is not None and from_t is not None and v <= from_t:
            raise ValueError("to_time must be after from_time")
        return v


class StaffLeaveApprove(BaseModel):
    approved: bool


class StaffLeaveResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:          UUID
    user_id:     UUID
    branch_id:   UUID
    leave_date:  datetime.date
    from_time:   Optional[datetime.time]
    to_time:     Optional[datetime.time]
    reason:      Optional[str]
    approved:    bool
    approved_by: Optional[UUID]
    created_at:  datetime.datetime


# ── StaffMember (list / detail) ───────────────────────────────────────────────

class StaffMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:        UUID
    full_name: str
    email:     str
    phone:     Optional[str]
    role:      str
    is_active: bool
    branch_id: Optional[UUID]
    schedules: list[StaffScheduleResponse] = []


class StaffMemberUpdate(BaseModel):
    full_name: Optional[str] = Field(None, max_length=200)
    phone:     Optional[str] = Field(None, max_length=20)
    is_active: Optional[bool] = None


# ── Availability query response ───────────────────────────────────────────────

class StaffAvailabilityResponse(BaseModel):
    user_id:        UUID
    full_name:      str
    date:           datetime.date
    day_of_week:    int
    is_working_day: bool
    schedule_start: Optional[datetime.time]
    schedule_end:   Optional[datetime.time]
    is_on_leave:    bool
    leave_reason:   Optional[str]
    booked_slots:   list[dict]   # [{start, end, appointment_id}]
