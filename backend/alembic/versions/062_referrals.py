"""062 — Referrals + patient wallet (S9-11)

Revision ID: 062_referrals
Revises:     061_memberships

Adds:
  patients
    - referral_code        char(6), unique, indexed (sparse — backfilled lazily)
    - referred_by_code     char(6), nullable (FK-by-value only, not RI-enforced
                                              because we want soft-delete semantics)

  patient_wallets         one row per patient — current credit balance
  wallet_ledger           append-only ledger of credits / debits

  referral_events         one row per referral lifecycle:
                            PENDING → CREDITED (after referee's first
                            appointment completes) or VOID (cancelled).

Why this shape:

  - patient_wallets is a 1:1 with patients but separate table so we
    don't pollute patients with mutable fields that change on every
    transaction.

  - wallet_ledger is append-only with a running balance snapshot — same
    pattern as membership_redemptions. Lets us reconstruct any
    historical balance without recomputing the whole event stream.

  - referral_events is a separate table (not just a ledger entry) so
    we can track lifecycle status (PENDING during the wait, CREDITED
    on success, VOID on cancellation) without polluting the ledger
    with state-machine concerns.

  - referral_code is generated lazily — we don't backfill all existing
    patients in this migration; the service mints a code the first time
    a patient is asked for it (either via /referrals/code or by being
    used as a referee).

Idempotent: re-running is safe (IF NOT EXISTS everywhere).
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision      = "062_referrals"
down_revision = "061_memberships"
branch_labels = None
depends_on    = None


def _create_enum(name: str, values: list[str]) -> None:
    op.execute(f"""
        DO $$ BEGIN
            CREATE TYPE {name} AS ENUM ({', '.join(f"'{v}'" for v in values)});
        EXCEPTION WHEN duplicate_object THEN null;
        END $$;
    """)


def upgrade() -> None:
    # ── Enums ───────────────────────────────────────────────────────────
    _create_enum("wallet_ledger_kind",
                 ["CREDIT_REFERRAL", "CREDIT_MANUAL",
                  "DEBIT_REDEEM", "DEBIT_EXPIRY", "DEBIT_REVERSAL"])
    _create_enum("referral_status",
                 ["PENDING", "CREDITED", "VOID"])

    # ── patients: referral_code + referred_by_code ──────────────────────
    op.execute("""
        ALTER TABLE patients
        ADD COLUMN IF NOT EXISTS referral_code    char(6) NULL;
    """)
    op.execute("""
        ALTER TABLE patients
        ADD COLUMN IF NOT EXISTS referred_by_code char(6) NULL;
    """)
    # Sparse unique index — only enforced when set
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS ix_patients_referral_code
        ON patients (referral_code)
        WHERE referral_code IS NOT NULL;
    """)
    # Lookup index for referrer resolution
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_patients_referred_by_code
        ON patients (referred_by_code)
        WHERE referred_by_code IS NOT NULL;
    """)

    # ── patient_wallets ─────────────────────────────────────────────────
    op.execute("""
        CREATE TABLE IF NOT EXISTS patient_wallets (
            id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
            patient_id      uuid        NOT NULL UNIQUE
                                          REFERENCES patients(id) ON DELETE CASCADE,
            balance         numeric(12,2) NOT NULL DEFAULT 0,
            lifetime_credit numeric(12,2) NOT NULL DEFAULT 0,
            created_at      timestamptz NOT NULL DEFAULT now(),
            updated_at      timestamptz NOT NULL DEFAULT now(),
            CHECK (balance >= 0)
        );
    """)

    # ── wallet_ledger ───────────────────────────────────────────────────
    op.execute("""
        CREATE TABLE IF NOT EXISTS wallet_ledger (
            id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
            wallet_id       uuid        NOT NULL REFERENCES patient_wallets(id)
                                          ON DELETE CASCADE,
            kind            wallet_ledger_kind NOT NULL,
            amount          numeric(12,2) NOT NULL,         -- always positive
            balance_after   numeric(12,2) NOT NULL,
            -- Optional source references (only one will typically be set)
            referral_event_id uuid NULL,
            invoice_id      uuid NULL REFERENCES invoices(id),
            note            text NULL,
            performed_by    uuid NULL REFERENCES users(id),
            created_at      timestamptz NOT NULL DEFAULT now()
        );
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_wallet_ledger_wallet_created
        ON wallet_ledger (wallet_id, created_at DESC);
    """)

    # ── referral_events ─────────────────────────────────────────────────
    op.execute("""
        CREATE TABLE IF NOT EXISTS referral_events (
            id                uuid     PRIMARY KEY DEFAULT gen_random_uuid(),
            referrer_id       uuid     NOT NULL REFERENCES patients(id),
            referee_id        uuid     NOT NULL REFERENCES patients(id),
            referrer_code     char(6)  NOT NULL,
            status            referral_status NOT NULL DEFAULT 'PENDING',
            credit_amount     numeric(12,2) NOT NULL,
            trigger_appointment_id uuid NULL REFERENCES appointments(id),
            credited_at       timestamptz NULL,
            voided_at         timestamptz NULL,
            void_reason       text NULL,
            wallet_ledger_id  uuid NULL,  -- set on CREDITED
            created_at        timestamptz NOT NULL DEFAULT now(),
            updated_at        timestamptz NOT NULL DEFAULT now(),
            -- Don't allow the same referee twice — anti-fraud
            UNIQUE (referee_id)
        );
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_referral_events_referrer_status
        ON referral_events (referrer_id, status);
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_referral_events_appointment
        ON referral_events (trigger_appointment_id)
        WHERE trigger_appointment_id IS NOT NULL;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS referral_events CASCADE;")
    op.execute("DROP TABLE IF EXISTS wallet_ledger CASCADE;")
    op.execute("DROP TABLE IF EXISTS patient_wallets CASCADE;")
    op.execute("DROP INDEX IF EXISTS ix_patients_referred_by_code;")
    op.execute("DROP INDEX IF EXISTS ix_patients_referral_code;")
    op.execute("ALTER TABLE patients DROP COLUMN IF EXISTS referred_by_code;")
    op.execute("ALTER TABLE patients DROP COLUMN IF EXISTS referral_code;")
    op.execute("DROP TYPE IF EXISTS referral_status;")
    op.execute("DROP TYPE IF EXISTS wallet_ledger_kind;")
