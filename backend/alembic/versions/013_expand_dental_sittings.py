"""013 expand dental sittings

Revision ID: 013_expand_dental_sittings
Revises: 012_seed_defaults
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "013_expand_dental_sittings"
down_revision = "012_seed_defaults"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("dental_sittings", sa.Column("treatment_plan_id", UUID(as_uuid=True), sa.ForeignKey("treatment_plans.id", ondelete="SET NULL"), nullable=True))
    op.add_column("dental_sittings", sa.Column("sitting_date", sa.Date(), nullable=True))
    op.add_column("dental_sittings", sa.Column("duration_mins", sa.Integer(), nullable=False, server_default="30"))
    op.add_column("dental_sittings", sa.Column("status", sa.String(length=30), nullable=False, server_default="SCHEDULED"))
    op.add_column("dental_sittings", sa.Column("chief_complaint", sa.Text(), nullable=True))
    op.create_index("ix_dental_sittings_treatment_plan_id", "dental_sittings", ["treatment_plan_id"])

    op.execute("""
        UPDATE dental_sittings ds
        SET sitting_date = COALESCE(ds.sitting_date, ds.created_at::date),
            chief_complaint = COALESCE(ds.chief_complaint, ''),
            status = COALESCE(NULLIF(ds.status, ''), 'SCHEDULED')
    """)

    op.create_table(
        "dental_sitting_items",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("sitting_id", UUID(as_uuid=True), sa.ForeignKey("dental_sittings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tooth_number", sa.String(length=20), nullable=True),
        sa.Column("quadrant", sa.String(length=20), nullable=True),
        sa.Column("surface", sa.String(length=20), nullable=True),
        sa.Column("procedure_name", sa.String(length=300), nullable=False),
        sa.Column("procedure_code", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="PENDING"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
    )
    op.create_index("ix_dental_sitting_items_sitting_id", "dental_sitting_items", ["sitting_id"])

    op.execute("""
        INSERT INTO dental_sitting_items (
            sitting_id, tooth_number, quadrant, surface, procedure_name, procedure_code, status, notes, amount
        )
        SELECT ds.id,
               NULL,
               NULL,
               NULL,
               COALESCE(NULLIF(ds.procedure, ''), 'Dental Procedure'),
               NULL,
               'PENDING',
               ds.clinical_notes,
               0
        FROM dental_sittings ds
        WHERE NOT EXISTS (
            SELECT 1 FROM dental_sitting_items dsi WHERE dsi.sitting_id = ds.id
        )
    """)


def downgrade() -> None:
    op.drop_index("ix_dental_sitting_items_sitting_id", table_name="dental_sitting_items")
    op.drop_table("dental_sitting_items")
    op.drop_index("ix_dental_sittings_treatment_plan_id", table_name="dental_sittings")
    op.drop_column("dental_sittings", "chief_complaint")
    op.drop_column("dental_sittings", "status")
    op.drop_column("dental_sittings", "duration_mins")
    op.drop_column("dental_sittings", "sitting_date")
    op.drop_column("dental_sittings", "treatment_plan_id")
