"""Batch B clinical workspace data alignment"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "017_batch_b_clinical"
down_revision = "016_seed_demo_staff"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("treatment_plans", sa.Column("encounter_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_treatment_plans_encounter", "treatment_plans", "appointments", ["encounter_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_treatment_plans_encounter_id", "treatment_plans", ["encounter_id"], unique=False)

    op.add_column("treatment_plan_items", sa.Column("service_code", sa.String(length=100), nullable=True))
    op.add_column("treatment_plan_items", sa.Column("unit_price", sa.Numeric(12, 2), nullable=False, server_default="0"))
    op.add_column("treatment_plan_items", sa.Column("discount_pct", sa.Numeric(5, 2), nullable=False, server_default="0"))
    op.add_column("treatment_plan_items", sa.Column("status", sa.String(length=30), nullable=False, server_default="PENDING"))


def downgrade():
    op.drop_column("treatment_plan_items", "status")
    op.drop_column("treatment_plan_items", "discount_pct")
    op.drop_column("treatment_plan_items", "unit_price")
    op.drop_column("treatment_plan_items", "service_code")

    op.drop_index("ix_treatment_plans_encounter_id", table_name="treatment_plans")
    op.drop_constraint("fk_treatment_plans_encounter", "treatment_plans", type_="foreignkey")
    op.drop_column("treatment_plans", "encounter_id")
