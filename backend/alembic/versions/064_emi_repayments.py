"""064 — EMI repayment events (S10-08)

Revision ID: 064_emi_repayments
Revises:     063_invoice_membership_redemption

Adds:
  emi_repayment_events    one row per EMI installment paid (or expected)

Background
----------
Razorpay Affordability doesn't push per-installment webhooks — the bank
holds the cardholder agreement and Razorpay sees only the initial
capture. So "real EMI repayment data via gateway webhooks" doesn't
exist as a feature.

What we CAN do:
  - When payment.captured fires for an EMI PaymentIntent, record it
    here as installment 1 (source=GATEWAY_CAPTURE).
  - Allow staff to manually mark installments 2..N as paid through
    an admin endpoint (source=STAFF_CONFIRMED), e.g. after the customer
    forwards a bank confirmation SMS.
  - The EMI ageing report joins on this table to surface actual paid
    installments vs the projected schedule. Where no rows exist
    past installment 1, it falls back to the projection logic from S9.

Idempotent migration; safe to re-run.
"""
from __future__ import annotations

from alembic import op

revision      = "064_emi_repayments"
down_revision = "063_invoice_membership_redemption"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE emi_repayment_source AS ENUM (
                'GATEWAY_CAPTURE',
                'STAFF_CONFIRMED',
                'IMPORTED'
            );
        EXCEPTION WHEN duplicate_object THEN null;
        END $$;
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS emi_repayment_events (
            id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            payment_intent_id   uuid NOT NULL REFERENCES payment_intents(id)
                                  ON DELETE CASCADE,
            installment_number  smallint NOT NULL,        -- 1, 2, 3...
            amount              numeric(12,2) NOT NULL,
            paid_on             date NOT NULL,
            source              emi_repayment_source NOT NULL,
            gateway_payment_id  varchar(100) NULL,        -- razorpay payment id (source=GATEWAY_CAPTURE)
            note                text NULL,
            confirmed_by        uuid NULL REFERENCES users(id),
            created_at          timestamptz NOT NULL DEFAULT now(),
            -- One installment number per intent
            UNIQUE (payment_intent_id, installment_number)
        );
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_emi_repayments_intent
        ON emi_repayment_events (payment_intent_id);
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_emi_repayments_paid_on
        ON emi_repayment_events (paid_on);
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_emi_repayments_paid_on;")
    op.execute("DROP INDEX IF EXISTS ix_emi_repayments_intent;")
    op.execute("DROP TABLE IF EXISTS emi_repayment_events CASCADE;")
    op.execute("DROP TYPE IF EXISTS emi_repayment_source;")
