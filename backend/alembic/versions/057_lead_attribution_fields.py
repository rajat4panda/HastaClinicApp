"""057 — Lead attribution fields (S6)

Revision ID: 057_lead_attribution
Revises:     056_lead_sla_alert

Adds the rest of the standard UTM tuple plus click IDs, cookie IDs, and
landing context, so the lead row carries enough provenance for:

  - CPL / ROAS aggregation by campaign (utm_campaign × created_at index)
  - Server-side conversion uplink to Meta / Google (gclid, fbclid, fbp, fbc)
  - Debugging mis-tagged campaigns (referrer, landing_url)
  - Cheap "is this lead attributed?" check (attribution_captured_at)

Idempotent on re-run: every ALTER uses ADD COLUMN IF NOT EXISTS and the
index uses CREATE INDEX IF NOT EXISTS.

No backfill is performed — existing rows simply have NULLs in the new
columns. Downstream aggregations treat NULL utm_campaign as "untracked /
organic" and count those leads against the "direct" pseudo-source.
"""
from alembic import op


revision = "057_lead_attribution"
down_revision = "056_lead_sla_alert"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Add columns ──────────────────────────────────────────────────────────
    # Single ALTER TABLE with multiple ADD COLUMN clauses would be one
    # round-trip, but ADD COLUMN IF NOT EXISTS does not compose well in
    # that form on older Postgres releases. Doing them one-at-a-time
    # keeps the migration trivially idempotent on a partial previous run.
    for stmt in (
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS utm_term VARCHAR(100)",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS utm_content VARCHAR(200)",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS gclid VARCHAR(200)",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS fbclid VARCHAR(200)",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS fbp VARCHAR(100)",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS fbc VARCHAR(200)",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS referrer TEXT",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS landing_url TEXT",
        "ALTER TABLE leads ADD COLUMN IF NOT EXISTS attribution_captured_at TIMESTAMPTZ",
    ):
        op.execute(stmt)

    # ── Index for CPL aggregation ────────────────────────────────────────────
    # Postgres doesn't have a great way to detect dead seq scans before
    # they hit production; we add this preemptively because the CPL
    # dashboard's primary filter is (utm_campaign, date range).
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_leads_utm_campaign_created
        ON leads (utm_campaign, created_at)
        WHERE utm_campaign IS NOT NULL
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_leads_utm_campaign_created")
    for col in (
        "attribution_captured_at",
        "landing_url",
        "referrer",
        "fbc",
        "fbp",
        "fbclid",
        "gclid",
        "utm_content",
        "utm_term",
    ):
        op.execute(f"ALTER TABLE leads DROP COLUMN IF EXISTS {col}")
