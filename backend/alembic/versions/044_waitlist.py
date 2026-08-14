"""044 — waitlist table (P3-07)

A waitlist entry represents a patient who wants an appointment with a
specific doctor on a specific date when no slot is currently available.
When a cancellation occurs the Celery sweep matches waiting patients and
notifies them via WhatsApp.

status lifecycle:
  WAITING → NOTIFIED → BOOKED   (happy path)
  WAITING → EXPIRED             (sweep removes stale entries after 30 days)
  WAITING → CANCELLED           (patient cancels their request)
"""
from __future__ import annotations

from alembic import op

revision      = '044_waitlist'
down_revision = '043_fefo_batch_tracking'
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE waitlist_status AS ENUM
                ('WAITING', 'NOTIFIED', 'BOOKED', 'EXPIRED', 'CANCELLED');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS waitlist_entries (
            id               UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id        UUID        NOT NULL REFERENCES branches(id)  ON DELETE RESTRICT,
            patient_id       UUID        NOT NULL REFERENCES patients(id)  ON DELETE RESTRICT,
            doctor_id        UUID                 REFERENCES users(id)     ON DELETE SET NULL,
            preferred_date   DATE        NOT NULL,
            preferred_time   TIME,
            treatment_type   VARCHAR(200),
            notes            TEXT,
            status           waitlist_status NOT NULL DEFAULT 'WAITING',
            notified_at      TIMESTAMPTZ,
            booked_appt_id   UUID                 REFERENCES appointments(id) ON DELETE SET NULL,
            expires_at       TIMESTAMPTZ NOT NULL DEFAULT (NOW() + INTERVAL '30 days'),
            created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)

    op.execute("CREATE INDEX IF NOT EXISTS ix_waitlist_branch_date ON waitlist_entries(branch_id, preferred_date)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_waitlist_patient      ON waitlist_entries(patient_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_waitlist_status       ON waitlist_entries(status)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_waitlist_doctor       ON waitlist_entries(doctor_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS waitlist_entries")
    op.execute("DROP TYPE  IF EXISTS waitlist_status")
