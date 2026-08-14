"""050 — appointment_followups (P5-04)

Revision ID: 050_appointment_followups
Revises:     049_no_show_forfeitures

What this migration does
------------------------
Creates ``appointment_followups`` — a unified queue of post-completion
patient touches scheduled by the P5-04 treatment-completed handler.
One row per (appointment_id, kind). A single Celery Beat sweep
processes due rows and sends the appropriate message.

Why one table for four kinds of touch
-------------------------------------
The four post-completion actions in the Phased Plan (aftercare-now,
review-at-+48h, follow-up-at-day-7, follow-up-at-day-30) all share
the same shape: scheduled message, configurable due_at, idempotent
delivery, retry policy. Wrapping them in one table with a `kind`
ENUM means:

- Adding a fifth kind (e.g. day-90 long-term follow-up) is a new ENUM
  value, not new infrastructure.
- The Beat sweep is one query (`WHERE status = 'PENDING' AND due_at
  <= now()`), not four parallel queries.
- Operational visibility is unified: "show me all pending touches for
  patient X" is one SELECT.

Why this is separate from clinical_notes.follow_up_date
-------------------------------------------------------
``clinical_notes.follow_up_date`` is a doctor-driven field — set when
a clinician decides "see this patient again in 2 weeks". P5-04's
follow-ups are platform-driven — sent automatically on every
completion regardless of clinical judgement. Conflating the two
would make it impossible to count "doctor-requested follow-ups" vs
"automatic touchpoints" in reporting.

Idempotency
-----------
UNIQUE(appointment_id, kind) means re-delivery of the
``appointment.completed`` event cannot create duplicate rows. The
handler uses ON CONFLICT DO NOTHING semantics; a second event is a
silent no-op.

What this does NOT do
---------------------
- Does NOT introduce service-level "treatment kit" / consumables.
  That's still missing from the data model — see P5-04's PR note.
- Does NOT extend ``clinical_notes`` schema. Doctor-driven follow-ups
  continue to live there with no behaviour change.
- Does NOT install a trigger. Pipeline state legitimately mutates
  (PENDING → SENT / FAILED); audit_log triggers from P1-06 cover
  UPDATE.
"""
from __future__ import annotations

from alembic import op


revision      = "050_appointment_followups"
down_revision = "049_no_show_forfeitures"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # ── Touch kinds ────────────────────────────────────────────────────────
    # AFTERCARE_NOW       — sent on completion (~30s after handler fires)
    # REVIEW_PROMPT       — sent +48h after completion
    # FOLLOWUP_DAY_7      — sent at completion_date + 7 days, 09:00 IST
    # FOLLOWUP_DAY_30     — sent at completion_date + 30 days, 09:00 IST
    op.execute(
        """
        CREATE TYPE appointment_followup_kind AS ENUM (
            'AFTERCARE_NOW',
            'REVIEW_PROMPT',
            'FOLLOWUP_DAY_7',
            'FOLLOWUP_DAY_30'
        )
        """
    )

    # ── Pipeline state ─────────────────────────────────────────────────────
    op.execute(
        """
        CREATE TYPE appointment_followup_status AS ENUM (
            'PENDING', 'SENT', 'FAILED', 'CANCELLED'
        )
        """
    )

    op.execute(
        """
        CREATE TABLE appointment_followups (
            id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),

            appointment_id  UUID         NOT NULL
                              REFERENCES appointments(id) ON DELETE CASCADE,
            patient_id      UUID         NOT NULL
                              REFERENCES patients(id)     ON DELETE RESTRICT,
            branch_id       UUID         NOT NULL
                              REFERENCES branches(id)     ON DELETE CASCADE,

            kind            appointment_followup_kind   NOT NULL,
            due_at          TIMESTAMPTZ                  NOT NULL,
            status          appointment_followup_status NOT NULL DEFAULT 'PENDING',

            -- Sweep bookkeeping
            sent_at         TIMESTAMPTZ  NULL,
            delivery_channel VARCHAR(20) NULL,    -- 'whatsapp' | 'sms' | 'email'
            delivery_error  TEXT         NULL,
            retry_count     INTEGER      NOT NULL DEFAULT 0,

            created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
            updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
        )
        """
    )

    # Idempotency on event re-delivery — one row per (appointment, kind).
    op.execute(
        "CREATE UNIQUE INDEX uq_appt_followups_appt_kind "
        "ON appointment_followups (appointment_id, kind)"
    )

    # Sweep hot path. Partial index because PENDING rows are the
    # vast minority once the platform has been live for a few days.
    op.execute(
        "CREATE INDEX ix_appt_followups_due_pending "
        "ON appointment_followups (due_at) "
        "WHERE status = 'PENDING'"
    )

    # Branch-scoped reporting: "how many touches did we send last week".
    op.execute(
        "CREATE INDEX ix_appt_followups_branch_status "
        "ON appointment_followups (branch_id, status, due_at)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_appt_followups_branch_status")
    op.execute("DROP INDEX IF EXISTS ix_appt_followups_due_pending")
    op.execute("DROP INDEX IF EXISTS uq_appt_followups_appt_kind")
    op.execute("DROP TABLE IF EXISTS appointment_followups")
    op.execute("DROP TYPE  IF EXISTS appointment_followup_status")
    op.execute("DROP TYPE  IF EXISTS appointment_followup_kind")
