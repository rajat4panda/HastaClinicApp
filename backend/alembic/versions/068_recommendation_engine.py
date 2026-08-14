"""068 — AI Recommendation Engine v1 (S15-01)

Revision ID: 068_recommendation_engine
Revises:     067_staff_incentives

What this migration ships
-------------------------
Three new tables and the eligibility config columns on ``branches``.
After this migration, the platform can:

  * Generate per-patient recommendations from a rule scorer + a CF
    scorer, blended into one ranked list
  * Snooze / dismiss / convert / recompute individual recs
  * Track conversion (rec → invoice line within N days)
  * Configure per-branch eligibility thresholds

  recommendations            one row per (patient, type, item) — composite unique
  recommendation_interactions audit log: shown, snoozed, dismissed, converted
  cf_item_similarities       precomputed item-item similarity matrix

What this migration deliberately does NOT do
--------------------------------------------
* **No vector index or embedding column.** The CF scorer uses precomputed
  cosine similarity on the (patient × service) co-occurrence matrix.
  That ships in S15+ if the rule scorer + CF blend isn't enough.
* **No customer-side recommendation feed.** The customer app sees its
  own treatments and packages, not "what we want to sell you next" —
  pushing recs into the customer feed would change the trust dynamic.
* **No automatic WhatsApp upsell.** The schema emits the
  RECOMMENDATION_GENERATED event so a future S15.5 can subscribe to
  it, but v1 does not handle it. In-app surface only per the sprint
  scope confirmation.
* **No multi-armed bandit / exploration logic.** Every patient gets
  the engine's best guess. Exploration ("show this rec to 5% of
  patients to learn") is a meta-layer added on top once we have
  baseline conversion numbers — S16+ territory.

Idempotency
-----------
The composite UNIQUE on ``recommendations
(patient_id, recommendation_type, item_id_uuid_or_null)`` ensures the
engine's daily sweep updates existing rows rather than producing
duplicates. The same guard applies to ``cf_item_similarities
(item_a_id, item_b_id)`` so the similarity rebuild is also safe.

Indexing rationale
------------------
Three query shapes that matter:
  1. "Open recs for patient X, sorted by score" — covered by
     (patient_id, status, score DESC).
  2. "All recs in branch B with HIGH confidence in the last 30 days"
     — covered by (branch_id, confidence, generated_at DESC).
  3. "Item-item lookup: 'what's similar to service S?'" —
     covered by (item_a_id, similarity DESC).
"""
from __future__ import annotations

from alembic import op


