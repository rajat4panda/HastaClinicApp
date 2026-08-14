"""019 batch d dental courses

Revision ID: 019_batch_d_dental_courses
Revises: 018_batch_c_bill
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.dialects.postgresql import ENUM as PgEnum

revision = "019_batch_d_dental_courses"
down_revision = "018_batch_c_bill"
branch_labels = None
depends_on = None

course_status = PgEnum("PLANNED", "ACTIVE", "COMPLETED", "ON_HOLD", "CANCELLED", name="dental_course_status_enum", create_type=False)
milestone_status = PgEnum("PENDING", "IN_PROGRESS", "COMPLETED", "SKIPPED", name="dental_milestone_status_enum", create_type=False)


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE dental_course_status_enum AS ENUM ('PLANNED', 'ACTIVE', 'COMPLETED', 'ON_HOLD', 'CANCELLED');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE dental_milestone_status_enum AS ENUM ('PENDING', 'IN_PROGRESS', 'COMPLETED', 'SKIPPED');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)

    op.create_table(
        "dental_courses",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id", UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("patient_id", UUID(as_uuid=True), sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("treatment_plan_id", UUID(as_uuid=True), sa.ForeignKey("treatment_plans.id", ondelete="SET NULL"), nullable=True),
        sa.Column("doctor_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("course_name", sa.String(300), nullable=False),
        sa.Column("protocol_name", sa.String(200), nullable=True),
        sa.Column("status", course_status, nullable=False, server_default="PLANNED"),
        sa.Column("total_planned_sittings", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("completed_sittings", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_phase", sa.String(120), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("target_end_date", sa.Date(), nullable=True),
        sa.Column("next_visit_date", sa.Date(), nullable=True),
        sa.Column("reminder_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("progress_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_dental_courses_branch_id", "dental_courses", ["branch_id"])
    op.create_index("ix_dental_courses_patient_id", "dental_courses", ["patient_id"])

    op.create_table(
        "dental_course_milestones",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("course_id", UUID(as_uuid=True), sa.ForeignKey("dental_courses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seq_no", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("sitting_number", sa.Integer(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("completed_at", sa.Date(), nullable=True),
        sa.Column("status", milestone_status, nullable=False, server_default="PENDING"),
        sa.Column("reminder_offset_hours", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
    )
    op.create_index("ix_dental_course_milestones_course_id", "dental_course_milestones", ["course_id"])


def downgrade() -> None:
    op.drop_table("dental_course_milestones")
    op.drop_table("dental_courses")
    op.execute("DROP TYPE IF EXISTS dental_milestone_status_enum")
    op.execute("DROP TYPE IF EXISTS dental_course_status_enum")
