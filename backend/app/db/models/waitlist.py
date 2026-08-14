"""Waitlist model — P3-07."""
from __future__ import annotations

import enum

from sqlalchemy import Column, Date, Enum, ForeignKey, String, Text, Time
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class WaitlistStatus(str, enum.Enum):
    WAITING   = "WAITING"
    NOTIFIED  = "NOTIFIED"
    BOOKED    = "BOOKED"
    EXPIRED   = "EXPIRED"
    CANCELLED = "CANCELLED"


class WaitlistEntry(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "waitlist_entries"

    branch_id      = Column(UUID(as_uuid=True), ForeignKey("branches.id",    ondelete="RESTRICT"), nullable=False, index=True)
    patient_id     = Column(UUID(as_uuid=True), ForeignKey("patients.id",    ondelete="RESTRICT"), nullable=False, index=True)
    doctor_id      = Column(UUID(as_uuid=True), ForeignKey("users.id",       ondelete="SET NULL"), nullable=True,  index=True)
    preferred_date = Column(Date, nullable=False)
    preferred_time = Column(Time, nullable=True)
    treatment_type = Column(String(200), nullable=True)
    notes          = Column(Text, nullable=True)
    status         = Column(Enum(WaitlistStatus, name="waitlist_status"), nullable=False, default=WaitlistStatus.WAITING, index=True)
    notified_at    = Column(__import__("sqlalchemy").DateTime(timezone=True), nullable=True)
    booked_appt_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True)
    expires_at     = Column(__import__("sqlalchemy").DateTime(timezone=True), nullable=False)

    patient     = relationship("Patient",     foreign_keys=[patient_id])
    doctor      = relationship("User",        foreign_keys=[doctor_id])
    booked_appt = relationship("Appointment", foreign_keys=[booked_appt_id])

    def __repr__(self) -> str:
        return f"<WaitlistEntry {self.id} [{self.status}] {self.preferred_date}>"
