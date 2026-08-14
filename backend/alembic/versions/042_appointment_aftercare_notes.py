"""042 — appointment aftercare_notes (P2-13)

Snapshots Service.aftercare_notes onto the appointment row at booking time
so the aftercare screen always shows what was set when the patient booked.
"""
from __future__ import annotations

from alembic import op

revision      = '042_appointment_aftercare_notes'
down_revision = '041_appointment_prep_instructions'
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE appointments
            ADD COLUMN IF NOT EXISTS aftercare_notes TEXT
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE appointments
            DROP COLUMN IF EXISTS aftercare_notes
    """)
