"""065 — Clinical progress tracking foundation (S11-01)

Revision ID: 065_clinical_progress_tracking
Revises:     064_emi_repayments

What this migration ships
-------------------------
Three tables that together solve HCOS §10 ("Clinical Progress Workflow") —
the largest gap identified in the May-2026 HASTA-vs-HCOS audit:

  progress_measurements   one row per measurement event (per patient, per day)
  measurement_goals       one open goal per patient at a time
  progress_alerts         deduplicated alert outbox for plateau / no-change / etc.

What this migration deliberately does NOT do
--------------------------------------------
* **Does not modify ``clinical_notes``.** SOAP notes are encounter-scoped.
  Body measurements are *longitudinal* — a patient's weight on session 3
  is independent of any single SOAP note. Coupling the two breaks
  "show me my weight over the last 6 weeks" queries.
* **Does not store BMI as a stored column.** BMI is derived from
  ``weight_kg`` and ``height_cm``. Storing it would create a denormalised
  field that lies whenever weight is updated and the BMI column is not.
  Computed in the service layer; surfaced as a generated column at the
  Pydantic schema level. (We *do* index on weight_kg for trend queries.)
* **Does not store photo URLs here.** Before/after photos already live on
  ``clinical_notes.before_photos`` / ``after_photos`` (JSONB arrays) and
  in the ``clinical_photos`` table (migration 047). The progress timeline
  reads from those existing surfaces by joining on patient_id + date.
* **Does not introduce a new domain event enum value yet.** Those are
  added in this same migration's sibling Python change (events/types.py)
  so the wire-format string lives next to the enum it belongs to. The DB
  has no awareness of event names.

Idempotency
-----------
A composite UNIQUE on ``(patient_id, measured_on, source)`` prevents
duplicate same-day captures from the same source. A staff manual entry
and a customer self-report on the same day are allowed (distinct sources)
because they capture different ground truths and the trend chart shows
them as separate series.

Indexing rationale
------------------
The two query shapes that matter:
  1. "Last N measurements for patient X" — covered by
     (patient_id, measured_on DESC).
  2. "Plateau sweep across a branch" — the nightly Celery task scans
     patients with a measurement in the last 30 days. Covered by
     (branch_id, measured_on DESC).
"""
from __future__ import annotations

from alembic import op


