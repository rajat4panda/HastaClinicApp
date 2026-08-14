"""056 — Lead SLA alert throttle column (S5)

Revision ID: 056_lead_sla_alert
Revises:     055_leads

Adds:
  - leads.last_sla_alert_at — when the SLA sweep last alerted on this lead.
    Used to throttle re-alerts (default 24h).

Idempotent on re-run: uses ADD COLUMN IF NOT EXISTS so a partial
previous attempt won't blow up.
"""
from alembic import op

revision = "056_lead_sla_alert"
down_revision = "055_leads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE leads
        ADD COLUMN IF NOT EXISTS last_sla_alert_at TIMESTAMPTZ
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_leads_stage_alert
        ON leads (stage, last_sla_alert_at)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_leads_stage_alert")
    op.execute("ALTER TABLE leads DROP COLUMN IF EXISTS last_sla_alert_at")
