"""
GDPR deletion request — tracks the 30-day soft-delete window (S2.4).

Lifecycle
---------
    REQUESTED  ──cancel──> CANCELLED
        │
        └──30 days──> ANONYMIZED  (terminal)

Why a separate table
--------------------
- Idempotency: the anonymization Celery task is keyed on this row's id, not
  on Customer.deleted_at. Re-delivery does not double-anonymize.
- Auditability: regulators may ask "when did this customer request deletion
  and when was it executed?" — that lives here, immutable.
- Cancellation: a customer can change their mind in the 30-day window. The
  row records why and when.
- Multiple requests: a customer who cancels and then re-requests gets a new
  row; the old one stays for the audit trail.
"""
from __future__ import annotations

import enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Column, DateTime, ForeignKey, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, relationship

from .base import Base

if TYPE_CHECKING:
    from .customer import Customer


class DeletionStatus(str, enum.Enum):
    REQUESTED  = "REQUESTED"
    CANCELLED  = "CANCELLED"
    ANONYMIZED = "ANONYMIZED"


class GDPRDeletionRequest(Base):
    __tablename__ = "gdpr_deletion_requests"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    customer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    status = Column(
        String(20),
        nullable=False,
        server_default=DeletionStatus.REQUESTED.value,
    )

    requested_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    scheduled_anonymization_at = Column(
        DateTime(timezone=True),
        nullable=False,
    )

    # Populated when the customer cancels.
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancel_reason = Column(Text, nullable=True)

    # Populated when the anonymization Celery task succeeds.
    anonymized_at = Column(DateTime(timezone=True), nullable=True)

    # IP/user-agent at request time for audit. NOT considered PII by GDPR Art.
    # 5(1)(c) when retained for legal-claims purposes (Art. 17(3)(e)).
    requester_ip = Column(String(45), nullable=True)
    requester_user_agent = Column(Text, nullable=True)

    # Free-text reason supplied by the customer at request time.
    reason = Column(Text, nullable=True)

    customer: Mapped[Optional["Customer"]] = relationship(
        "Customer",
        foreign_keys=[customer_id],
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<GDPRDeletionRequest {self.id} customer={self.customer_id} status={self.status}>"
