"""007 create invoices

Revision ID: 007_create_invoices
Revises: 006_create_packages
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.dialects.postgresql import ENUM as PgEnum

revision = "007_create_invoices"
down_revision = "006_create_packages"
branch_labels = None
depends_on = None

inv_status   = PgEnum("DRAFT","CONFIRMED","PAID","PARTIALLY_PAID","CANCELLED","REFUNDED","WRITTEN_OFF",
                       name="invoice_status_enum",    create_type=False)
zoho_sync    = PgEnum("PENDING","SYNCED","FAILED","SKIPPED",
                       name="zoho_sync_status_enum",  create_type=False)
item_type    = PgEnum("SERVICE","PRODUCT","PACKAGE_PURCHASE","PACKAGE_REDEMPTION","DISCOUNT",
                       name="invoice_item_type_enum", create_type=False)


def upgrade() -> None:
    op.execute("""DO $$ BEGIN CREATE TYPE invoice_status_enum AS ENUM
        ('DRAFT','CONFIRMED','PAID','PARTIALLY_PAID','CANCELLED','REFUNDED','WRITTEN_OFF');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;""")
    op.execute("""DO $$ BEGIN CREATE TYPE zoho_sync_status_enum AS ENUM
        ('PENDING','SYNCED','FAILED','SKIPPED');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;""")
    op.execute("""DO $$ BEGIN CREATE TYPE invoice_item_type_enum AS ENUM
        ('SERVICE','PRODUCT','PACKAGE_PURCHASE','PACKAGE_REDEMPTION','DISCOUNT');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;""")

    op.create_table("invoices",
        sa.Column("id",             UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id",      UUID(as_uuid=True), sa.ForeignKey("branches.id",  ondelete="RESTRICT"), nullable=False),
        sa.Column("patient_id",     UUID(as_uuid=True), sa.ForeignKey("patients.id",  ondelete="RESTRICT"), nullable=False),
        sa.Column("invoice_number", sa.String(50), nullable=False),
        sa.Column("invoice_date",   sa.String(20), nullable=False),
        sa.Column("subtotal",       sa.Numeric(14,2), nullable=False, server_default="0"),
        sa.Column("discount_type",  sa.String(20)),
        sa.Column("discount_value", sa.Numeric(12,2), server_default="0"),
        sa.Column("discount_amount",sa.Numeric(12,2), server_default="0"),
        sa.Column("taxable_amount", sa.Numeric(14,2), server_default="0"),
        sa.Column("cgst_amount",    sa.Numeric(12,2), server_default="0"),
        sa.Column("sgst_amount",    sa.Numeric(12,2), server_default="0"),
        sa.Column("igst_amount",    sa.Numeric(12,2), server_default="0"),
        sa.Column("total_tax",      sa.Numeric(12,2), server_default="0"),
        sa.Column("total_amount",   sa.Numeric(14,2), nullable=False, server_default="0"),
        sa.Column("amount_paid",    sa.Numeric(14,2), server_default="0"),
        sa.Column("balance_due",    sa.Numeric(14,2), server_default="0"),
        sa.Column("status",         inv_status, nullable=False, server_default="DRAFT"),
        sa.Column("notes",          sa.Text),
        sa.Column("payment_terms",  sa.String(100)),
        sa.Column("zoho_invoice_id",  sa.String(100)),
        sa.Column("zoho_invoice_url", sa.Text),
        sa.Column("zoho_sync_status", zoho_sync, nullable=False, server_default="PENDING"),
        sa.Column("zoho_synced_at",   sa.String(50)),
        sa.Column("zoho_error",       sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_unique_constraint("uq_invoices_number", "invoices", ["invoice_number"])
    op.create_index("ix_invoices_number",     "invoices", ["invoice_number"])
    op.create_index("ix_invoices_branch_id",  "invoices", ["branch_id"])
    op.create_index("ix_invoices_patient_id", "invoices", ["patient_id"])
    op.create_index("ix_invoices_status",     "invoices", ["status"])
    op.create_index("ix_invoices_zoho_id",    "invoices", ["zoho_invoice_id"])

    op.create_table("invoice_items",
        sa.Column("id",             sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("invoice_id",     UUID(as_uuid=True), sa.ForeignKey("invoices.id",     ondelete="CASCADE"),  nullable=False),
        sa.Column("appointment_id", UUID(as_uuid=True), sa.ForeignKey("appointments.id", ondelete="SET NULL"),  nullable=True),
        sa.Column("package_id",     UUID(as_uuid=True), sa.ForeignKey("packages.id",     ondelete="SET NULL"),  nullable=True),
        sa.Column("item_type",      item_type, nullable=False, server_default="SERVICE"),
        sa.Column("description",    sa.String(500), nullable=False),
        sa.Column("hsn_sac",        sa.String(20)),
        sa.Column("quantity",       sa.Numeric(10,2), nullable=False, server_default="1"),
        sa.Column("unit_price",     sa.Numeric(12,2), nullable=False, server_default="0"),
        sa.Column("discount_pct",   sa.Numeric(5,2),  server_default="0"),
        sa.Column("taxable_amt",    sa.Numeric(12,2),  server_default="0"),
        sa.Column("gst_rate",       sa.Numeric(5,2),  server_default="18"),
        sa.Column("cgst_rate",      sa.Numeric(5,2),  server_default="9"),
        sa.Column("sgst_rate",      sa.Numeric(5,2),  server_default="9"),
        sa.Column("cgst_amount",    sa.Numeric(10,2),  server_default="0"),
        sa.Column("sgst_amount",    sa.Numeric(10,2),  server_default="0"),
        sa.Column("igst_amount",    sa.Numeric(10,2),  server_default="0"),
        sa.Column("total_amount",   sa.Numeric(12,2), nullable=False, server_default="0"),
    )
    op.create_index("ix_invoice_items_invoice_id", "invoice_items", ["invoice_id"])

    op.create_foreign_key(
        "fk_patient_packages_invoice_id",
        "patient_packages", "invoices",
        ["invoice_id"], ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_patient_packages_invoice_id", "patient_packages", type_="foreignkey")
    op.drop_table("invoice_items")
    op.drop_table("invoices")
    op.execute("DROP TYPE IF EXISTS invoice_item_type_enum")
    op.execute("DROP TYPE IF EXISTS zoho_sync_status_enum")
    op.execute("DROP TYPE IF EXISTS invoice_status_enum")
