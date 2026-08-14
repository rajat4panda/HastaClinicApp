"""
EMI repayment events — S10-08.

One row per installment paid (or expected) against an EMI PaymentIntent.

  EmiRepaymentSource:
    GATEWAY_CAPTURE  — automatic, from payment.captured webhook (installment 1)
    STAFF_CONFIRMED  — manually marked by staff after bank statement
    IMPORTED         — bulk import from CSV (escape hatch)
"""
from __future__ import annotations

import enum
from datetime import date, datetime
from uuid import uuid4

from sqlalchemy import (
    Column, Date, DateTime, Enum, ForeignKey, Numeric, SmallInteger,
    String, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.sql import func

from app.db.models.base import Base


class EmiRepaymentSource(str, enum.Enum):
    GATEWAY_CAPTURE = "GATEWAY_CAPTURE"
    STAFF_CONFIRMED = "STAFF_CONFIRMED"
    IMPORTED        = "IMPORTED"


class EmiRepaymentEvent(Base):
    __tablename__ = "emi_repayment_events"
    __table_args__ = (
        UniqueConstraint("payment_intent_id", "installment_number",
                         name="uq_emi_repayment_intent_installment"),
    )

    id                = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    payment_intent_id = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("payment_intents.id", ondelete="CASCADE"),
        nullable=False,
    )
    installment_number = Column(SmallInteger, nullable=False)
    amount             = Column(Numeric(12, 2), nullable=False)
    paid_on            = Column(Date, nullable=False)
    source             = Column(
        Enum(EmiRepaymentSource, name="emi_repayment_source", create_type=False),
        nullable=False,
    )
    gateway_payment_id = Column(String(100), nullable=True)
    note               = Column(Text, nullable=True)
    confirmed_by       = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=True,
    )
    created_at         = Column(DateTime(timezone=True),
                                server_default=func.now(), nullable=False)
