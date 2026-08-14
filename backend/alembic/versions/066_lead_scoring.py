"""066 — Lead scoring v1 (S12-01)

Revision ID: 066_lead_scoring
Revises:     065_clinical_progress_tracking

What this migration ships
-------------------------
Adds four columns to ``leads`` plus a small enum so each lead has a
denormalised score the staff app can sort and filter on without
re-running the rule engine per row.

  score              0–100 integer; floor at 0, ceiling at 100
  score_bucket       enum: COLD / WARM / HOT / VERY_HOT
  score_factors      JSONB — list of {category, factor, points} dicts
                     so the UI can show "+25 referral source, +18 booked
                     consult within 24h" instead of an opaque number
  score_updated_at   when the score was last recomputed

What this migration deliberately does NOT do
--------------------------------------------
* **Does not create a per-branch scoring config table.** v1 ships
  sensible default weights as module-level constants. Per-branch
  tuning is a follow-up (S12.5) once we see which weights actually
  matter to which clinic. A config table now would be premature
  abstraction — every weight tweak would touch a new admin page that
  no clinic has asked for yet.

* **Does not model "lead source" as an enum.** That decision was made
  in S4.1 (see ``Lead.source`` docstring) and is right: marketing
  invents new sources continuously. Scoring reads the string column
  and falls back to ``unknown`` weight when it doesn't recognise the
  value.

* **Does not introduce a separate score_history table.** Pure
  recomputation from the lead + activities is deterministic given the
  current weights. If we ever want time-series score charts we can
  materialise from ``lead_activities`` retroactively without losing
  data.

Idempotency
-----------
Every ALTER uses ``ADD COLUMN IF NOT EXISTS`` so a partial-failure
rerun is safe. The default value back-fills existing rows to score=0,
bucket=COLD, factors=[] — which is correct: any existing lead picks
up its real score on the next mutation (or on the nightly sweep).

Indexing rationale
------------------
The sales-team query that matters: "hottest open leads for my branch".
That's filter on (branch_id, stage NOT IN ('WON','LOST')) ordered by
score DESC. We add ``ix_leads_branch_stage_score`` for this exact shape.
The existing ``ix_leads_branch_stage_created`` stays as-is for the
default created_at sort.
"""
from __future__ import annotations

from alembic import op


revision      = "066_lead_scoring"
down_revision = "065_clinical_progress_tracking"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # ── Bucket enum ───────────────────────────────────────────────────────
    # Lifecycle:
    #   COLD     [ 0..30]  — stale, low-quality, or far down the funnel
    #   WARM     [31..60]  — worth contacting, normal CRM priority
    #   HOT      [61..80]  — flag in UI, prioritise outreach today
    #   VERY_HOT [81..100] — alert the SDR / branch manager immediately
    op.execute(
        """
        CREATE TYPE lead_score_bucket AS ENUM (
            'COLD', 'WARM', 'HOT', 'VERY_HOT'
        )
        """
    )

    # ── New columns ───────────────────────────────────────────────────────
    op.execute(
        """
        ALTER TABLE leads
            ADD COLUMN IF NOT EXISTS score INTEGER NOT NULL DEFAULT 0
        """
    )
    op.execute(
        """
        ALTER TABLE leads
            ADD COLUMN IF NOT EXISTS score_bucket lead_score_bucket
                NOT NULL DEFAULT 'COLD'
        """
    )
    op.execute(
        """
        ALTER TABLE leads
            ADD COLUMN IF NOT EXISTS score_factors JSONB
                NOT NULL DEFAULT '[]'::jsonb
        """
    )
    op.execute(
        """
        ALTER TABLE leads
            ADD COLUMN IF NOT EXISTS score_updated_at TIMESTAMPTZ NULL
        """
    )

    # Range guard — without this nothing stops a future bug writing 150
    # or -7. CHECK is cheap; we want this safety net at the DB layer.
    op.execute(
        """
        ALTER TABLE leads
            ADD CONSTRAINT ck_leads_score_range
                CHECK (score >= 0 AND score <= 100)
        """
    )

    # Hot-leads query: per-branch, exclude closed stages, order by score DESC.
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_leads_branch_stage_score
            ON leads (branch_id, stage, score DESC)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_leads_branch_stage_score")
    op.execute("ALTER TABLE leads DROP CONSTRAINT IF EXISTS ck_leads_score_range")
    op.execute("ALTER TABLE leads DROP COLUMN IF EXISTS score_updated_at")
    op.execute("ALTER TABLE leads DROP COLUMN IF EXISTS score_factors")
    op.execute("ALTER TABLE leads DROP COLUMN IF EXISTS score_bucket")
    op.execute("ALTER TABLE leads DROP COLUMN IF EXISTS score")
    op.execute("DROP TYPE IF EXISTS lead_score_bucket")
