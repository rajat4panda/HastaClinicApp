"""071 — Marketing automation engine (S16-01)

Revision ID: 071_marketing_automation
Revises:     070_recommendation_whatsapp_toggles

What this migration ships
-------------------------
The data layer for S16's marketing automation engine — generalising
S15.7's recommendation-WhatsApp dispatch into a multi-channel,
trigger-driven, multi-step campaign engine.

Eight new tables, plus two additive branch/patient columns:

  marketing_segments              — saved patient queries (rules JSON)
  marketing_static_lists          — frozen audience snapshots
  marketing_static_list_members   — list ↔ patient join
  marketing_campaigns             — campaign definitions
  campaign_enrollments            — patient × campaign × trigger instance
  campaign_sends                  — per-step send audit
  campaign_engagement             — delivery/open/click webhook events
  campaign_conversions            — attributed downstream invoices

  branches.marketing_campaigns_enabled  — branch kill-switch (default true)
  patients.marketing_email_opted_out    — per-patient email opt-out
                                          (whatsapp opt-out already exists
                                          from migration 070)

Why one migration not eight
---------------------------
The tables form a single feature surface. Splitting them would force a
ladder of dependencies (FK from sends → enrollments → campaigns →
segments) across multiple migrations with no intermediate state where
the partial schema is useful. One revision is easier to apply, roll
back, and squash later.

Why JSONB for steps / rules / trigger_config
--------------------------------------------
Three places use JSONB for variable-shape configuration:

  marketing_campaigns.steps          — list of {step_index, delay_hours,
                                       channel, template_key, ...}
  marketing_campaigns.trigger_config — depends on trigger_kind
  marketing_segments.rules           — list of {field, op, value}

Each could be modelled as a child table. We chose JSONB because:
  * The configs are read as a unit (always the whole list, never one row)
  * Schema evolution is decoupled from migrations (new step types ship
    as code + validation, not as table changes)
  * Query patterns don't need WHERE clauses against these blobs

Conversions and engagement, by contrast, ARE queried row-by-row for
reporting — they get proper columns.

Indexes
-------
Hot paths:
  * `campaign_enrollments(next_step_due_at, status)` — Beat tick scan
  * `campaign_enrollments(campaign_id, patient_id, status)` — dedup check
  * `campaign_sends(enrollment_id, step_index)` — per-step lookup
  * `campaign_sends(provider_message_id)` — webhook lookup (sparse, partial
                                            index where provider_message_id IS NOT NULL)
  * `campaign_conversions(campaign_id, occurred_at)` — performance report

Idempotency
-----------
All `CREATE TABLE` are `IF NOT EXISTS`, all `ADD COLUMN` are `IF NOT
EXISTS`. The migration is safe to re-run, which matters during the
phased S16 rollout.
"""
from __future__ import annotations

from alembic import op


