"""
Staff resource models — Step 7.

  Room          — treatment rooms per branch
  Equipment     — equipment items per branch
  StaffSchedule — weekly recurring availability template per staff member
  StaffLeave    — specific date leave / block entries
"""
from __future__ import annotations

import enum

from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey,
    Integer, Numeric, SmallInteger, String, Text, Time, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


# ── Room ───────────────────────────────────────────────────────────────────────

class Room(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "rooms"

    branch_id = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"),
                       nullable=False, index=True)
    name      = Column(String(200), nullable=False)
    code      = Column(String(20),  nullable=False)   # e.g. "R01", "LASER-1"
    floor     = Column(String(50))
    capacity  = Column(Integer, default=1)
    is_active = Column(Boolean, nullable=False, default=True)
    notes     = Column(Text)

    __table_args__ = (
        UniqueConstraint("branch_id", "code", name="uq_room_branch_code"),
    )

    branch       = relationship("Branch", back_populates="rooms")
    appointments = relationship("Appointment", back_populates="room", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Room {self.code} — {self.name}>"


# ── Equipment ──────────────────────────────────────────────────────────────────

class Equipment(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "equipment"

    branch_id = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"),
                       nullable=False, index=True)
    name      = Column(String(200), nullable=False)
    code      = Column(String(20),  nullable=False)   # e.g. "LASER-CO2", "IPL-01"
    category  = Column(String(100))                   # e.g. "Laser", "Aesthetic"
    is_active = Column(Boolean, nullable=False, default=True)
    notes     = Column(Text)

    __table_args__ = (
        UniqueConstraint("branch_id", "code", name="uq_equipment_branch_code"),
    )

    branch       = relationship("Branch", back_populates="equipment_items")
    appointments = relationship("Appointment", back_populates="equipment", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Equipment {self.code} — {self.name}>"


# ── StaffSchedule — weekly recurring template ──────────────────────────────────

class StaffSchedule(UUIDMixin, TimestampMixin, Base):
    """
    Weekly recurring availability for a staff member.
    day_of_week: 0 = Monday … 6 = Sunday (ISO weekday - 1).
    One row per (user_id, day_of_week).  NULL from/to = not working that day.
    """
    __tablename__ = "staff_schedules"

    user_id     = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
                         nullable=False, index=True)
    branch_id   = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"),
                         nullable=False, index=True)
    day_of_week = Column(SmallInteger, nullable=False)  # 0–6
    start_time  = Column(Time, nullable=False)
    end_time    = Column(Time, nullable=False)
    is_active   = Column(Boolean, nullable=False, default=True)

    __table_args__ = (
        UniqueConstraint("user_id", "day_of_week", name="uq_staff_schedule_day"),
    )

    user   = relationship("User", back_populates="schedules", foreign_keys=[user_id])
    branch = relationship("Branch")

    def __repr__(self) -> str:
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        return f"<StaffSchedule user={self.user_id} {days[self.day_of_week]}>"


# ── StaffLeave — specific date blocks ─────────────────────────────────────────

class StaffLeave(UUIDMixin, TimestampMixin, Base):
    """
    A specific date (or time-range within a date) where staff is unavailable.
    from_time / to_time = NULL means the full day is blocked.
    """
    __tablename__ = "staff_leaves"

    user_id     = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
                         nullable=False, index=True)
    branch_id   = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"),
                         nullable=False, index=True)
    leave_date  = Column(Date, nullable=False)
    from_time   = Column(Time)     # NULL = full day leave
    to_time     = Column(Time)
    reason      = Column(String(300))
    approved    = Column(Boolean, nullable=False, default=False)
    approved_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"),
                         nullable=True)

    user     = relationship("User", back_populates="leaves", foreign_keys=[user_id])
    approver = relationship("User", foreign_keys=[approved_by])
    branch   = relationship("Branch")

    def __repr__(self) -> str:
        return f"<StaffLeave user={self.user_id} date={self.leave_date}>"
