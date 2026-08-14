"""070 — Recommendation WhatsApp toggles (S15.7-01)

Revision ID: 070_recommendation_whatsapp_toggles
Revises:     069_service_category_normalization

What this migration ships
-------------------------
Two boolean columns, both with safe defaults:

  branches.rec_whatsapp_enabled         default true
  patients.marketing_whatsapp_opted_out default false

These two columns control the recommendation-driven WhatsApp dispatch
that ships in S15.7's handler. Together they define the legal +
operational gates:

  Send only if
    branch.rec_whatsapp_enabled = true
    AND patient.marketing_whatsapp_opted_out = false

What this migration deliberately does NOT do
--------------------------------------------
* No new tables. The dispatch audit trail lives in
  ``recommendation_interactions`` (S15 schema), using kind='SHOWN'
  with a 'channel=whatsapp' detail flag.
* No quiet-hours config column. v1 hard-codes 09:00-21:00 IST in the
  handler. A per-branch quiet-hours window is a future enhancement.
* No throttle-window column. v1 hard-codes 14 days. Per-branch tuning
  ships if/when we have data showing the defaults don't fit.
* No opt-in trickery. Patients default to OPTED IN (the column is
  named with a NEGATIVE polarity so the migration default
  ``DEFAULT false`` means "not opted out" = "may receive"). This
  matches Indian DPDP expectations for clinic-existing-patient
  marketing comms, while the column itself gives us a clean lever for
  per-patient opt-out the moment a UI surfaces it.

Why default-on for branches
---------------------------
Existing clinics that already use the platform have implicitly
consented to engine-driven outreach by enabling the recommendation
engine (S15). If they want to disable WhatsApp specifically, they
flip the toggle. Default-off would mean S15.7 ships dark — no clinic
gets the benefit without separate action.

Idempotency
-----------
``ADD COLUMN IF NOT EXISTS`` lets the migration re-run safely. The
column defaults ensure existing rows pick up sensible values without
a separate UPDATE step.
"""
from __future__ import annotations

from alembic import op


revision      = "070_recommendation_whatsapp_toggles"
down_revision = "069_service_category_normalization"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE branches
            ADD COLUMN IF NOT EXISTS rec_whatsapp_enabled BOOLEAN
                NOT NULL DEFAULT true
        """
    )
    op.execute(
        """
        ALTER TABLE patients
            ADD COLUMN IF NOT EXISTS marketing_whatsapp_opted_out BOOLEAN
                NOT NULL DEFAULT false
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE patients DROP COLUMN IF EXISTS marketing_whatsapp_opted_out")
    op.execute("ALTER TABLE branches DROP COLUMN IF EXISTS rec_whatsapp_enabled")
