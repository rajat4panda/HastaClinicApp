"""058 — Ad platform tables (S6)

Revision ID: 058_ad_platform_tables
Revises:     057_lead_attribution

Creates the three tables that hold ad-platform state:

  ad_accounts       — credentialled connections to Meta / Google
  ad_campaigns      — campaigns mirrored from the provider
  ad_spend_daily    — per-campaign, per-day spend / impressions / clicks

Plus two enum types: ad_provider, ad_account_status.

Idempotent on re-run: enum types are created via DO block guards (Postgres
has no CREATE TYPE IF NOT EXISTS), tables use CREATE TABLE IF NOT EXISTS,
indexes use IF NOT EXISTS.
"""
from alembic import op


revision = "058_ad_platform_tables"
down_revision = "057_lead_attribution"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Enum types ───────────────────────────────────────────────────────────
    # Wrapped in DO blocks so a partial previous run does not blow up
    # with "type X already exists".
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'ad_provider') THEN
                CREATE TYPE ad_provider AS ENUM ('META', 'GOOGLE');
            END IF;
        END$$;
    """)
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'ad_account_status') THEN
                CREATE TYPE ad_account_status AS ENUM
                    ('ACTIVE', 'DISABLED', 'AUTH_FAILED', 'FIXTURE');
            END IF;
        END$$;
    """)

    # ── ad_accounts ──────────────────────────────────────────────────────────
    op.execute("""
        CREATE TABLE IF NOT EXISTS ad_accounts (
            id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id               UUID REFERENCES branches(id) ON DELETE SET NULL,
            provider                ad_provider NOT NULL,
            external_account_id     VARCHAR(50) NOT NULL,
            display_name            VARCHAR(200) NOT NULL,
            access_token            TEXT,
            refresh_token           TEXT,
            developer_token         TEXT,
            extra_credentials_json  TEXT,
            status                  ad_account_status NOT NULL DEFAULT 'ACTIVE',
            last_synced_at          TIMESTAMPTZ,
            last_error              TEXT,
            created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_ad_accounts_provider_external
                UNIQUE (provider, external_account_id)
        )
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_ad_accounts_branch_id
            ON ad_accounts (branch_id)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_ad_accounts_provider
            ON ad_accounts (provider)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_ad_accounts_provider_status
            ON ad_accounts (provider, status)
    """)

    # ── ad_campaigns ─────────────────────────────────────────────────────────
    op.execute("""
        CREATE TABLE IF NOT EXISTS ad_campaigns (
            id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            ad_account_id           UUID NOT NULL REFERENCES ad_accounts(id) ON DELETE CASCADE,
            external_campaign_id    VARCHAR(50) NOT NULL,
            name                    VARCHAR(300) NOT NULL,
            provider_status         VARCHAR(50),
            objective               VARCHAR(50),
            adset_id                VARCHAR(50),
            ad_id                   VARCHAR(50),
            last_seen_at            TIMESTAMPTZ,
            created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_ad_campaigns_account_external
                UNIQUE (ad_account_id, external_campaign_id)
        )
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_ad_campaigns_ad_account_id
            ON ad_campaigns (ad_account_id)
    """)
    # Functional index for case-insensitive matching against Lead.utm_campaign.
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_ad_campaigns_name_lower
            ON ad_campaigns (LOWER(name))
    """)

    # ── ad_spend_daily ───────────────────────────────────────────────────────
    op.execute("""
        CREATE TABLE IF NOT EXISTS ad_spend_daily (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            ad_account_id   UUID NOT NULL REFERENCES ad_accounts(id) ON DELETE CASCADE,
            ad_campaign_id  UUID NOT NULL REFERENCES ad_campaigns(id) ON DELETE CASCADE,
            spend_date      DATE NOT NULL,
            impressions     INTEGER NOT NULL DEFAULT 0,
            clicks          INTEGER NOT NULL DEFAULT 0,
            spend           NUMERIC(12, 2) NOT NULL DEFAULT 0,
            currency        VARCHAR(3) NOT NULL DEFAULT 'INR',
            last_synced_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_ad_spend_campaign_date
                UNIQUE (ad_campaign_id, spend_date)
        )
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_ad_spend_ad_account_id
            ON ad_spend_daily (ad_account_id)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_ad_spend_ad_campaign_id
            ON ad_spend_daily (ad_campaign_id)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_ad_spend_date
            ON ad_spend_daily (spend_date)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_ad_spend_account_date
            ON ad_spend_daily (ad_account_id, spend_date)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ad_spend_daily")
    op.execute("DROP TABLE IF EXISTS ad_campaigns")
    op.execute("DROP TABLE IF EXISTS ad_accounts")
    op.execute("DROP TYPE IF EXISTS ad_account_status")
    op.execute("DROP TYPE IF EXISTS ad_provider")