revision      = "068_recommendation_engine"
down_revision = "067_staff_incentives"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # ── Enums ─────────────────────────────────────────────────────────────
    op.execute(
        """
        CREATE TYPE recommendation_type AS ENUM (
            'NEXT_PACKAGE',           -- "patients on your laser curve usually buy the 12-session bundle"
            'COMPLEMENTARY_SERVICE',  -- "patients who book facials also book consult"
            'REENGAGEMENT',           -- "lapsed patient — re-engage with X service"
            'POST_TREATMENT_FOLLOWUP', -- "consult was 14 days ago, schedule the follow-up"
            'PLATEAU_RESPONSE',       -- "patient plateaued; offer the booster session"
            'GOAL_REACHED_UPSELL',    -- "goal achieved; offer the maintenance plan"
            'BIRTHDAY_OFFER'          -- "birthday in 7 days; offer a service voucher"
        )
        """
    )

    op.execute(
        """
        CREATE TYPE recommendation_status AS ENUM (
            'OPEN',       -- visible in the UI; eligible for conversion
            'SNOOZED',    -- temporarily hidden; reappears at snoozed_until
            'DISMISSED',  -- permanently hidden for this patient
            'CONVERTED',  -- the patient bought the recommended thing
            'EXPIRED'     -- aged out without action (configurable per type)
        )
        """
    )

    op.execute(
        """
        CREATE TYPE recommendation_confidence AS ENUM (
            'LOW',     -- score 0.0 - 0.4
            'MEDIUM',  -- 0.4 - 0.7
            'HIGH'     -- 0.7 - 1.0
        )
        """
    )

    op.execute(
        """
        CREATE TYPE recommendation_source AS ENUM (
            'RULE',     -- emitted by the rule scorer
            'CF',       -- emitted by the collaborative-filter scorer
            'HYBRID'    -- blended score (max of both, with CF discount)
        )
        """
    )

    op.execute(
        """
        CREATE TYPE recommendation_interaction_kind AS ENUM (
            'GENERATED',  -- engine created or updated the rec
            'SHOWN',      -- the staff UI displayed the rec
            'SNOOZED',
            'DISMISSED',
            'RESURFACED', -- snoozed window expired; rec became OPEN again
            'CONVERTED'
        )
        """
    )

    # ── Eligibility config columns on branches ────────────────────────────
    # Default is "strict" per the sprint design — but a Branch Manager
    # can loosen via Reports → Recommendations settings.
    op.execute(
        """
        ALTER TABLE branches
            ADD COLUMN IF NOT EXISTS rec_min_completed_appointments INTEGER
                NOT NULL DEFAULT 5,
            ADD COLUMN IF NOT EXISTS rec_require_progress_measurement BOOLEAN
                NOT NULL DEFAULT true
        """
    )

    # ── recommendations ─────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE recommendations (
            id            UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            patient_id    UUID         NOT NULL
                            REFERENCES patients(id) ON DELETE CASCADE,
            branch_id     UUID         NOT NULL
                            REFERENCES branches(id) ON DELETE CASCADE,

            recommendation_type recommendation_type   NOT NULL,
            status              recommendation_status NOT NULL DEFAULT 'OPEN',
            source              recommendation_source NOT NULL,
            confidence          recommendation_confidence NOT NULL,

            -- The thing being recommended. Polymorphic by recommendation_type:
            --   NEXT_PACKAGE         → packages.id
            --   COMPLEMENTARY_SERVICE → services.id
            --   POST_TREATMENT_FOLLOWUP → services.id (the follow-up service)
            --   REENGAGEMENT, PLATEAU_RESPONSE, GOAL_REACHED_UPSELL → services.id or NULL
            --   BIRTHDAY_OFFER → services.id or NULL (generic voucher)
            -- The item_kind column tells which table to join against.
            item_id     UUID NULL,
            item_kind   VARCHAR(40) NULL,    -- 'service' | 'package' | NULL for type-only recs

            -- 0.0 - 1.0
            score       NUMERIC(4, 3) NOT NULL,
            -- The string the UI shows. "You're 4/6 sessions into your Laser
            -- package; patients on this curve typically upgrade to the
            -- 12-session bundle."
            reason      TEXT          NOT NULL,
            -- Free-form context the scorer used to produce this rec.
            -- Useful for debugging "why is this rec showing up?".
            factors_jsonb JSONB       NOT NULL DEFAULT '{}'::jsonb,

            -- Lifecycle timestamps
            generated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            shown_at     TIMESTAMPTZ NULL,
            snoozed_until TIMESTAMPTZ NULL,
            dismissed_at TIMESTAMPTZ NULL,
            converted_at TIMESTAMPTZ NULL,
            -- The invoice line that satisfied this rec (if any).
            converted_invoice_id      UUID NULL
                            REFERENCES invoices(id) ON DELETE SET NULL,
            converted_invoice_item_id INTEGER NULL
                            REFERENCES invoice_items(id) ON DELETE SET NULL,

            -- "Expire if not acted on by" — set on generation based on
            -- recommendation_type's TTL. Sweep marks EXPIRED past this.
            expires_at TIMESTAMPTZ NULL,

            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )

    # Idempotency on (patient, type, item). Same patient + same rec type
    # + same item is the same rec — the daily sweep updates in place.
    # ``item_id`` may be NULL (type-only recs) so we use COALESCE with a
    # sentinel UUID to keep the constraint usable.
    op.execute(
        """
        CREATE UNIQUE INDEX uq_recommendation_per_patient_type_item
            ON recommendations
                (patient_id, recommendation_type,
                 COALESCE(item_id, '00000000-0000-0000-0000-000000000000'::uuid))
        """
    )

    # "Open recs for patient X" — the Recommendations tab query.
    op.execute(
        """
        CREATE INDEX ix_recommendations_patient_open
            ON recommendations (patient_id, status, score DESC)
            WHERE status IN ('OPEN', 'SNOOZED')
        """
    )

    # Branch dashboard widget query.
    op.execute(
        """
        CREATE INDEX ix_recommendations_branch_recent
            ON recommendations (branch_id, generated_at DESC)
            WHERE status = 'OPEN'
        """
    )

    # Reports / conversion analysis.
    op.execute(
        """
        CREATE INDEX ix_recommendations_branch_converted
            ON recommendations (branch_id, converted_at DESC)
            WHERE status = 'CONVERTED'
        """
    )

    # Snooze resurfacing — Beat job walks rows whose snoozed_until passed.
    op.execute(
        """
        CREATE INDEX ix_recommendations_snoozed_until
            ON recommendations (snoozed_until)
            WHERE status = 'SNOOZED'
        """
    )

    # ── recommendation_interactions ──────────────────────────────────────
    # Append-only audit log. Powers "why did this rec become SHOWN/DISMISSED"
    # debugging without bloating the main table.
    op.execute(
        """
        CREATE TABLE recommendation_interactions (
            id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            recommendation_id UUID       NOT NULL
                              REFERENCES recommendations(id) ON DELETE CASCADE,
            kind            recommendation_interaction_kind NOT NULL,
            -- Who did this (NULL for system events like GENERATED, RESURFACED).
            actor_user_id   UUID NULL
                              REFERENCES users(id) ON DELETE SET NULL,
            note            TEXT NULL,
            -- Snapshot of the rec's state at this interaction — useful when
            -- replaying history without joining recommendations.
            detail_jsonb    JSONB NOT NULL DEFAULT '{}'::jsonb,
            occurred_at     TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )

    op.execute(
        """
        CREATE INDEX ix_rec_interactions_rec_occurred
            ON recommendation_interactions (recommendation_id, occurred_at DESC)
        """
    )

    # ── cf_item_similarities ─────────────────────────────────────────────
    # Precomputed cosine similarity over the (patient × service) co-
    # occurrence matrix. Rebuilt by a weekly Beat job; reads happen during
    # scoring (sub-ms). We store only the top-K neighbours per item to
    # keep the table small; "top K" defaults to 20 in the rebuild code.
    op.execute(
        """
        CREATE TABLE cf_item_similarities (
            id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id   UUID         NOT NULL
                          REFERENCES branches(id) ON DELETE CASCADE,
            item_a_id   UUID         NOT NULL,
            item_a_kind VARCHAR(40)  NOT NULL,        -- 'service' or 'package'
            item_b_id   UUID         NOT NULL,
            item_b_kind VARCHAR(40)  NOT NULL,
            similarity  NUMERIC(5, 4) NOT NULL,       -- 0.0 - 1.0
            rebuilt_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
        )
        """
    )

    op.execute(
        """
        CREATE UNIQUE INDEX uq_cf_pair
            ON cf_item_similarities (branch_id, item_a_id, item_b_id)
        """
    )

    op.execute(
        """
        CREATE INDEX ix_cf_item_a_similarity
            ON cf_item_similarities (branch_id, item_a_id, similarity DESC)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS cf_item_similarities")
    op.execute("DROP TABLE IF EXISTS recommendation_interactions")
    op.execute("DROP TABLE IF EXISTS recommendations")
    op.execute("ALTER TABLE branches DROP COLUMN IF EXISTS rec_require_progress_measurement")
    op.execute("ALTER TABLE branches DROP COLUMN IF EXISTS rec_min_completed_appointments")
    op.execute("DROP TYPE IF EXISTS recommendation_interaction_kind")
    op.execute("DROP TYPE IF EXISTS recommendation_source")
    op.execute("DROP TYPE IF EXISTS recommendation_confidence")
    op.execute("DROP TYPE IF EXISTS recommendation_status")
    op.execute("DROP TYPE IF EXISTS recommendation_type")
