"""023 — staff resources: rooms, equipment, schedules, leaves + appointment cols

Adds:
  - rooms              (branch-scoped treatment rooms)
  - equipment          (branch-scoped equipment items)
  - staff_schedules    (weekly recurring availability template per staff)
  - staff_leaves       (specific date leave / block entries)
  - appointments.room_id        FK → rooms
  - appointments.equipment_id   FK → equipment
  - appointments.deposit_amount
  - appointments.deposit_paid
  - appointments.deposit_paid_at

Revision ID: 023_create_staff_resources
Revises:     022_batch_g_plus_finance_control
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from alembic import op

revision = "023_create_staff_resources"
down_revision = "022_batch_g_plus_finance_control"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── rooms ──────────────────────────────────────────────────────────────────
    op.create_table(
        "rooms",
        sa.Column("id",        UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name",      sa.String(200), nullable=False),
        sa.Column("code",      sa.String(20),  nullable=False),
        sa.Column("floor",     sa.String(50)),
        sa.Column("capacity",  sa.Integer, server_default="1"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("notes",     sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("branch_id", "code", name="uq_room_branch_code"),
    )
    op.create_index("ix_rooms_branch_id", "rooms", ["branch_id"])

    # ── equipment ──────────────────────────────────────────────────────────────
    op.create_table(
        "equipment",
        sa.Column("id",        UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name",      sa.String(200), nullable=False),
        sa.Column("code",      sa.String(20),  nullable=False),
        sa.Column("category",  sa.String(100)),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("notes",     sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("branch_id", "code", name="uq_equipment_branch_code"),
    )
    op.create_index("ix_equipment_branch_id", "equipment", ["branch_id"])

    # ── staff_schedules (weekly recurring template) ────────────────────────────
    op.create_table(
        "staff_schedules",
        sa.Column("id",         UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id",    UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id",  UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        # 0 = Monday … 6 = Sunday (ISO weekday - 1)
        sa.Column("day_of_week", sa.SmallInteger, nullable=False),
        sa.Column("start_time",  sa.Time, nullable=False),
        sa.Column("end_time",    sa.Time, nullable=False),
        sa.Column("is_active",   sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at",  sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at",  sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("user_id", "day_of_week", name="uq_staff_schedule_day"),
    )
    op.create_index("ix_staff_schedules_user_id",   "staff_schedules", ["user_id"])
    op.create_index("ix_staff_schedules_branch_id",  "staff_schedules", ["branch_id"])

    # ── staff_leaves (specific date blocks / leaves) ───────────────────────────
    op.create_table(
        "staff_leaves",
        sa.Column("id",           UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id",      UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id",    UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("leave_date",   sa.Date, nullable=False),
        sa.Column("from_time",    sa.Time),           # NULL = full day
        sa.Column("to_time",      sa.Time),
        sa.Column("reason",       sa.String(300)),
        sa.Column("approved",     sa.Boolean, nullable=False, server_default="false"),
        sa.Column("approved_by",  UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at",   sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at",   sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_staff_leaves_user_date",
                    "staff_leaves", ["user_id", "leave_date"])
    op.create_index("ix_staff_leaves_branch_id", "staff_leaves", ["branch_id"])

    # ── appointments — add resource + deposit columns ──────────────────────────
    op.add_column("appointments",
        sa.Column("room_id", UUID(as_uuid=True),
                  sa.ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True))
    op.add_column("appointments",
        sa.Column("equipment_id", UUID(as_uuid=True),
                  sa.ForeignKey("equipment.id", ondelete="SET NULL"), nullable=True))
    op.add_column("appointments",
        sa.Column("deposit_amount", sa.Numeric(10, 2), server_default="0", nullable=False))
    op.add_column("appointments",
        sa.Column("deposit_paid", sa.Boolean, server_default="false", nullable=False))
    op.add_column("appointments",
        sa.Column("deposit_paid_at", sa.DateTime(timezone=True), nullable=True))

    op.create_index("ix_appt_room_id",      "appointments", ["room_id"])
    op.create_index("ix_appt_equipment_id", "appointments", ["equipment_id"])


def downgrade() -> None:
    op.drop_index("ix_appt_equipment_id", table_name="appointments")
    op.drop_index("ix_appt_room_id",      table_name="appointments")
    op.drop_column("appointments", "deposit_paid_at")
    op.drop_column("appointments", "deposit_paid")
    op.drop_column("appointments", "deposit_amount")
    op.drop_column("appointments", "equipment_id")
    op.drop_column("appointments", "room_id")

    op.drop_index("ix_staff_leaves_branch_id",  table_name="staff_leaves")
    op.drop_index("ix_staff_leaves_user_date",   table_name="staff_leaves")
    op.drop_table("staff_leaves")

    op.drop_index("ix_staff_schedules_branch_id", table_name="staff_schedules")
    op.drop_index("ix_staff_schedules_user_id",   table_name="staff_schedules")
    op.drop_table("staff_schedules")

    op.drop_index("ix_equipment_branch_id", table_name="equipment")
    op.drop_table("equipment")

    op.drop_index("ix_rooms_branch_id", table_name="rooms")
    op.drop_table("rooms")
