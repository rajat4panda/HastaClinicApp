"""
RazorpayWebhookEvent model — P2-03.

Idempotency table for Razorpay webhook deliveries. UNIQUE constraint on
razorpay_event_id is the dedup mechanism; the webhook endpoint inserts a
row before dispatching any side effects, and a duplicate delivery fails at
INSERT and returns 200 without re-processing.
"""
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql import func

from .base import Base, UUIDMixin


class RazorpayWebhookEvent(UUIDMixin, Base):
    __tablename__ = "razorpay_webhook_events"

    # Razorpay's per-delivery unique id — the dedup key.
    razorpay_event_id = Column(String(100), nullable=False, unique=True)

    # e.g. 'payment.captured', 'payment.failed', 'refund.processed'
    event_type = Column(String(100), nullable=False, index=True)

    # May be NULL if we don't recognize the referenced order/payment
    # (defensive — log and move on).
    payment_intent_id = Column(
        UUID(as_uuid=True),
        ForeignKey("payment_intents.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    payload   = Column(JSONB, nullable=False)
    signature = Column(String(200), nullable=False)

    # Lifecycle
    received_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False, index=True,
    )
    handled_at    = Column(DateTime(timezone=True), nullable=True)
    handler_error = Column(Text, nullable=True)
    retry_count   = Column(Integer, nullable=False, default=0)

    def __repr__(self) -> str:
        handled = "handled" if self.handled_at else "pending"
        return (
            f"<RazorpayWebhookEvent {self.razorpay_event_id} "
            f"{self.event_type} [{handled}]>"
        )
