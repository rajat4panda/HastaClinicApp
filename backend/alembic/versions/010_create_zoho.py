"""010 create zoho_sync_logs

Revision ID: 010_create_zoho
Revises: 009_create_inventory
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.dialects.postgresql import ENUM as PgEnum

revision = "010_create_zoho"
down_revision = "009_create_inventory"
branch_labels = None
depends_on = None

zoho_entity = PgEnum("CONTACT","INVOICE","PAYMENT","CREDIT", name="zoho_entity_type_enum", create_type=False)
zoho_status = PgEnum("PENDING","SUCCESS","FAILED","SKIPPED","RETRY", name="zoho_status_enum", create_type=False)


def upgrade() -> None:
    op.execute("""DO $$ BEGIN CREATE TYPE zoho_entity_type_enum AS ENUM
        ('CONTACT','INVOICE','PAYMENT','CREDIT');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;""")
    op.execute("""DO $$ BEGIN CREATE TYPE zoho_status_enum AS ENUM
        ('PENDING','SUCCESS','FAILED','SKIPPED','RETRY');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;""")

    op.create_table("zoho_sync_logs",
        sa.Column("id",            sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("entity_type",   zoho_entity, nullable=False),
        sa.Column("entity_id",     UUID(as_uuid=True), nullable=False),
        sa.Column("zoho_id",       sa.String(100)),
        sa.Column("zoho_url",      sa.Text),
        sa.Column("status",        zoho_status, nullable=False, server_default="PENDING"),
        sa.Column("attempt_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_error",    sa.Text),
        sa.Column("payload_hash",  sa.String(64)),
        sa.Column("synced_at",     sa.DateTime(timezone=True)),
        sa.Column("created_at",    sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at",    sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_zoho_sync_entity",  "zoho_sync_logs", ["entity_type","entity_id"])
    op.create_index("ix_zoho_sync_status",  "zoho_sync_logs", ["status"])
    op.create_index("ix_zoho_sync_zoho_id", "zoho_sync_logs", ["zoho_id"])


def downgrade() -> None:
    op.drop_table("zoho_sync_logs")
    op.execute("DROP TYPE IF EXISTS zoho_status_enum")
    op.execute("DROP TYPE IF EXISTS zoho_entity_type_enum")
