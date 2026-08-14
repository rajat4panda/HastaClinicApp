"""
CallbackRequest model — P2-08.

Stores inbound callback/lead-capture requests from the public customer app.
Lifecycle: PENDING → CONTACTED → RESOLVED (or CANCELLED).
"""
from __future__ import annotations

import enum

from sqlalchemy import Column, DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class CallbackStatus(str, enum.Enum):
    PENDING   = "PENDING"
    CONTACTED = "CONTACTED"
    RESOLVED  = "RESOLVED"
    CANCELLED = "CANCELLED"


class CallbackRequest(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "callback_requests"

    # Branch context — may be null if customer hasn't selected one
    branch_id      = Column(UUID(as_uuid=True),
                            ForeignKey("branches.id", ondelete="SET NULL"),
                            nullable=True, index=True)

    # Caller details
    name           = Column(String(200), nullable=False)
    phone          = Column(String(20),  nullable=False)
    preferred_time = Column(String(100), nullable=True)   # "Morning" / "Afternoon" / "Evening"
    notes          = Column(Text,        nullable=True)

    # Lifecycle
    status         = Column(
        Enum(CallbackStatus, name="callback_status"),
        nullable=False,
        default=CallbackStatus.PENDING,
        server_default=CallbackStatus.PENDING.value,
    )

    # Comms tracking
    notified_at    = Column(DateTime(timezone=True), nullable=True)

    # Staff resolution
    contacted_by   = Column(UUID(as_uuid=True),
                            ForeignKey("users.id", ondelete="SET NULL"),
                            nullable=True)
    contacted_at   = Column(DateTime(timezone=True), nullable=True)

    # Anti-spam / analytics
    ip_address     = Column(String(45),  nullable=True)
    source         = Column(String(50),  nullable=True, default="customer_app",
                            server_default="customer_app")

    # Relationships
    branch         = relationship("Branch", foreign_keys=[branch_id], lazy="selectin")
    handler        = relationship("User",   foreign_keys=[contacted_by], lazy="selectin")
