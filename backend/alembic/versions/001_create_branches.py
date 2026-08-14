"""001 create branches

Revision ID: 001_create_branches
Revises:
Create Date: 2024-01-01 00:00:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "001_create_branches"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')

    op.create_table(
        "branches",
        sa.Column("id",         UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name",       sa.String(200),  nullable=False),
        sa.Column("code",       sa.String(20),   nullable=False),
        sa.Column("address",    sa.Text),
        sa.Column("city",       sa.String(100)),
        sa.Column("state",      sa.String(100)),
        sa.Column("pincode",    sa.String(10)),
        sa.Column("phone",      sa.String(20)),
        sa.Column("email",      sa.String(200)),
        sa.Column("gstin",      sa.String(20)),
        sa.Column("is_active",  sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_unique_constraint("uq_branches_code", "branches", ["code"])
    op.create_index("ix_branches_is_active", "branches", ["is_active"])


def downgrade() -> None:
    op.drop_table("branches")
