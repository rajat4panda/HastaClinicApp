"""004 create appointments

Revision ID: 004_create_appointments
Revises: 003_create_patients
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.dialects.postgresql import ENUM as PgEnum

revision = "004_create_appointments"
down_revision = "003_create_patients"
branch_labels = None
depends_on = None

appt_status  = PgEnum("BOOKED","CONFIRMED","CHECKED_IN","IN_PROGRESS","COMPLETED","CANCELLED","NO_SHOW",
                       name="appointment_status_enum", create_type=False)
booking_chan  = PgEnum("WALK_IN","WHATSAPP","WEB","PHONE",
                       name="booking_channel_enum", create_type=False)


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE appointment_status_enum AS ENUM
            ('BOOKED','CONFIRMED','CHECKED_IN','IN_PROGRESS','COMPLETED','CANCELLED','NO_SHOW');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
    """)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE booking_channel_enum AS ENUM ('WALK_IN','WHATSAPP','WEB','PHONE');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
    """)
    op.create_table(
        "appointments",
        sa.Column("id",               UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id",        UUID(as_uuid=True), sa.ForeignKey("branches.id",  ondelete="RESTRICT"), nullable=False),
        sa.Column("patient_id",       UUID(as_uuid=True), sa.ForeignKey("patients.id",  ondelete="RESTRICT"), nullable=False),
        sa.Column("doctor_id",        UUID(as_uuid=True), sa.ForeignKey("users.id",     ondelete="SET NULL"),  nullable=True),
        sa.Column("rescheduled_from", UUID(as_uuid=True), sa.ForeignKey("appointments.id"), nullable=True),
        sa.Column("appointment_date", sa.Date,    nullable=False),
        sa.Column("start_time",       sa.Time,    nullable=False),
        sa.Column("end_time",         sa.Time),
        sa.Column("duration_minutes", sa.Integer, server_default="30"),
        sa.Column("queue_token",      sa.Integer),
        sa.Column("queue_date",       sa.Date),
        sa.Column("treatment_type",   sa.String(200)),
        sa.Column("department",       sa.String(100)),
        sa.Column("channel",          booking_chan,  nullable=False, server_default="WALK_IN"),
        sa.Column("status",           appt_status,  nullable=False, server_default="BOOKED"),
        sa.Column("notes",               sa.Text),
        sa.Column("cancellation_reason", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_appt_branch_date", "appointments", ["branch_id", "appointment_date"])
    op.create_index("ix_appt_patient_id",  "appointments", ["patient_id"])
    op.create_index("ix_appt_doctor_id",   "appointments", ["doctor_id"])
    op.create_index("ix_appt_status",      "appointments", ["status"])
    op.create_index("ix_appt_queue",       "appointments", ["branch_id", "queue_date", "queue_token"])


def downgrade() -> None:
    op.drop_table("appointments")
    op.execute("DROP TYPE IF EXISTS appointment_status_enum")
    op.execute("DROP TYPE IF EXISTS booking_channel_enum")
