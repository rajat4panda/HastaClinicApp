"""036 payment intents (P2-02)

The PaymentIntent is the upstream lifecycle object that tracks a Razorpay order
from creation through capture or failure. It is distinct from the existing
Payment model:

    PaymentIntent  →  "we asked Razorpay for an order; here is its lifecycle"
    Payment        →  "money hit the books; post to ledger, reconcile at EOD"

One PaymentIntent exists per gateway order. On successful capture the
PaymentIntent transitions to CAPTURED and a Payment row is created downstream
by the payment service. This separation lets us:

  - reason about gateway state separately from accounting state
  - retry on transient gateway errors without creating duplicate Payments
  - audit every step of the handshake with Razorpay

States:
    PENDING   → order created at Razorpay, awaiting payment
    CAPTURED  → payment.captured webhook received, signature verified
    FAILED    → payment.failed webhook, or Razorpay returned an error
    REFUNDED  → a refund intent was issued against this capture

A PaymentIntent can be linked to EITHER an appointment (deposit flow) OR
an invoice (checkout flow), but not both. CHECK constraint enforces this.

Revision ID: 036_payment_intents
Revises:     035_deposit_policy_fields

NOTE ON ENUM CREATION
---------------------
We let SQLAlchemy's CreateEnumType DDL own the enum lifecycle rather than
issuing op.execute("CREATE TYPE ...") ourselves. The asyncpg dialect in
SQLAlchemy 2.0 walks every column's enum in `visit_enum` during create_table
and tries to CREATE TYPE — if we ALSO issued an explicit CREATE TYPE
beforehand, the second one duplicates and the migration aborts. So: first
column to reference each enum has create_type=True; any subsequent usage
would pass create_type=False (none in this migration).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID


revision = "036_payment_intents"
down_revision = "035_deposit_policy_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "payment_intents",
        # ── Primary + timestamps ─────────────────────────────────────────────
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),

        # ── Tenancy (branch scope for reporting) ─────────────────────────────
        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="RESTRICT"),
                  nullable=False, index=True),

        # ── What this intent is for (exactly one of these two) ───────────────
        # First (and only) appearance of payment_intent_purpose enum — let
        # SQLAlchemy CREATE TYPE it.
        sa.Column("purpose",
                  sa.Enum("APPOINTMENT_DEPOSIT", "INVOICE_CHECKOUT",
                          name="payment_intent_purpose", create_type=True),
                  nullable=False),
        sa.Column("appointment_id", UUID(as_uuid=True),
                  sa.ForeignKey("appointments.id", ondelete="SET NULL"),
                  nullable=True, index=True),
        sa.Column("invoice_id", UUID(as_uuid=True),
                  sa.ForeignKey("invoices.id", ondelete="SET NULL"),
                  nullable=True, index=True),

        # ── Who the money is from ────────────────────────────────────────────
        sa.Column("customer_id", UUID(as_uuid=True),
                  sa.ForeignKey("customers.id", ondelete="SET NULL"),
                  nullable=True, index=True),
        sa.Column("patient_id", UUID(as_uuid=True),
                  sa.ForeignKey("patients.id", ondelete="SET NULL"),
                  nullable=True, index=True),

        # ── Money ────────────────────────────────────────────────────────────
        # We store the headline amount in rupees (14,2) and the paise amount
        # separately because Razorpay works in paise. Storing both avoids
        # float-rounding bugs at reconciliation time.
        sa.Column("amount",       sa.Numeric(14, 2), nullable=False),
        sa.Column("amount_paise", sa.BigInteger,      nullable=False),
        sa.Column("currency",     sa.String(3), nullable=False, server_default="INR"),

        # ── Gateway (open for future providers; only RAZORPAY today) ─────────
        # First appearance of payment_gateway_provider enum.
        sa.Column("gateway",
                  sa.Enum("RAZORPAY", name="payment_gateway_provider",
                          create_type=True),
                  nullable=False, server_default="RAZORPAY"),
        sa.Column("gateway_order_id",   sa.String(100), nullable=True,
                  unique=True, index=True),  # rzp order_id
        sa.Column("gateway_payment_id", sa.String(100), nullable=True, index=True),
        sa.Column("gateway_signature",  sa.String(200), nullable=True),
        sa.Column("receipt",            sa.String(80),  nullable=True),

        # ── State ────────────────────────────────────────────────────────────
        # First appearance of payment_intent_status enum.
        sa.Column("status",
                  sa.Enum("PENDING", "CAPTURED", "FAILED", "REFUNDED",
                          name="payment_intent_status", create_type=True),
                  nullable=False, server_default="PENDING", index=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_at",   sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_code",    sa.String(100), nullable=True),
        sa.Column("failure_reason",  sa.Text, nullable=True),

        # Full gateway response envelope for forensic debugging.
        sa.Column("gateway_metadata", JSONB, nullable=True),

        # ── Idempotency key from client (Retry-safe order creation) ──────────
        # Clients that retry POST /booking must send the same key so we return
        # the existing intent instead of creating a new Razorpay order.
        sa.Column("idempotency_key", sa.String(100), nullable=True,
                  unique=True, index=True),
    )

    # XOR: exactly one of (appointment_id, invoice_id) must be present,
    # and it must match the purpose.
    op.create_check_constraint(
        "ck_payment_intent_target_xor",
        "payment_intents",
        "(purpose = 'APPOINTMENT_DEPOSIT' AND appointment_id IS NOT NULL "
        " AND invoice_id IS NULL) OR "
        "(purpose = 'INVOICE_CHECKOUT'    AND invoice_id     IS NOT NULL "
        " AND appointment_id IS NULL)",
    )

    # Amount sanity
    op.create_check_constraint(
        "ck_payment_intent_amount_positive",
        "payment_intents",
        "amount > 0 AND amount_paise > 0",
    )

    # Look up intent by gateway order id (webhook handler's primary query).
    op.create_index(
        "ix_payment_intents_status_created",
        "payment_intents",
        ["status", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_payment_intents_status_created", table_name="payment_intents")
    op.drop_constraint("ck_payment_intent_amount_positive", "payment_intents", type_="check")
    op.drop_constraint("ck_payment_intent_target_xor", "payment_intents", type_="check")
    op.drop_table("payment_intents")

    # Enums must be dropped explicitly — SQLAlchemy's drop_table does not
    # cascade into them when they are referenced by no other tables.
    op.execute("DROP TYPE IF EXISTS payment_gateway_provider")
    op.execute("DROP TYPE IF EXISTS payment_intent_purpose")
    op.execute("DROP TYPE IF EXISTS payment_intent_status")
