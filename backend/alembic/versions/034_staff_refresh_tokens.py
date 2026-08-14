"""034 staff refresh token rotation (P1-08 / G-M2)

Revision ID: 034_staff_refresh_tokens
Revises: 033_customer_patient_links
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID


revision = "034_staff_refresh_tokens"
down_revision = "033_customer_patient_links"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "staff_refresh_tokens",
        sa.Column("id",          UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id",     UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash",  sa.String(64),  nullable=False),
        sa.Column("device_info", sa.String(200), nullable=True),
        sa.Column("expires_at",  sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_revoked",  sa.Boolean, nullable=False, server_default="false"),
        sa.Column("created_at",  sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_srt_user_id",    "staff_refresh_tokens", ["user_id"])
    op.create_index("ix_srt_token_hash", "staff_refresh_tokens", ["token_hash"])


def downgrade() -> None:
    op.drop_index("ix_srt_token_hash", table_name="staff_refresh_tokens")
    op.drop_index("ix_srt_user_id",    table_name="staff_refresh_tokens")
    op.drop_table("staff_refresh_tokens")
