"""
S17-A — Lead allocation rules (CRM user allocation)

One table: lead_allocation_rules. Each row is a routing rule that the
allocation engine evaluates when a lead is created without an explicit
owner (public ad-landing intake, Meta lead forms, callback imports).

Design
------
criteria JSONB — variable-shape matching conditions:
    {"sources": ["meta_ad", "google_ad"],          # empty/absent = any
     "service_category_ids": ["<uuid>", ...],      # via interested services
     "min_score": 40}                              # lead score threshold
  JSONB rather than columns because the clinic will keep asking for new
  criteria (NeoDove ships age/state/language; ours will grow city,
  campaign, etc.). Adding a key is a code change, not a migration.

user_pool UUID[] — ORDERED list of assignee candidates. Order matters
  for ROUND_ROBIN (rotation order) and FIXED (first-available).

strategy VARCHAR + CHECK — ROUND_ROBIN | LOAD_BALANCED | FIXED.
  Plain varchar + CHECK instead of a PG enum: avoids the enum-idempotency
  ceremony (see 066/068 learnings) for a 3-value set that may grow.

last_assigned_user_id — round-robin pointer. Stored on the rule, not in
  Redis, so rotation state survives worker restarts and is visible in
  the admin UI.

max_active_leads — per-user cap counted over OPEN stages
  (NEW/CONTACTED/QUALIFIED/CONSULTED). NULL = uncapped.

reassign_idle_hours — opt-in: leads owned by pool members with no
  activity for N hours get rotated to another pool member by the
  sweep_idle_leads Celery task. NULL = never reassign.

branch_id NULL = global rule (matches leads of any branch, including
  branch-less national-campaign leads). Branch rules outrank global
  rules at the same priority.

Revision: 073_lead_allocation
Revises:  072_marketing_preference_audit
"""
from alembic import op

revision      = "073_lead_allocation"
down_revision = "072_marketing_preference_audit"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS lead_allocation_rules (
            id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id              UUID REFERENCES branches(id) ON DELETE CASCADE,
            name                   VARCHAR(120) NOT NULL,
            is_active              BOOLEAN NOT NULL DEFAULT TRUE,
            priority               INTEGER NOT NULL DEFAULT 100,
            criteria               JSONB NOT NULL DEFAULT '{}'::jsonb,
            strategy               VARCHAR(20) NOT NULL DEFAULT 'ROUND_ROBIN',
            user_pool              UUID[] NOT NULL,
            max_active_leads       INTEGER,
            reassign_idle_hours    INTEGER,
            last_assigned_user_id  UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT lar_strategy_chk CHECK (
                strategy IN ('ROUND_ROBIN','LOAD_BALANCED','FIXED')
            ),
            CONSTRAINT lar_pool_nonempty_chk CHECK (
                array_length(user_pool, 1) >= 1
            ),
            CONSTRAINT lar_cap_positive_chk CHECK (
                max_active_leads IS NULL OR max_active_leads >= 1
            ),
            CONSTRAINT lar_idle_positive_chk CHECK (
                reassign_idle_hours IS NULL OR reassign_idle_hours >= 1
            )
        )
        """
    )
    # Engine query shape: active rules for (branch OR global), ordered by
    # priority. Partial index keeps it tight.
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_lar_active_branch_priority
            ON lead_allocation_rules (branch_id, priority)
            WHERE is_active
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS lead_allocation_rules")
