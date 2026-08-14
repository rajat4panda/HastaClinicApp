"""Batch C billing bridge"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "018_batch_c_bill"
down_revision = "017_batch_b_clinical"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("invoices", sa.Column("appointment_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("invoices", sa.Column("encounter_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("invoices", sa.Column("treatment_plan_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("invoices", sa.Column("doctor_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("invoices", sa.Column("due_date", sa.String(length=20), nullable=True))
    op.add_column("invoices", sa.Column("terms_conditions", sa.Text(), nullable=True))
    op.add_column("invoices", sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_invoices_encounter_id", "invoices", ["encounter_id"], unique=False)
    op.create_index("ix_invoices_treatment_plan_id", "invoices", ["treatment_plan_id"], unique=False)
    op.create_index("ix_invoices_doctor_id", "invoices", ["doctor_id"], unique=False)
    op.create_foreign_key("fk_invoices_appointment_id", "invoices", "appointments", ["appointment_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_invoices_encounter_id", "invoices", "appointments", ["encounter_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_invoices_treatment_plan_id", "invoices", "treatment_plans", ["treatment_plan_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_invoices_doctor_id", "invoices", "users", ["doctor_id"], ["id"], ondelete="SET NULL")
    op.add_column("invoice_items", sa.Column("service_code", sa.String(length=100), nullable=True))
    op.add_column("invoice_items", sa.Column("treatment_plan_item_id", sa.Integer(), nullable=True))
    op.alter_column("invoice_items", "gst_rate", server_default="0")
    op.alter_column("invoice_items", "cgst_rate", server_default="0")
    op.alter_column("invoice_items", "sgst_rate", server_default="0")


def downgrade():
    op.alter_column("invoice_items", "sgst_rate", server_default="9")
    op.alter_column("invoice_items", "cgst_rate", server_default="9")
    op.alter_column("invoice_items", "gst_rate", server_default="18")
    op.drop_column("invoice_items", "treatment_plan_item_id")
    op.drop_column("invoice_items", "service_code")
    op.drop_constraint("fk_invoices_doctor_id", "invoices", type_="foreignkey")
    op.drop_constraint("fk_invoices_treatment_plan_id", "invoices", type_="foreignkey")
    op.drop_constraint("fk_invoices_encounter_id", "invoices", type_="foreignkey")
    op.drop_constraint("fk_invoices_appointment_id", "invoices", type_="foreignkey")
    op.drop_index("ix_invoices_doctor_id", table_name="invoices")
    op.drop_index("ix_invoices_treatment_plan_id", table_name="invoices")
    op.drop_index("ix_invoices_encounter_id", table_name="invoices")
    op.drop_column("invoices", "finalized_at")
    op.drop_column("invoices", "terms_conditions")
    op.drop_column("invoices", "due_date")
    op.drop_column("invoices", "doctor_id")
    op.drop_column("invoices", "treatment_plan_id")
    op.drop_column("invoices", "encounter_id")
    op.drop_column("invoices", "appointment_id")