revision      = "065_clinical_progress_tracking"
down_revision = "064_emi_repayments"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # ── Measurement source enum ───────────────────────────────────────────
    # Lifecycle of a measurement:
    #   STAFF_ENTRY     — front-desk or doctor recorded it (most trusted)
    #   CUSTOMER_APP    — patient self-reported via the customer app
    #   DEVICE_IMPORT   — pulled from a smart scale / body composition
    #                     analyser via integration (future)
    #   BULK_IMPORT     — CSV cutover during go-live
    op.execute(
        """
        CREATE TYPE measurement_source AS ENUM (
            'STAFF_ENTRY', 'CUSTOMER_APP', 'DEVICE_IMPORT', 'BULK_IMPORT'
        )
        """
    )

    # ── Goal status enum ──────────────────────────────────────────────────
    op.execute(
        """
        CREATE TYPE measurement_goal_status AS ENUM (
            'ACTIVE', 'ACHIEVED', 'ABANDONED', 'EXPIRED'
        )
        """
    )

    # ── Progress alert types ──────────────────────────────────────────────
    # NO_CHANGE        — no measurable movement over N sessions
    # PLATEAU          — weight unchanged for ≥ 14 days
    # GOAL_ACHIEVED    — current measurement meets goal target
    # ADHERENCE_LOW    — < 60% of planned sessions attended in window
    # RAPID_LOSS       — unsafe rate of loss (e.g. >1.5 kg/week)
    op.execute(
        """
        CREATE TYPE progress_alert_type AS ENUM (
            'NO_CHANGE', 'PLATEAU', 'GOAL_ACHIEVED',
            'ADHERENCE_LOW', 'RAPID_LOSS'
        )
        """
    )

    op.execute(
        """
        CREATE TYPE progress_alert_status AS ENUM (
            'OPEN', 'ACKNOWLEDGED', 'DISMISSED', 'RESOLVED'
        )
        """
    )

    # ── Table: progress_measurements ──────────────────────────────────────
    op.execute(
        """
        CREATE TABLE progress_measurements (
            id                  UUID         PRIMARY KEY DEFAULT gen_random_uuid(),

            -- Scope
            patient_id          UUID         NOT NULL
                                  REFERENCES patients(id) ON DELETE CASCADE,
            branch_id           UUID         NOT NULL
                                  REFERENCES branches(id) ON DELETE RESTRICT,

            -- Optional link to the appointment that produced this capture.
            -- Nullable because customer-app self-reports have no appointment.
            appointment_id      UUID         NULL
                                  REFERENCES appointments(id) ON DELETE SET NULL,

            -- Anchoring date — the day the measurement was *taken*, not
            -- the day it was *entered*. Distinct from created_at.
            measured_on         DATE         NOT NULL,

            -- Core anthropometrics. All nullable individually — a clinic
            -- might capture only weight at one visit and only photos at
            -- the next. None of the core fields are required at the row
            -- level; the service layer enforces "at least one measurable
            -- value present" at write time.
            weight_kg           NUMERIC(5, 2) NULL,
            height_cm           NUMERIC(5, 2) NULL,
            body_fat_pct        NUMERIC(4, 2) NULL,

            -- Tape measurements in cm. JSONB so future additions (calf,
            -- forearm, etc) don't need a migration.
            -- Recommended keys: chest, waist, hip, arm_left, arm_right,
            --                   thigh_left, thigh_right, neck.
            measurements_jsonb  JSONB        NOT NULL DEFAULT '{}'::jsonb,

            -- Provenance
            source              measurement_source NOT NULL,
            recorded_by         UUID         NULL
                                  REFERENCES users(id) ON DELETE SET NULL,
            note                TEXT         NULL,

            created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
            updated_at          TIMESTAMPTZ  NOT NULL DEFAULT now()
        )
        """
    )

    # Composite unique: one row per (patient, day, source). Allows a
    # customer self-report + staff entry on the same day to coexist.
    op.execute(
        """
        CREATE UNIQUE INDEX uq_progress_measurement_patient_day_source
            ON progress_measurements (patient_id, measured_on, source)
        """
    )

    # Common query shapes
    op.execute(
        """
        CREATE INDEX ix_progress_measurements_patient_measured
            ON progress_measurements (patient_id, measured_on DESC)
        """
    )
    op.execute(
        """
        CREATE INDEX ix_progress_measurements_branch_measured
            ON progress_measurements (branch_id, measured_on DESC)
        """
    )

    # ── Table: measurement_goals ──────────────────────────────────────────
    # One open goal per patient at a time. Closing a goal (achieved /
    # abandoned / expired) is allowed; opening a second concurrent goal is
    # not (partial unique index below). Goals are typed loosely as a
    # target_jsonb so a "lose 6 kg" goal and a "waist 28 inches" goal use
    # the same row shape.
    op.execute(
        """
        CREATE TABLE measurement_goals (
            id                  UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            patient_id          UUID         NOT NULL
                                  REFERENCES patients(id) ON DELETE CASCADE,
            branch_id           UUID         NOT NULL
                                  REFERENCES branches(id) ON DELETE RESTRICT,

            -- Goal anchors
            start_date          DATE         NOT NULL,
            target_date         DATE         NOT NULL,

            -- {"weight_kg": 70.0, "waist_cm": 80.0} — only the keys the
            -- patient actually targets. The trend score reads only these
            -- keys when computing achievement.
            target_jsonb        JSONB        NOT NULL,

            -- Baseline at goal creation, so progress percent can be
            -- computed without re-querying historical rows. Same shape
            -- as ``target_jsonb``.
            baseline_jsonb      JSONB        NOT NULL DEFAULT '{}'::jsonb,

            -- Plain-text framing so the customer sees why they're
            -- pursuing this ("Bridal weight loss — wedding 12 Oct").
            description         TEXT         NULL,

            status              measurement_goal_status NOT NULL DEFAULT 'ACTIVE',
            closed_at           TIMESTAMPTZ  NULL,
            closed_reason       TEXT         NULL,

            created_by          UUID         NULL
                                  REFERENCES users(id) ON DELETE SET NULL,
            created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
            updated_at          TIMESTAMPTZ  NOT NULL DEFAULT now()
        )
        """
    )

    # Only one ACTIVE goal per patient at a time. Closed goals don't
    # block new goal creation. Postgres partial-unique-index pattern.
    op.execute(
        """
        CREATE UNIQUE INDEX uq_measurement_goal_active_per_patient
            ON measurement_goals (patient_id)
            WHERE status = 'ACTIVE'
        """
    )
    op.execute(
        """
        CREATE INDEX ix_measurement_goals_branch_status
            ON measurement_goals (branch_id, status)
        """
    )

    # ── Table: progress_alerts ────────────────────────────────────────────
    # Outbox of detected progress conditions. The detection job writes
    # OPEN rows here; the automation engine (event handler) reads OPEN
    # rows on its sweep and fires the corresponding rule. Staff can
    # acknowledge / dismiss; resolution is automatic when the underlying
    # condition no longer holds.
    op.execute(
        """
        CREATE TABLE progress_alerts (
            id                  UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            patient_id          UUID         NOT NULL
                                  REFERENCES patients(id) ON DELETE CASCADE,
            branch_id           UUID         NOT NULL
                                  REFERENCES branches(id) ON DELETE RESTRICT,
            goal_id             UUID         NULL
                                  REFERENCES measurement_goals(id) ON DELETE SET NULL,

            alert_type          progress_alert_type   NOT NULL,
            status              progress_alert_status NOT NULL DEFAULT 'OPEN',

            -- The window the detection job examined when raising this
            -- alert. Lets a UI show "no change for 3 sessions starting
            -- 12-May" without re-running the query.
            window_start_date   DATE         NOT NULL,
            window_end_date     DATE         NOT NULL,

            -- Detection payload — varies by alert_type. For PLATEAU:
            -- {"weight_delta_kg": 0.1, "days": 18}. For ADHERENCE_LOW:
            -- {"attended": 4, "scheduled": 10, "percent": 40}.
            detail_jsonb        JSONB        NOT NULL DEFAULT '{}'::jsonb,

            -- Who handled it
            acknowledged_by     UUID         NULL
                                  REFERENCES users(id) ON DELETE SET NULL,
            acknowledged_at     TIMESTAMPTZ  NULL,
            dismissed_reason    TEXT         NULL,

            created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
            updated_at          TIMESTAMPTZ  NOT NULL DEFAULT now()
        )
        """
    )

    # Idempotency: don't raise a duplicate alert of the same type for
    # the same window. The detection sweep runs nightly; this prevents
    # noise if it runs twice (Beat lag, manual rerun).
    op.execute(
        """
        CREATE UNIQUE INDEX uq_progress_alert_dedup
            ON progress_alerts (patient_id, alert_type, window_start_date, window_end_date)
        """
    )
    # Staff dashboard query: open alerts per branch, newest first.
    op.execute(
        """
        CREATE INDEX ix_progress_alerts_branch_status_created
            ON progress_alerts (branch_id, status, created_at DESC)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS progress_alerts")
    op.execute("DROP TABLE IF EXISTS measurement_goals")
    op.execute("DROP TABLE IF EXISTS progress_measurements")
    op.execute("DROP TYPE IF EXISTS progress_alert_status")
    op.execute("DROP TYPE IF EXISTS progress_alert_type")
    op.execute("DROP TYPE IF EXISTS measurement_goal_status")
    op.execute("DROP TYPE IF EXISTS measurement_source")
