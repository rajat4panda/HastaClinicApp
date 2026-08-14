"""060 — Quote payment + EMI fields (S8)

Revision ID: 060_quote_payment_emi
Revises:     059_quotes

Extends:
  payment_intents
    - purpose enum: add 'QUOTE_DEPOSIT', 'QUOTE_FULL'
    - quote_id FK to quotes (nullable)
    - emi_tenure_months    (small int, nullable)
    - emi_monthly_amount   (numeric, nullable)
    - emi_provider_plan_id (varchar 100, nullable)
    - is_emi               (boolean, default false)

  quotes
    - deposit_pct          (numeric 5,2, nullable — 0..100)
    - deposit_amount       (numeric 12,2, nullable — derived but cached)
    - deposit_collected_at (timestamptz, nullable)
    - paid_at              (timestamptz, nullable — full payment)
    - allow_emi            (boolean, default false — staff opt-in per quote)

Why these fields live on quotes (not payment_intents):
  - deposit_pct is a quote-level config the staff sets at creation. It's
    the *policy* for that quote.
  - deposit_collected_at and paid_at are caches of the latest CAPTURED
    PaymentIntent. We could derive from joins but reads are far more
    frequent than writes, and the customer accept page is a public
    endpoint that needs to render quickly without JOIN overhead.
  - allow_emi lets staff disable EMI for low-ticket quotes where the
    interest overhead isn't worth it.

Idempotent via ADD COLUMN IF NOT EXISTS + DO-block enum guards.
"""
from alembic import op


revision = "060_quote_payment_emi"
down_revision = "059_quotes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Extend payment_intent_purpose enum ──────────────────────────────────
    # ALTER TYPE ... ADD VALUE doesn't support IF NOT EXISTS in older
    # Postgres, so we wrap in a DO block that checks pg_enum.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_enum
                 WHERE enumtypid = 'payment_intent_purpose'::regtype
                   AND enumlabel = 'QUOTE_DEPOSIT'
            ) THEN
                ALTER TYPE payment_intent_purpose ADD VALUE 'QUOTE_DEPOSIT';
            END IF;
        END$$;
    """)
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_enum
                 WHERE enumtypid = 'payment_intent_purpose'::regtype
                   AND enumlabel = 'QUOTE_FULL'
            ) THEN
                ALTER TYPE payment_intent_purpose ADD VALUE 'QUOTE_FULL';
            END IF;
        END$$;
    """)

    # ── Extend payment_intents ──────────────────────────────────────────────
    op.execute("""
        ALTER TABLE payment_intents
            ADD COLUMN IF NOT EXISTS quote_id            UUID REFERENCES quotes(id) ON DELETE SET NULL,
            ADD COLUMN IF NOT EXISTS is_emi              BOOLEAN NOT NULL DEFAULT false,
            ADD COLUMN IF NOT EXISTS emi_tenure_months   SMALLINT,
            ADD COLUMN IF NOT EXISTS emi_monthly_amount  NUMERIC(12, 2),
            ADD COLUMN IF NOT EXISTS emi_provider_plan_id VARCHAR(100)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_payment_intents_quote_id
        ON payment_intents (quote_id)
    """)
    # Partial index: only the few intents that are EMIs need to be queried
    # by tenure (for the EMI-aging report in S9).
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_payment_intents_emi_tenure
        ON payment_intents (emi_tenure_months)
        WHERE is_emi = true
    """)

    # ── Extend quotes ───────────────────────────────────────────────────────
    op.execute("""
        ALTER TABLE quotes
            ADD COLUMN IF NOT EXISTS deposit_pct          NUMERIC(5, 2),
            ADD COLUMN IF NOT EXISTS deposit_amount       NUMERIC(12, 2),
            ADD COLUMN IF NOT EXISTS deposit_collected_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS paid_at              TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS allow_emi            BOOLEAN NOT NULL DEFAULT false
    """)
    # Validity: deposit_pct must be between 0 and 100 if set. Done as a
    # CHECK rather than at the app layer because PaymentIntentService
    # has multiple call sites.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'ck_quotes_deposit_pct_range'
            ) THEN
                ALTER TABLE quotes
                    ADD CONSTRAINT ck_quotes_deposit_pct_range
                    CHECK (deposit_pct IS NULL OR (deposit_pct >= 0 AND deposit_pct <= 100));
            END IF;
        END$$;
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE quotes DROP CONSTRAINT IF EXISTS ck_quotes_deposit_pct_range")
    op.execute("""
        ALTER TABLE quotes
            DROP COLUMN IF EXISTS allow_emi,
            DROP COLUMN IF EXISTS paid_at,
            DROP COLUMN IF EXISTS deposit_collected_at,
            DROP COLUMN IF EXISTS deposit_amount,
            DROP COLUMN IF EXISTS deposit_pct
    """)
    op.execute("DROP INDEX IF EXISTS ix_payment_intents_emi_tenure")
    op.execute("DROP INDEX IF EXISTS ix_payment_intents_quote_id")
    op.execute("""
        ALTER TABLE payment_intents
            DROP COLUMN IF EXISTS emi_provider_plan_id,
            DROP COLUMN IF EXISTS emi_monthly_amount,
            DROP COLUMN IF EXISTS emi_tenure_months,
            DROP COLUMN IF EXISTS is_emi,
            DROP COLUMN IF EXISTS quote_id
    """)
    # ENUM value removal is not supported in Postgres without recreating
    # the type. Leaving 'QUOTE_DEPOSIT' / 'QUOTE_FULL' in place is safe —
    # nothing references them after this rollback.
