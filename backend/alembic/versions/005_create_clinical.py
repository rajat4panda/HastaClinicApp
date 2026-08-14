"""005 create clinical

Revision ID: 005_create_clinical
Revises: 004_create_appointments
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.dialects.postgresql import ENUM as PgEnum

revision = "005_create_clinical"
down_revision = "004_create_appointments"
branch_labels = None
depends_on = None

plan_status = PgEnum("DRAFT","ACTIVE","COMPLETED","ON_HOLD","CANCELLED",
                     name="treatment_plan_status_enum", create_type=False)


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE treatment_plan_status_enum AS ENUM
            ('DRAFT','ACTIVE','COMPLETED','ON_HOLD','CANCELLED');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
    """)

    op.create_table("clinical_notes",
        sa.Column("id",             UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("appointment_id", UUID(as_uuid=True), sa.ForeignKey("appointments.id", ondelete="CASCADE"),  nullable=False),
        sa.Column("patient_id",     UUID(as_uuid=True), sa.ForeignKey("patients.id",     ondelete="CASCADE"),  nullable=False),
        sa.Column("doctor_id",      UUID(as_uuid=True), sa.ForeignKey("users.id",        ondelete="SET NULL"), nullable=True),
        sa.Column("subjective",     sa.Text),
        sa.Column("objective",      sa.Text),
        sa.Column("assessment",     sa.Text),
        sa.Column("plan",           sa.Text),
        sa.Column("before_photos",  JSONB, server_default=sa.text("'[]'::jsonb")),
        sa.Column("after_photos",   JSONB, server_default=sa.text("'[]'::jsonb")),
        sa.Column("prescription",   sa.Text),
        sa.Column("follow_up_days", sa.Integer),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_unique_constraint("uq_clinical_notes_appointment", "clinical_notes", ["appointment_id"])
    op.create_index("ix_clinical_notes_patient_id", "clinical_notes", ["patient_id"])

    op.create_table("treatment_plans",
        sa.Column("id",                 UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("patient_id",         UUID(as_uuid=True), sa.ForeignKey("patients.id",  ondelete="CASCADE"),  nullable=False),
        sa.Column("doctor_id",          UUID(as_uuid=True), sa.ForeignKey("users.id",     ondelete="SET NULL"),  nullable=True),
        sa.Column("branch_id",          UUID(as_uuid=True), sa.ForeignKey("branches.id",  ondelete="RESTRICT"), nullable=False),
        sa.Column("title",              sa.String(300), nullable=False),
        sa.Column("description",        sa.Text),
        sa.Column("department",         sa.String(100)),
        sa.Column("status",             plan_status, nullable=False, server_default="DRAFT"),
        sa.Column("total_sessions",     sa.Integer, server_default=sa.text("1")),
        sa.Column("completed_sessions", sa.Integer, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_treatment_plans_patient_id", "treatment_plans", ["patient_id"])

    op.create_table("treatment_plan_items",
        sa.Column("id",             sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("plan_id",        UUID(as_uuid=True), sa.ForeignKey("treatment_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_name",   sa.String(300), nullable=False),
        sa.Column("quantity",       sa.Integer, server_default=sa.text("1")),
        sa.Column("session_number", sa.Integer),
        sa.Column("notes",          sa.Text),
    )
    op.create_index("ix_treatment_plan_items_plan_id", "treatment_plan_items", ["plan_id"])

    op.create_table("dental_sittings",
        sa.Column("id",             UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("patient_id",     UUID(as_uuid=True), sa.ForeignKey("patients.id",     ondelete="CASCADE"),  nullable=False),
        sa.Column("appointment_id", UUID(as_uuid=True), sa.ForeignKey("appointments.id", ondelete="SET NULL"),  nullable=True),
        sa.Column("doctor_id",      UUID(as_uuid=True), sa.ForeignKey("users.id",        ondelete="SET NULL"),  nullable=True),
        sa.Column("branch_id",      UUID(as_uuid=True), sa.ForeignKey("branches.id",     ondelete="RESTRICT"), nullable=False),
        sa.Column("sitting_number", sa.Integer, nullable=False, server_default=sa.text("1")),
        sa.Column("tooth_numbers",  JSONB, server_default=sa.text("'[]'::jsonb")),
        sa.Column("procedure",      sa.String(300)),
        sa.Column("material_used",  sa.String(200)),
        sa.Column("clinical_notes", sa.Text),
        sa.Column("next_sitting_notes", sa.Text),
        sa.Column("x_ray_urls",     JSONB, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_dental_sittings_patient_id",     "dental_sittings", ["patient_id"])
    op.create_index("ix_dental_sittings_appointment_id", "dental_sittings", ["appointment_id"])


def downgrade() -> None:
    op.drop_table("dental_sittings")
    op.drop_table("treatment_plan_items")
    op.drop_table("treatment_plans")
    op.drop_table("clinical_notes")
    op.execute("DROP TYPE IF EXISTS treatment_plan_status_enum")
