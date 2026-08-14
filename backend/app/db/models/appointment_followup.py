"""AppointmentFollowup (P5-04).

Unified queue of post-completion patient touches. See migration
``050_appointment_followups`` for schema rationale.
"""
from __future__ import annotations

import enum

from sqlalchemy import (
    Column, DateTime, Enum, ForeignKey, Integer, String, Text, func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, UUIDMixin


class FollowupKind(str, enum.Enum):
    AFTERCARE_NOW   = "AFTERCARE_NOW"
    REVIEW_PROMPT   = "REVIEW_PROMPT"
    FOLLOWUP_DAY_7  = "FOLLOWUP_DAY_7"
    FOLLOWUP_DAY_30 = "FOLLOWUP_DAY_30"


class FollowupStatus(str, enum.Enum):
    PENDING   = "PENDING"
    SENT      = "SENT"
    FAILED    = "FAILED"
    CANCELLED = "CANCELLED"


# Default lead times. Centralised so the handler and the tests read the
# same constants — drift between "handler schedules at +7d" and "tests
# assert +7d" was a real bug class in the no-show patch's first review.
LEAD_TIME_HOURS: dict[FollowupKind, int] = {
    FollowupKind.AFTERCARE_NOW:    0,           # immediate (sweep on next tick)
    FollowupKind.REVIEW_PROMPT:    48,
    FollowupKind.FOLLOWUP_DAY_7:   24 *  7,
    FollowupKind.FOLLOWUP_DAY_30:  24 * 30,
}


class AppointmentFollowup(UUIDMixin, Base):
    __tablename__ = "appointment_followups"

    appointment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    kind = Column(
        Enum(FollowupKind, name="appointment_followup_kind", create_type=False),
        nullable=False,
    )
    due_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(
        Enum(FollowupStatus, name="appointment_followup_status",
             create_type=False),
        nullable=False, default=FollowupStatus.PENDING,
    )

    sent_at          = Column(DateTime(timezone=True), nullable=True)
    delivery_channel = Column(String(20), nullable=True)
    delivery_error   = Column(Text,  nullable=True)
    retry_count      = Column(Integer, nullable=False, default=0)

    created_at = Column(DateTime(timezone=True), server_default=func.now(),
                        nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(),
                        onupdate=func.now(), nullable=False)

    appointment = relationship("Appointment", foreign_keys=[appointment_id])
    patient     = relationship("Patient",     foreign_keys=[patient_id])
    branch      = relationship("Branch",      foreign_keys=[branch_id])

    def __repr__(self) -> str:
        return (
            f"<Followup appt={self.appointment_id} kind={self.kind} "
            f"status={self.status} due={self.due_at!s}>"
        )
