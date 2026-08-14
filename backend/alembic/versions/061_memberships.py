"""061 — Memberships (S9-06)

Revision ID: 061_memberships
Revises:     060_quote_payment_emi

Treatment-package membership model. Customer pays annual/quarterly
upfront; gets N units of various services per cycle; expires.

Tables:
  membership_plans            — template (name, price, billing cycle, default tenure)
  plan_entitlements           — what each plan grants (FK service + units per cycle)
  membership_subscriptions    — patient's actual subscription
  membership_entitlements     — patient's per-service balance (running counter)
  membership_redemptions      — append-only ledger of decrements

Enums:
  membership_billing_cycle  : MONTHLY | QUARTERLY | ANNUAL
  membership_status         : PENDING | ACTIVE | EXPIRED | CANCELLED | PAUSED
  redemption_source         : SERVICE | INVOICE_LINE | MANUAL | REVERSAL

PaymentIntent.purpose:
  Adds 'MEMBERSHIP_SUBSCRIPTION'. Same Razorpay flow as quotes — staff
  triggers, customer pays, webhook flips subscription PENDING → ACTIVE.

Design choices:
  - membership_entitlements is one row per (subscription, service).
    Decrementing happens atomically on redemption; we don't recompute
    from the audit log every time.
  - membership_redemptions is append-only with the running balance
    snapshot, so we can reconstruct any point-in-time without joins.
  - Subscription end_date is set on activation (start + tenure_months).
    Expiry sweep flips ACTIVE → EXPIRED when end_date passes.
  - No pause/resume in this migration. PAUSED is reserved in the enum
    for S10 but no transitions write to it yet.

All ALTERs/CREATEs use IF NOT EXISTS so re-running is safe.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision      = "061_memberships"
down_revision = "060_quote_payment_emi"
branch_labels = None
depends_on    = None


# ── New enums ──────────────────────────────────────────────────────────────


def _create_enum(name: str, values: list[str]) -> None:
    """Idempotent enum creation — Postgres has no CREATE TYPE IF NOT EXISTS."""
    op.execute(f"""
        DO $$ BEGIN
            CREATE TYPE {name} AS ENUM ({', '.join(f"'{v}'" for v in values)});
        EXCEPTION WHEN duplicate_object THEN null;
        END $$;
    """)


def upgrade() -> None:
    # ── Enums ───────────────────────────────────────────────────────────
    _create_enum("membership_billing_cycle",
                 ["MONTHLY", "QUARTERLY", "ANNUAL"])
    _create_enum("membership_status",
                 ["PENDING", "ACTIVE", "EXPIRED", "CANCELLED", "PAUSED"])
    _create_enum("redemption_source",
                 ["SERVICE", "INVOICE_LINE", "MANUAL", "REVERSAL"])

    # Add MEMBERSHIP_SUBSCRIPTION to payment_intent_purpose enum
    op.execute("""
        DO $$ BEGIN
            ALTER TYPE payment_intent_purpose
            ADD VALUE IF NOT EXISTS 'MEMBERSHIP_SUBSCRIPTION';
        EXCEPTION WHEN others THEN null;
        END $$;
    """)

    # ── membership_plans ────────────────────────────────────────────────
    op.execute("""
        CREATE TABLE IF NOT EXISTS membership_plans (
            id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id       uuid        NOT NULL REFERENCES branches(id),
            name            varchar(120) NOT NULL,
            description     text        NULL,
            price           numeric(12,2) NOT NULL,
            billing_cycle   membership_billing_cycle NOT NULL,
            tenure_months   smallint    NOT NULL,
            is_active       boolean     NOT NULL DEFAULT true,
            created_at      timestamptz NOT NULL DEFAULT now(),
            updated_at      timestamptz NOT NULL DEFAULT now()
        );
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_membership_plans_branch
        ON membership_plans (branch_id, is_active);
    """)

    # ── plan_entitlements ───────────────────────────────────────────────
    # One row per (plan, service): "Glow Annual" → facials × 12 per cycle.
    op.execute("""
        CREATE TABLE IF NOT EXISTS plan_entitlements (
            id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            plan_id           uuid NOT NULL REFERENCES membership_plans(id)
                                   ON DELETE CASCADE,
            service_id        uuid NOT NULL REFERENCES services(id),
            units_per_cycle   smallint NOT NULL,
            unlimited         boolean NOT NULL DEFAULT false,
            notes             text NULL,
            UNIQUE (plan_id, service_id)
        );
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_plan_entitlements_plan
        ON plan_entitlements (plan_id);
    """)

    # ── membership_subscriptions ────────────────────────────────────────
    op.execute("""
        CREATE TABLE IF NOT EXISTS membership_subscriptions (
            id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            patient_id        uuid NOT NULL REFERENCES patients(id),
            plan_id           uuid NOT NULL REFERENCES membership_plans(id),
            branch_id         uuid NOT NULL REFERENCES branches(id),

            status            membership_status NOT NULL DEFAULT 'PENDING',
            start_date        date NULL,
            end_date          date NULL,
            cancelled_at      timestamptz NULL,
            cancellation_reason text NULL,

            payment_intent_id uuid NULL REFERENCES payment_intents(id),
            -- captured at the moment of activation; immutable after
            price_paid        numeric(12,2) NULL,
            tenure_months     smallint NOT NULL,

            -- Renewal reminders fire on date math relative to end_date.
            renewal_reminder_t7_sent_at  timestamptz NULL,
            renewal_reminder_t1_sent_at  timestamptz NULL,

            created_at        timestamptz NOT NULL DEFAULT now(),
            updated_at        timestamptz NOT NULL DEFAULT now()
        );
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_membership_subs_patient
        ON membership_subscriptions (patient_id, status);
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_membership_subs_branch_status
        ON membership_subscriptions (branch_id, status);
    """)
    # For the daily expiry sweep
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_membership_subs_end_date_active
        ON membership_subscriptions (end_date)
        WHERE status = 'ACTIVE';
    """)

    # ── membership_entitlements ─────────────────────────────────────────
    # Per-service running counter. units_remaining decrements on redemption.
    op.execute("""
        CREATE TABLE IF NOT EXISTS membership_entitlements (
            id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            subscription_id   uuid NOT NULL REFERENCES membership_subscriptions(id)
                                   ON DELETE CASCADE,
            service_id        uuid NOT NULL REFERENCES services(id),
            units_granted     smallint NOT NULL,
            units_remaining   smallint NOT NULL,
            unlimited         boolean  NOT NULL DEFAULT false,
            created_at        timestamptz NOT NULL DEFAULT now(),
            updated_at        timestamptz NOT NULL DEFAULT now(),
            UNIQUE (subscription_id, service_id),
            CHECK (units_remaining >= 0)
        );
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_membership_ent_sub
        ON membership_entitlements (subscription_id);
    """)

    # ── membership_redemptions ──────────────────────────────────────────
    # Append-only audit log. Snapshot of remaining-after-this-redemption
    # lets us reconstruct timelines without recomputing.
    op.execute("""
        CREATE TABLE IF NOT EXISTS membership_redemptions (
            id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            entitlement_id    uuid NOT NULL REFERENCES membership_entitlements(id),
            subscription_id   uuid NOT NULL REFERENCES membership_subscriptions(id),
            source            redemption_source NOT NULL,
            -- Optional links to whatever triggered the redemption
            invoice_id        uuid NULL REFERENCES invoices(id),
            appointment_id    uuid NULL REFERENCES appointments(id),
            units_redeemed    smallint NOT NULL,
            units_remaining_after smallint NOT NULL,
            note              text NULL,
            performed_by      uuid NULL REFERENCES users(id),
            created_at        timestamptz NOT NULL DEFAULT now()
        );
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_membership_red_sub
        ON membership_redemptions (subscription_id, created_at DESC);
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS membership_redemptions CASCADE;")
    op.execute("DROP TABLE IF EXISTS membership_entitlements CASCADE;")
    op.execute("DROP TABLE IF EXISTS membership_subscriptions CASCADE;")
    op.execute("DROP TABLE IF EXISTS plan_entitlements CASCADE;")
    op.execute("DROP TABLE IF EXISTS membership_plans CASCADE;")
    op.execute("DROP TYPE IF EXISTS redemption_source;")
    op.execute("DROP TYPE IF EXISTS membership_status;")
    op.execute("DROP TYPE IF EXISTS membership_billing_cycle;")
    # Note: we do NOT remove MEMBERSHIP_SUBSCRIPTION from
    # payment_intent_purpose enum because Postgres can't drop enum values
    # without recreating the type. Leaving it is harmless.
