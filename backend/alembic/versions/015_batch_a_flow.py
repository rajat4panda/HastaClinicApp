"""015 batch a flow

Revision ID: 015_batch_a_flow
Revises: 014_align_patient_name_schema
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "015_batch_a_flow"
down_revision = "014_align_patient_name_schema"
branch_labels = None
depends_on = None


def _column_exists(bind, table_name: str, column_name: str) -> bool:
    return bind.execute(sa.text("""
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = :table_name
              AND column_name = :column_name
        )
    """), {"table_name": table_name, "column_name": column_name}).scalar()


def upgrade() -> None:
    bind = op.get_bind()
    additions = [
        ("checked_in_at", sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=True)),
        ("checked_in_by", sa.Column("checked_in_by", sa.UUID(), nullable=True)),
        ("consultation_started_at", sa.Column("consultation_started_at", sa.DateTime(timezone=True), nullable=True)),
        ("consultation_started_by", sa.Column("consultation_started_by", sa.UUID(), nullable=True)),
        ("arrival_notes", sa.Column("arrival_notes", sa.Text(), nullable=True)),
    ]
    for name, column in additions:
        if not _column_exists(bind, "appointments", name):
            op.add_column("appointments", column)
    try:
        op.create_foreign_key("fk_appointments_checked_in_by_users", "appointments", "users", ["checked_in_by"], ["id"], ondelete="SET NULL")
    except Exception:
        pass
    try:
        op.create_foreign_key("fk_appointments_consultation_started_by_users", "appointments", "users", ["consultation_started_by"], ["id"], ondelete="SET NULL")
    except Exception:
        pass


def downgrade() -> None:
    bind = op.get_bind()
    for fk in ["fk_appointments_checked_in_by_users", "fk_appointments_consultation_started_by_users"]:
        try:
            op.drop_constraint(fk, "appointments", type_="foreignkey")
        except Exception:
            pass
    for name in ["arrival_notes", "consultation_started_by", "consultation_started_at", "checked_in_by", "checked_in_at"]:
        if _column_exists(bind, "appointments", name):
            op.drop_column("appointments", name)
