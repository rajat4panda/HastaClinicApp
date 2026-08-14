"""041 — appointment prep_instructions (P2-12)

Copies the service's preparation_notes onto the appointment row at booking
time so the customer always sees the instructions that were relevant when
they booked, even if the service content changes later.
"""
from __future__ import annotations

from alembic import op

revision      = '041_appointment_prep_instructions'
down_revision = '040_appointment_reminder_flags'
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # alembic_version.version_num is VARCHAR(32) by default.
    # Our revision IDs use descriptive names that exceed 32 chars.
    # Widen the column first so Alembic can record this revision after
    # the DDL runs — and so all future long revision IDs work too.
    op.execute("""
        ALTER TABLE alembic_version
            ALTER COLUMN version_num TYPE VARCHAR(128)
    """)

    op.execute("""
        ALTER TABLE appointments
            ADD COLUMN IF NOT EXISTS prep_instructions TEXT
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE appointments
            DROP COLUMN IF EXISTS prep_instructions
    """)
