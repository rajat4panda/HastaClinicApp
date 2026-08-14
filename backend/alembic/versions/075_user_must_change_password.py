"""
S23 — users.must_change_password

Adds a forced-password-change flag, set TRUE for admin-created staff and admin
password resets, cleared by the change-password endpoint. Additive, idempotent,
backward-compatible (NOT NULL with a server default).

Revision: 075_user_must_change_password
Revises:  074_service_id_and_consumables
"""
from alembic import op

revision      = "075_user_must_change_password"
down_revision = "074_service_id_and_consumables"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE users
            ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT FALSE;
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS must_change_password;")
