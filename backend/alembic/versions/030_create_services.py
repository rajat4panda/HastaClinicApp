"""030 — services catalog

New tables:
  service_categories  — groupings (Skin, Hair, Dental, etc.)
  services            — bookable treatments with pricing, duration, eligibility

Revision ID: 030_create_services
Revises: 029_create_customers
Create Date: 2026-04-14 00:00:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "030_create_services"
down_revision = "029_create_customers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "service_categories",
        sa.Column("id",          UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id",   UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name",        sa.String(100), nullable=False),
        sa.Column("description", sa.Text,        nullable=True),
        sa.Column("icon_url",    sa.Text,        nullable=True),
        sa.Column("sort_order",  sa.Integer,     nullable=False, server_default="0"),
        sa.Column("is_active",   sa.Boolean,     nullable=False, server_default="true"),
        sa.Column("created_at",  sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at",  sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_svc_cat_branch",  "service_categories", ["branch_id"])
    op.create_index("ix_svc_cat_active",  "service_categories", ["branch_id", "is_active"])

    op.create_table(
        "services",
        sa.Column("id",                UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id",         UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("category_id",       UUID(as_uuid=True), sa.ForeignKey("service_categories.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name",              sa.String(200), nullable=False),
        sa.Column("description",       sa.Text,        nullable=True),
        sa.Column("short_description", sa.String(300), nullable=True),
        sa.Column("price",             sa.Numeric(12, 2), nullable=False),
        sa.Column("duration_minutes",  sa.Integer,     nullable=False, server_default="60"),
        sa.Column("gst_rate",          sa.Numeric(5, 2),  nullable=False, server_default="18.00"),
        sa.Column("eligibility_notes", sa.Text,        nullable=True),
        sa.Column("contraindications", sa.Text,        nullable=True),
        sa.Column("preparation_notes", sa.Text,        nullable=True),
        sa.Column("aftercare_notes",   sa.Text,        nullable=True),
        sa.Column("image_url",         sa.Text,        nullable=True),
        sa.Column("sort_order",        sa.Integer,     nullable=False, server_default="0"),
        sa.Column("is_active",         sa.Boolean,     nullable=False, server_default="true"),
        sa.Column("is_bookable_online", sa.Boolean,    nullable=False, server_default="true"),
        sa.Column("created_at",        sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at",        sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_services_branch",   "services", ["branch_id"])
    op.create_index("ix_services_category", "services", ["category_id"])
    op.create_index("ix_services_active",   "services", ["branch_id", "is_active"])


def downgrade() -> None:
    op.drop_table("services")
    op.drop_table("service_categories")
