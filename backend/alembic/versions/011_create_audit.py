"""011 create audit_logs

Revision ID: 011_create_audit
Revises: 010_create_zoho
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

revision = "011_create_audit"
down_revision = "010_create_zoho"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # No enum types in this migration
    op.create_table("audit_logs",
        sa.Column("id",          sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id",     UUID(as_uuid=True), nullable=True),
        sa.Column("user_email",  sa.String(200)),
        sa.Column("user_role",   sa.String(50)),
        sa.Column("branch_id",   UUID(as_uuid=True), nullable=True),
        sa.Column("ip_address",  sa.String(50)),
        sa.Column("user_agent",  sa.String(500)),
        sa.Column("action",      sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(100), nullable=False),
        sa.Column("entity_id",   sa.String(100)),
        sa.Column("old_values",  JSONB),
        sa.Column("new_values",  JSONB),
        sa.Column("http_method", sa.String(10)),
        sa.Column("http_path",   sa.String(500)),
        sa.Column("status_code", sa.Integer),
        sa.Column("notes",       sa.Text),
        sa.Column("created_at",  sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])
    op.create_index("ix_audit_logs_user_id",    "audit_logs", ["user_id"])
    op.create_index("ix_audit_logs_branch_id",  "audit_logs", ["branch_id"])
    op.create_index("ix_audit_logs_entity",     "audit_logs", ["entity_type","entity_id"])
    op.create_index("ix_audit_logs_action",     "audit_logs", ["action"])


def downgrade() -> None:
    op.drop_table("audit_logs")
