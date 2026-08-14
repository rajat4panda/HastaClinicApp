"""049 — appointment_deposit_forfeitures (P5-03)

Revision ID: 049_no_show_forfeitures
Revises:     048_domain_events

What this migration does
------------------------
Creates ``appointment_deposit_forfeitures`` — one row per no-show that
results in a deposit forfeiture decision. Captures both the policy that
was applied (``forfeit_pct_applied``, ``policy_source``) and the refund
processing state, so the row is the single audit trail for "what we
kept, what we sent back, and how it went".

What we deliberately did NOT do
-------------------------------
* **Did not modify ``payment_intents``.** The PaymentIntent state
  machine is PENDING → CAPTURED → REFUNDED. A partial refund is not in
  that machine. Adding a PARTIALLY_REFUNDED state would touch every
  consumer of the enum (P2-01 + P2-02 + P2-03). Better to record the
  partial refund alongside the intent, leaving the intent itself
  CAPTURED. If/when a full refund is issued (100% forfeiture rebate),
  the existing CAPTURED → REFUNDED transition still applies.
* **Did not introduce a credit-note table.** The Phased Plan mentions
  "create credit-note on invoice for 50%" but at no-show time the
  appointment may not have an invoice yet — deposits live on
  PaymentIntents (see PATCH_P2_01_NOTES.md). When invoicing for
  no-shows lands (separate story), this table joins onto invoices via
  ``payment_intent_id``.
* **Did not enforce row-level immutability via trigger.** The refund
  state legitimately mutates (PENDING → COMPLETED / FAILED). The audit
  trail is the row's own state-change history plus the standard
  ``audit_log`` triggers from P1-06 covering UPDATE.

Idempotency
-----------
A UNIQUE index on ``appointment_id`` ensures we cannot create two
forfeitures for the same appointment, even if the no-show event is
re-delivered (which happens — see P5-01's "at-least-once delivery"
property). The handler uses ON CONFLICT DO NOTHING semantics; a duplicate
event becomes a no-op rather than a double charge.
"""
from __future__ import annotations

from alembic import op


revision      = "049_no_show_forfeitures"
down_revision = "048_domain_events"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # ── Refund processing state ────────────────────────────────────────────
    # Lifecycle:
    #   NOT_REQUIRED   → forfeit_pct = 100% OR no deposit captured
    #   PENDING        → refundable amount > 0; Celery task enqueued
    #   COMPLETED      → Razorpay refund returned a refund id
    #   FAILED         → gateway error after all retries
    op.execute(
        """
        CREATE TYPE forfeiture_refund_status AS ENUM (
            'NOT_REQUIRED', 'PENDING', 'COMPLETED', 'FAILED'
        )
        """
    )

    op.execute(
        """
        CREATE TABLE appointment_deposit_forfeitures (
            id                   UUID         PRIMARY KEY DEFAULT gen_random_uuid(),

            -- Identity
            appointment_id       UUID         NOT NULL
                                  REFERENCES appointments(id) ON DELETE CASCADE,
            payment_intent_id    UUID         NULL
                                  REFERENCES payment_intents(id) ON DELETE SET NULL,
            branch_id            UUID         NOT NULL
                                  REFERENCES branches(id)     ON DELETE CASCADE,
            patient_id           UUID         NOT NULL
                                  REFERENCES patients(id)     ON DELETE RESTRICT,

            -- Policy snapshot — captured at decision time so a later
            -- branch-config change can't rewrite history.
            forfeit_pct_applied  NUMERIC(5,2) NOT NULL,
            policy_source        VARCHAR(20)  NOT NULL,
              -- 'BRANCH' | 'BUILTIN' | 'OVERRIDE'   (SERVICE join not yet
              -- available — appointments don't carry service_id; once
              -- the FK lands, 'SERVICE' will be added here.)

            -- Money. All in INR rupees.
            deposit_amount       NUMERIC(10,2) NOT NULL,
            forfeited_amount     NUMERIC(10,2) NOT NULL,
            refundable_amount    NUMERIC(10,2) NOT NULL,

            -- Refund pipeline state. The row is created with state
            -- NOT_REQUIRED or PENDING. The refund Celery task moves
            -- PENDING → COMPLETED / FAILED.
            refund_status        forfeiture_refund_status
                                  NOT NULL DEFAULT 'NOT_REQUIRED',
            gateway_refund_id    VARCHAR(100) NULL,
            refund_attempted_at  TIMESTAMPTZ  NULL,
            refund_completed_at  TIMESTAMPTZ  NULL,
            refund_error         TEXT         NULL,
            retry_count          INTEGER      NOT NULL DEFAULT 0,

            -- Bookkeeping
            created_at           TIMESTAMPTZ  NOT NULL DEFAULT now(),
            updated_at           TIMESTAMPTZ  NOT NULL DEFAULT now(),

            -- Money invariants — fail closed on any miscalculation.
            CONSTRAINT chk_forfeit_pct_range
                CHECK (forfeit_pct_applied >= 0 AND forfeit_pct_applied <= 100),
            CONSTRAINT chk_amounts_non_negative
                CHECK (deposit_amount   >= 0
                   AND forfeited_amount >= 0
                   AND refundable_amount >= 0),
            CONSTRAINT chk_amounts_sum_to_deposit
                CHECK (forfeited_amount + refundable_amount = deposit_amount)
        )
        """
    )

    # One forfeiture per appointment — handler relies on this for
    # idempotent ON CONFLICT DO NOTHING semantics on event re-delivery.
    op.execute(
        "CREATE UNIQUE INDEX uq_appt_deposit_forfeitures_appointment "
        "ON appointment_deposit_forfeitures (appointment_id)"
    )

    # Branch-scoped reporting (DSR shows forfeiture totals per day).
    op.execute(
        "CREATE INDEX ix_appt_deposit_forfeitures_branch_created "
        "ON appointment_deposit_forfeitures (branch_id, created_at)"
    )

    # Refund task picks up its own work via this partial index.
    op.execute(
        "CREATE INDEX ix_appt_deposit_forfeitures_refund_pending "
        "ON appointment_deposit_forfeitures (refund_status, created_at) "
        "WHERE refund_status = 'PENDING'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_appt_deposit_forfeitures_refund_pending")
    op.execute("DROP INDEX IF EXISTS ix_appt_deposit_forfeitures_branch_created")
    op.execute("DROP INDEX IF EXISTS uq_appt_deposit_forfeitures_appointment")
    op.execute("DROP TABLE IF EXISTS appointment_deposit_forfeitures")
    op.execute("DROP TYPE  IF EXISTS forfeiture_refund_status")
