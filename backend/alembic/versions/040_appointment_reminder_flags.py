"""040 — appointment reminder flags (P2-10)

Adds reminder_24h_sent and reminder_2h_sent boolean columns to appointments.
Used as the primary idempotency guard so reminders are never sent twice,
even across Redis restarts or redeployments.
"""
from __future__ import annotations

from alembic import op

revision      = '040_appointment_reminder_flags'
down_revision = '039_callback_requests'
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE appointments
            ADD COLUMN IF NOT EXISTS reminder_24h_sent BOOLEAN NOT NULL DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS reminder_2h_sent  BOOLEAN NOT NULL DEFAULT FALSE
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_appointments_reminder_pending
            ON appointments (appointment_date, status)
            WHERE reminder_24h_sent = FALSE OR reminder_2h_sent = FALSE
    """)


def downgrade() -> None:
    op.execute("""
        DROP INDEX IF EXISTS ix_appointments_reminder_pending
    """)
    op.execute("""
        ALTER TABLE appointments
            DROP COLUMN IF EXISTS reminder_24h_sent,
            DROP COLUMN IF EXISTS reminder_2h_sent
    """)
