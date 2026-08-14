"""029 — customer auth foundation

New tables:
  customers               — phone-based customer identity (separate from staff users)
  customer_refresh_tokens — JWT refresh token store with revocation support

Revision ID: 029_create_customers
Revises: 028_accounting_journals
Create Date: 2026-04-14 00:00:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "029_create_customers"
down_revision = "028_accounting_journals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id",                  UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("phone",               sa.String(15),  nullable=False),
        sa.Column("country_code",        sa.String(5),   nullable=False, server_default="+91"),
        sa.Column("full_name",           sa.String(200), nullable=True),
        sa.Column("email",               sa.String(200), nullable=True),
        sa.Column("dob",                 sa.Date,        nullable=True),
        sa.Column("gender",              sa.String(10),  nullable=True),
        sa.Column("profile_picture_url", sa.Text,        nullable=True),
        sa.Column("is_active",           sa.Boolean,     nullable=False, server_default="true"),
        sa.Column("is_verified",         sa.Boolean,     nullable=False, server_default="false"),
        sa.Column("created_at",          sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at",          sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_unique_constraint("uq_customers_phone", "customers", ["phone"])
    op.create_index("ix_customers_phone", "customers", ["phone"])
    op.create_index("ix_customers_email", "customers", ["email"])

    op.create_table(
        "customer_refresh_tokens",
        sa.Column("id",          UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("customer_id", UUID(as_uuid=True), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash",  sa.String(64),  nullable=False),
        sa.Column("device_info", sa.String(200), nullable=True),
        sa.Column("expires_at",  sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_revoked",  sa.Boolean, nullable=False, server_default="false"),
        sa.Column("created_at",  sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_crt_customer_id", "customer_refresh_tokens", ["customer_id"])
    op.create_index("ix_crt_token_hash",  "customer_refresh_tokens", ["token_hash"])


def downgrade() -> None:
    op.drop_table("customer_refresh_tokens")
    op.drop_table("customers")
