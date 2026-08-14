"""008 create payments

Revision ID: 008_create_payments
Revises: 007_create_invoices
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.dialects.postgresql import ENUM as PgEnum

revision = "008_create_payments"
down_revision = "007_create_invoices"
branch_labels = None
depends_on = None

pay_mode   = PgEnum("CASH","CARD","UPI","BANK_TRANSFER","PACKAGE","COMPLIMENTARY",
                    name="payment_mode_enum",   create_type=False)
pay_status = PgEnum("SUCCESS","FAILED","PENDING","REFUNDED",
                    name="payment_status_enum", create_type=False)


def upgrade() -> None:
    op.execute("""DO $$ BEGIN CREATE TYPE payment_mode_enum AS ENUM
        ('CASH','CARD','UPI','BANK_TRANSFER','PACKAGE','COMPLIMENTARY');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;""")
    op.execute("""DO $$ BEGIN CREATE TYPE payment_status_enum AS ENUM
        ('SUCCESS','FAILED','PENDING','REFUNDED');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;""")

    op.create_table("payments",
        sa.Column("id",                 UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("invoice_id",         UUID(as_uuid=True), sa.ForeignKey("invoices.id",        ondelete="RESTRICT"),  nullable=False),
        sa.Column("branch_id",          UUID(as_uuid=True), sa.ForeignKey("branches.id",         ondelete="RESTRICT"),  nullable=False),
        sa.Column("patient_package_id", UUID(as_uuid=True), sa.ForeignKey("patient_packages.id", ondelete="SET NULL"),  nullable=True),
        sa.Column("payment_mode",       pay_mode,   nullable=False),
        sa.Column("status",             pay_status, nullable=False, server_default="SUCCESS"),
        sa.Column("amount",           sa.Numeric(14,2), nullable=False),
        sa.Column("payment_date",     sa.String(20),    nullable=False),
        sa.Column("reference_number", sa.String(200)),
        sa.Column("gateway_txn_id",   sa.String(200)),
        sa.Column("gateway_response", sa.Text),
        sa.Column("notes",            sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_payments_invoice_id", "payments", ["invoice_id"])
    op.create_index("ix_payments_branch_id",  "payments", ["branch_id"])
    op.create_index("ix_payments_mode",       "payments", ["payment_mode"])
    op.create_index("ix_payments_date",       "payments", ["payment_date"])

    op.create_table("day_end_reconciliations",
        sa.Column("id",                   UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id",            UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("confirmed_by_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id",    ondelete="SET NULL"),  nullable=True),
        sa.Column("reconciliation_date",  sa.Date, nullable=False),
        sa.Column("total_cash",           sa.Numeric(14,2), server_default="0"),
        sa.Column("total_card",           sa.Numeric(14,2), server_default="0"),
        sa.Column("total_upi",            sa.Numeric(14,2), server_default="0"),
        sa.Column("total_bank_transfer",  sa.Numeric(14,2), server_default="0"),
        sa.Column("total_package",        sa.Numeric(14,2), server_default="0"),
        sa.Column("total_complimentary",  sa.Numeric(14,2), server_default="0"),
        sa.Column("grand_total",          sa.Numeric(14,2), server_default="0"),
        sa.Column("invoices_count",       sa.Integer, server_default="0"),
        sa.Column("appointments_count",   sa.Integer, server_default="0"),
        sa.Column("new_patients",         sa.Integer, server_default="0"),
        sa.Column("confirmed_at",         sa.String(50)),
        sa.Column("notes",                sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_unique_constraint("uq_day_end_branch_date", "day_end_reconciliations", ["branch_id","reconciliation_date"])
    op.create_index("ix_day_end_branch_date", "day_end_reconciliations", ["branch_id","reconciliation_date"])


def downgrade() -> None:
    op.drop_table("day_end_reconciliations")
    op.drop_table("payments")
    op.execute("DROP TYPE IF EXISTS payment_status_enum")
    op.execute("DROP TYPE IF EXISTS payment_mode_enum")
