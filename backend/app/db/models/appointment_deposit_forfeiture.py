"""AppointmentDepositForfeiture (P5-03).

One row per no-show that resulted in a deposit forfeiture decision.
Captures the policy applied, the money split, and the refund-processing
state. See migration ``049_no_show_forfeitures`` for the schema rationale.
"""
from __future__ import annotations

import enum

from sqlalchemy import (
    Column, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text, func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, UUIDMixin


class ForfeitureRefundStatus(str, enum.Enum):
    NOT_REQUIRED = "NOT_REQUIRED"   # 100% forfeit, or no deposit captured
    PENDING      = "PENDING"        # refundable_amount > 0; task enqueued
    COMPLETED    = "COMPLETED"      # Razorpay refund acknowledged
    FAILED       = "FAILED"         # gateway error after retries


class ForfeiturePolicySource(str, enum.Enum):
    """Where the forfeit_pct came from. Stored as VARCHAR for forward-compat
    when the SERVICE source becomes available (post-``appointments.service_id``
    FK)."""
    BRANCH   = "BRANCH"
    BUILTIN  = "BUILTIN"
    OVERRIDE = "OVERRIDE"   # explicit override at handler-call time
    # SERVICE = "SERVICE"   # reserved


class AppointmentDepositForfeiture(UUIDMixin, Base):
    __tablename__ = "appointment_deposit_forfeitures"

    # ── Identity ──────────────────────────────────────────────────────────
    appointment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="CASCADE"),
        nullable=False, unique=True, index=True,
    )
    payment_intent_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payment_intents.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )

    # ── Policy snapshot ───────────────────────────────────────────────────
    # Stored alongside the money so a later branch-config change cannot
    # rewrite the historical record.
    forfeit_pct_applied = Column(Numeric(5, 2), nullable=False)
    policy_source       = Column(String(20),   nullable=False)

    # ── Money (INR) ───────────────────────────────────────────────────────
    deposit_amount    = Column(Numeric(10, 2), nullable=False)
    forfeited_amount  = Column(Numeric(10, 2), nullable=False)
    refundable_amount = Column(Numeric(10, 2), nullable=False)

    # ── Refund pipeline ───────────────────────────────────────────────────
    refund_status = Column(
        Enum(ForfeitureRefundStatus, name="forfeiture_refund_status",
             create_type=False),
        nullable=False, default=ForfeitureRefundStatus.NOT_REQUIRED,
    )
    gateway_refund_id   = Column(String(100), nullable=True)
    refund_attempted_at = Column(DateTime(timezone=True), nullable=True)
    refund_completed_at = Column(DateTime(timezone=True), nullable=True)
    refund_error        = Column(Text,  nullable=True)
    retry_count         = Column(Integer, nullable=False, default=0)

    # ── Timestamps ────────────────────────────────────────────────────────
    created_at = Column(DateTime(timezone=True), server_default=func.now(),
                        nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(),
                        onupdate=func.now(), nullable=False)

    # ── Relationships ─────────────────────────────────────────────────────
    appointment    = relationship("Appointment",   foreign_keys=[appointment_id])
    payment_intent = relationship("PaymentIntent", foreign_keys=[payment_intent_id])
    branch         = relationship("Branch",        foreign_keys=[branch_id])
    patient        = relationship("Patient",       foreign_keys=[patient_id])

    def __repr__(self) -> str:
        return (
            f"<Forfeiture appt={self.appointment_id} "
            f"forfeit={self.forfeited_amount} refund={self.refundable_amount} "
            f"status={self.refund_status}>"
        )