revision      = "071_marketing_automation"
down_revision = "070_recommendation_whatsapp_toggles"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # ── Patient + Branch additive columns ───────────────────────────────────
    op.execute(
        """
        ALTER TABLE branches
            ADD COLUMN IF NOT EXISTS marketing_campaigns_enabled BOOLEAN
                NOT NULL DEFAULT true
        """
    )
    op.execute(
        """
        ALTER TABLE patients
            ADD COLUMN IF NOT EXISTS marketing_email_opted_out BOOLEAN
                NOT NULL DEFAULT false
        """
    )
    # SMS opt-out is a separate flag — patients commonly want WhatsApp
    # OR SMS but not both. v1 uses SMS only as a fallback when WABA
    # send fails (delivery unknown / not-on-whatsapp); a future direct-
    # SMS campaign would key off the same column.
    op.execute(
        """
        ALTER TABLE patients
            ADD COLUMN IF NOT EXISTS marketing_sms_opted_out BOOLEAN
                NOT NULL DEFAULT false
        """
    )

    # ── marketing_segments ──────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS marketing_segments (
            id              UUID  PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id       UUID  NOT NULL REFERENCES branches(id) ON DELETE RESTRICT,
            name            VARCHAR(200) NOT NULL,
            description     TEXT,
            rules           JSONB NOT NULL DEFAULT '[]'::jsonb,
            is_archived     BOOLEAN NOT NULL DEFAULT false,
            created_by      UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_marketing_segments_branch "
        "ON marketing_segments(branch_id) WHERE is_archived = false"
    )

    # ── marketing_static_lists ──────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS marketing_static_lists (
            id              UUID  PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id       UUID  NOT NULL REFERENCES branches(id) ON DELETE RESTRICT,
            name            VARCHAR(200) NOT NULL,
            description     TEXT,
            member_count    INTEGER NOT NULL DEFAULT 0,
            created_by      UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_marketing_static_lists_branch "
        "ON marketing_static_lists(branch_id)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS marketing_static_list_members (
            list_id     UUID NOT NULL REFERENCES marketing_static_lists(id) ON DELETE CASCADE,
            patient_id  UUID NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
            added_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (list_id, patient_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_static_list_members_patient "
        "ON marketing_static_list_members(patient_id)"
    )

    # ── marketing_campaigns ─────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS marketing_campaigns (
            id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id         UUID NOT NULL REFERENCES branches(id) ON DELETE RESTRICT,
            name              VARCHAR(200) NOT NULL,
            description       TEXT,
            status            VARCHAR(20) NOT NULL DEFAULT 'DRAFT',
            audience_kind     VARCHAR(20) NOT NULL,
            audience_ref_id   UUID,
            trigger_kind      VARCHAR(20) NOT NULL,
            trigger_config    JSONB NOT NULL DEFAULT '{}'::jsonb,
            steps             JSONB NOT NULL DEFAULT '[]'::jsonb,
            max_per_day       INTEGER NOT NULL DEFAULT 500,
            quiet_hours_start INTEGER NOT NULL DEFAULT 9,
            quiet_hours_end   INTEGER NOT NULL DEFAULT 21,
            throttle_days     INTEGER NOT NULL DEFAULT 14,
            start_at          TIMESTAMPTZ,
            end_at            TIMESTAMPTZ,
            sent_today_count  INTEGER NOT NULL DEFAULT 0,
            sent_today_date   DATE,
            created_by        UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT marketing_campaigns_status_chk CHECK (
                status IN ('DRAFT','ACTIVE','PAUSED','ARCHIVED')
            ),
            CONSTRAINT marketing_campaigns_audience_kind_chk CHECK (
                audience_kind IN ('SEGMENT','STATIC_LIST','TRIGGER_ONLY')
            ),
            CONSTRAINT marketing_campaigns_trigger_kind_chk CHECK (
                trigger_kind IN ('EVENT','CRON','MANUAL')
            ),
            CONSTRAINT marketing_campaigns_quiet_hours_chk CHECK (
                quiet_hours_start >= 0 AND quiet_hours_start <= 23
                AND quiet_hours_end >= 1 AND quiet_hours_end <= 24
                AND quiet_hours_start < quiet_hours_end
            )
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_marketing_campaigns_branch_status "
        "ON marketing_campaigns(branch_id, status)"
    )

    # ── campaign_enrollments ────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS campaign_enrollments (
            id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            campaign_id       UUID NOT NULL REFERENCES marketing_campaigns(id) ON DELETE CASCADE,
            patient_id        UUID NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
            branch_id         UUID NOT NULL REFERENCES branches(id) ON DELETE RESTRICT,
            enrolled_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            source            VARCHAR(20) NOT NULL,
            source_payload    JSONB NOT NULL DEFAULT '{}'::jsonb,
            current_step      INTEGER NOT NULL DEFAULT 0,
            status            VARCHAR(20) NOT NULL DEFAULT 'IN_PROGRESS',
            next_step_due_at  TIMESTAMPTZ,
            completed_at      TIMESTAMPTZ,
            stopped_at        TIMESTAMPTZ,
            stop_reason       VARCHAR(80),
            CONSTRAINT campaign_enrollments_status_chk CHECK (
                status IN ('IN_PROGRESS','COMPLETED','STOPPED')
            ),
            CONSTRAINT campaign_enrollments_source_chk CHECK (
                source IN ('EVENT','CRON','MANUAL')
            )
        )
        """
    )
    # The partial unique constraint enforces "at most one IN_PROGRESS
    # enrollment per (campaign, patient) pair". A patient can be enrolled
    # multiple times historically (one birthday campaign each year), but
    # only one can be active at a time.
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_campaign_enrollments_active "
        "ON campaign_enrollments(campaign_id, patient_id) "
        "WHERE status = 'IN_PROGRESS'"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_campaign_enrollments_due "
        "ON campaign_enrollments(next_step_due_at) "
        "WHERE status = 'IN_PROGRESS' AND next_step_due_at IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_campaign_enrollments_patient "
        "ON campaign_enrollments(patient_id, enrolled_at DESC)"
    )

    # ── campaign_sends ──────────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS campaign_sends (
            id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            enrollment_id        UUID NOT NULL REFERENCES campaign_enrollments(id) ON DELETE CASCADE,
            campaign_id          UUID NOT NULL REFERENCES marketing_campaigns(id) ON DELETE CASCADE,
            patient_id           UUID NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
            branch_id            UUID NOT NULL REFERENCES branches(id) ON DELETE RESTRICT,
            step_index           INTEGER NOT NULL,
            channel              VARCHAR(20) NOT NULL,
            variant_id           VARCHAR(20),
            status               VARCHAR(20) NOT NULL,
            skip_reason          VARCHAR(80),
            template_key         VARCHAR(120) NOT NULL,
            provider_message_id  VARCHAR(255),
            to_phone_suffix      VARCHAR(4),
            to_email_redacted    VARCHAR(120),
            fallback_from_send_id UUID REFERENCES campaign_sends(id) ON DELETE SET NULL,
            sent_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            error                TEXT,
            CONSTRAINT campaign_sends_channel_chk CHECK (
                channel IN ('whatsapp','email','sms')
            ),
            CONSTRAINT campaign_sends_status_chk CHECK (
                status IN ('SENT','FAILED','SKIPPED')
            )
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_campaign_sends_enrollment "
        "ON campaign_sends(enrollment_id, step_index)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_campaign_sends_campaign_sent "
        "ON campaign_sends(campaign_id, sent_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_campaign_sends_provider_msg "
        "ON campaign_sends(provider_message_id) "
        "WHERE provider_message_id IS NOT NULL"
    )

    # ── campaign_engagement ─────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS campaign_engagement (
            id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            send_id      UUID NOT NULL REFERENCES campaign_sends(id) ON DELETE CASCADE,
            kind         VARCHAR(20) NOT NULL,
            occurred_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            detail       JSONB NOT NULL DEFAULT '{}'::jsonb,
            CONSTRAINT campaign_engagement_kind_chk CHECK (
                kind IN ('DELIVERED','READ','CLICKED','BOUNCED','REPLIED','UNSUBSCRIBED','FAILED')
            )
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_campaign_engagement_send "
        "ON campaign_engagement(send_id, occurred_at DESC)"
    )

    # ── campaign_conversions ────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS campaign_conversions (
            id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            enrollment_id            UUID NOT NULL REFERENCES campaign_enrollments(id) ON DELETE CASCADE,
            campaign_id              UUID NOT NULL REFERENCES marketing_campaigns(id) ON DELETE CASCADE,
            patient_id               UUID NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
            branch_id                UUID NOT NULL REFERENCES branches(id) ON DELETE RESTRICT,
            kind                     VARCHAR(40) NOT NULL,
            source_id                UUID NOT NULL,
            occurred_at              TIMESTAMPTZ NOT NULL,
            attributed_value         NUMERIC(12,2) NOT NULL DEFAULT 0,
            attribution_window_days  INTEGER NOT NULL,
            created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT campaign_conversions_kind_chk CHECK (
                kind IN ('INVOICE_FINALIZED','APPOINTMENT_BOOKED')
            )
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_campaign_conversions_campaign "
        "ON campaign_conversions(campaign_id, occurred_at DESC)"
    )
    # The unique constraint prevents double-attribution. The same source
    # (invoice/appointment) cannot be credited to the same enrollment twice.
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_campaign_conversions_source "
        "ON campaign_conversions(enrollment_id, source_id, kind)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS campaign_conversions")
    op.execute("DROP TABLE IF EXISTS campaign_engagement")
    op.execute("DROP TABLE IF EXISTS campaign_sends")
    op.execute("DROP TABLE IF EXISTS campaign_enrollments")
    op.execute("DROP TABLE IF EXISTS marketing_campaigns")
    op.execute("DROP TABLE IF EXISTS marketing_static_list_members")
    op.execute("DROP TABLE IF EXISTS marketing_static_lists")
    op.execute("DROP TABLE IF EXISTS marketing_segments")
    op.execute("ALTER TABLE patients DROP COLUMN IF EXISTS marketing_sms_opted_out")
    op.execute("ALTER TABLE patients DROP COLUMN IF EXISTS marketing_email_opted_out")
    op.execute("ALTER TABLE branches DROP COLUMN IF EXISTS marketing_campaigns_enabled")
