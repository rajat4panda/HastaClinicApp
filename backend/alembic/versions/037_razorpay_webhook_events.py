"""037 razorpay webhook events (P2-03)

Razorpay delivers webhooks at-least-once. If we act on a captured payment
twice we either double-credit a customer, duplicate an invoice push to Zoho,
or send two 'booking confirmed' WhatsApps. All of these are user-visible bugs.

Idempotency strategy:

    razorpay_webhook_events table has a UNIQUE constraint on
    (razorpay_event_id). The webhook endpoint INSERTs a row inside a
    transaction BEFORE dispatching any side effects. On duplicate delivery
    the INSERT fails with unique-violation; the endpoint logs a dedup hit
    and returns 200 without doing anything else.

Handled-vs-seen separation:

    received_at   → set on every insert (dedup happens here)
    handled_at    → set when the async handler completes
    handler_error → captured if the async handler raises; Celery will retry
                    according to its own policy and flip the error back to
                    NULL on success.

Revision ID: 037_razorpay_webhook_events
Revises:     036_payment_intents
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID


revision = "037_razorpay_webhook_events"
down_revision = "036_payment_intents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "razorpay_webhook_events",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),

        # Razorpay's own unique id for this delivery.
        # UNIQUE index is how we enforce idempotency.
        sa.Column("razorpay_event_id", sa.String(100), nullable=False, unique=True),

        # e.g. 'payment.captured', 'payment.failed', 'refund.processed'
        sa.Column("event_type", sa.String(100), nullable=False, index=True),

        # Link back to our own intent; may be NULL if event references an
        # order/payment we don't recognize (defensive — log and move on).
        sa.Column("payment_intent_id", UUID(as_uuid=True),
                  sa.ForeignKey("payment_intents.id", ondelete="SET NULL"),
                  nullable=True, index=True),

        # Full signed payload for forensic / support use.
        sa.Column("payload",    JSONB, nullable=False),
        sa.Column("signature",  sa.String(200), nullable=False),

        # Lifecycle
        sa.Column("received_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False, index=True),
        sa.Column("handled_at",  sa.DateTime(timezone=True), nullable=True),
        sa.Column("handler_error", sa.Text, nullable=True),
        sa.Column("retry_count",   sa.Integer, nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_table("razorpay_webhook_events")
