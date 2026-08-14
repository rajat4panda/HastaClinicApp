"""006 create packages

Revision ID: 006_create_packages
Revises: 005_create_clinical
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.dialects.postgresql import ENUM as PgEnum

revision = "006_create_packages"
down_revision = "005_create_clinical"
branch_labels = None
depends_on = None

pkg_cat    = PgEnum("SKIN","HAIR","DENTAL","AESTHETIC","WELLNESS", name="package_category_enum", create_type=False)
pkg_status = PgEnum("ACTIVE","EXPIRED","EXHAUSTED","CANCELLED",   name="package_status_enum",   create_type=False)


def upgrade() -> None:
    op.execute("""DO $$ BEGIN CREATE TYPE package_category_enum AS ENUM
        ('SKIN','HAIR','DENTAL','AESTHETIC','WELLNESS');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;""")
    op.execute("""DO $$ BEGIN CREATE TYPE package_status_enum AS ENUM
        ('ACTIVE','EXPIRED','EXHAUSTED','CANCELLED');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;""")

    op.create_table("packages",
        sa.Column("id",             UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id",      UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name",           sa.String(300), nullable=False),
        sa.Column("description",    sa.Text),
        sa.Column("category",       pkg_cat, nullable=False),
        sa.Column("total_sessions", sa.Integer,      nullable=False, server_default="1"),
        sa.Column("validity_days",  sa.Integer,      nullable=False, server_default="365"),
        sa.Column("price",          sa.Numeric(12,2), nullable=False),
        sa.Column("gst_rate",       sa.Numeric(5,2),  server_default="18.00"),
        sa.Column("is_active",      sa.Boolean,      nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_packages_branch_id", "packages", ["branch_id"])
    op.create_index("ix_packages_is_active", "packages", ["is_active"])
    op.create_index("ix_packages_category",  "packages", ["category"])

    op.create_table("patient_packages",
        sa.Column("id",                 UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("patient_id",         UUID(as_uuid=True), sa.ForeignKey("patients.id",  ondelete="CASCADE"),  nullable=False),
        sa.Column("package_id",         UUID(as_uuid=True), sa.ForeignKey("packages.id",  ondelete="RESTRICT"), nullable=False),
        sa.Column("branch_id",          UUID(as_uuid=True), sa.ForeignKey("branches.id",  ondelete="RESTRICT"), nullable=False),
        sa.Column("invoice_id",         UUID(as_uuid=True), nullable=True),
        sa.Column("purchase_date",      sa.Date, nullable=False),
        sa.Column("expiry_date",        sa.Date, nullable=False),
        sa.Column("sessions_total",     sa.Integer, nullable=False),
        sa.Column("sessions_used",      sa.Integer, nullable=False, server_default="0"),
        sa.Column("sessions_remaining", sa.Integer, nullable=False),
        sa.Column("status",             pkg_status, nullable=False, server_default="ACTIVE"),
        sa.Column("notes",              sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_patient_packages_patient_id", "patient_packages", ["patient_id"])
    op.create_index("ix_patient_packages_package_id", "patient_packages", ["package_id"])
    op.create_index("ix_patient_packages_status",     "patient_packages", ["status"])


def downgrade() -> None:
    op.drop_table("patient_packages")
    op.drop_table("packages")
    op.execute("DROP TYPE IF EXISTS package_status_enum")
    op.execute("DROP TYPE IF EXISTS package_category_enum")
