"""035 deposit policy fields (P2-01)

Adds the policy fields that let Services declare whether a deposit is required
and that let Branches set a no-show deposit forfeiture default.

Service.deposit_type      NONE | FIXED | PERCENT   (enum)
Service.deposit_value     numeric — interpreted per deposit_type:
                            FIXED   → rupees
                            PERCENT → 0..100 of price
                            NONE    → ignored (stored as 0)
Branch.deposit_forfeiture_pct   0..100, default 50 — the % of deposit that is
                                KEPT when a no-show occurs (remainder credits
                                back to the patient wallet). Service-level
                                override lives on Service.deposit_forfeiture_pct
                                (nullable — falls back to branch default).

Revision ID: 035_deposit_policy_fields
Revises:     034_staff_refresh_tokens
"""
from alembic import op
import sqlalchemy as sa


revision = "035_deposit_policy_fields"
down_revision = "034_staff_refresh_tokens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Enum type ─────────────────────────────────────────────────────────────
    op.execute(
        "CREATE TYPE service_deposit_type AS ENUM ('NONE', 'FIXED', 'PERCENT')"
    )

    # ── Service: deposit_type + deposit_value + optional forfeiture override ─
    op.add_column(
        "services",
        sa.Column(
            "deposit_type",
            sa.Enum("NONE", "FIXED", "PERCENT", name="service_deposit_type",
                    create_type=False),
            nullable=False,
            server_default="NONE",
        ),
    )
    op.add_column(
        "services",
        sa.Column(
            "deposit_value",
            sa.Numeric(12, 2),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "services",
        sa.Column(
            "deposit_forfeiture_pct",
            sa.Numeric(5, 2),
            nullable=True,  # nullable = fall back to branch default
        ),
    )

    # ── Branch: forfeiture default ────────────────────────────────────────────
    op.add_column(
        "branches",
        sa.Column(
            "deposit_forfeiture_pct",
            sa.Numeric(5, 2),
            nullable=False,
            server_default="50.00",
        ),
    )

    # CHECK constraints — forfeiture must be in [0, 100]
    op.create_check_constraint(
        "ck_branch_forfeiture_pct_range",
        "branches",
        "deposit_forfeiture_pct >= 0 AND deposit_forfeiture_pct <= 100",
    )
    op.create_check_constraint(
        "ck_service_forfeiture_pct_range",
        "services",
        "deposit_forfeiture_pct IS NULL OR "
        "(deposit_forfeiture_pct >= 0 AND deposit_forfeiture_pct <= 100)",
    )
    # PERCENT deposit values must be in [0, 100]; FIXED values must be >= 0.
    op.create_check_constraint(
        "ck_service_deposit_value_valid",
        "services",
        "(deposit_type = 'NONE' AND deposit_value = 0) OR "
        "(deposit_type = 'FIXED' AND deposit_value >= 0) OR "
        "(deposit_type = 'PERCENT' AND deposit_value >= 0 AND deposit_value <= 100)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_service_deposit_value_valid", "services", type_="check")
    op.drop_constraint("ck_service_forfeiture_pct_range", "services", type_="check")
    op.drop_constraint("ck_branch_forfeiture_pct_range", "branches", type_="check")

    op.drop_column("branches", "deposit_forfeiture_pct")
    op.drop_column("services", "deposit_forfeiture_pct")
    op.drop_column("services", "deposit_value")
    op.drop_column("services", "deposit_type")

    op.execute("DROP TYPE service_deposit_type")
