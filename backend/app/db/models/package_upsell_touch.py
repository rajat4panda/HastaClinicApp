"""PackageUpsellTouch (P5-06).

One row per package-upsell message sent. UNIQUE on
``patient_package_id`` enforces "one upsell per package". See
migration ``052_package_upsell_touches`` for full rationale.
"""
from __future__ import annotations

import enum
from decimal import Decimal

from sqlalchemy import (
    Column, DateTime, ForeignKey, Integer, Numeric, String, Text, func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, UUIDMixin


class UpsellDeliveryStatus(str, enum.Enum):
    PENDING = "PENDING"   # row created, comms task enqueued
    SENT    = "SENT"      # gateway acknowledged
    FAILED  = "FAILED"    # gateway rejected after retries


# Single offer code today. Centralised so tests + the comms template
# read the same string. Future per-campaign / per-segment offers add
# more codes here.
DEFAULT_OFFER_CODE         = "PKG_RENEW_10OFF"
DEFAULT_OFFER_DISCOUNT_PCT = Decimal("10.00")
DEFAULT_OFFER_VALIDITY_DAYS = 30


class PackageUpsellTouch(UUIDMixin, Base):
    __tablename__ = "package_upsell_touches"

    patient_package_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patient_packages.id", ondelete="CASCADE"),
        nullable=False, unique=True, index=True,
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
    package_id = Column(
        UUID(as_uuid=True),
        ForeignKey("packages.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # Offer snapshot
    offer_code         = Column(String(50),   nullable=False)
    offer_discount_pct = Column(Numeric(5, 2), nullable=True)
    offer_expires_at   = Column(DateTime(timezone=True), nullable=True)

    # Trigger context
    sessions_used_at_trigger  = Column(Integer, nullable=False)
    sessions_total_at_trigger = Column(Integer, nullable=False)
    percent_used_at_trigger   = Column(Numeric(5, 2), nullable=False)

    # Delivery outcome — note: stored as VARCHAR for forward-compat with
    # adding new statuses without an ENUM migration.
    delivery_status   = Column(String(20), nullable=False,
                                default=UpsellDeliveryStatus.PENDING.value)
    delivery_channel  = Column(String(20), nullable=True)
    delivery_error    = Column(Text,        nullable=True)
    sent_at           = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(),
                        nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(),
                        onupdate=func.now(), nullable=False)

    patient = relationship("Patient", foreign_keys=[patient_id])
    branch  = relationship("Branch",  foreign_keys=[branch_id])

    def __repr__(self) -> str:
        return (
            f"<UpsellTouch pkg={self.patient_package_id} "
            f"offer={self.offer_code} status={self.delivery_status}>"
        )
