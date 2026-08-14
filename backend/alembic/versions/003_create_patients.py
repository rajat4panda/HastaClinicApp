"""003 create patients table

Revision ID: 003_create_patients
Revises: 002_create_users
Create Date: 2026-04-04

HAC code generation uses the PostgreSQL sequence `hac_seq`
and the helper function `generate_hac_code()` — both defined here.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = "003_create_patients"
down_revision = "002_create_users"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── HAC sequence ─────────────────────────────────────────────────────────
    op.execute("""
        CREATE SEQUENCE IF NOT EXISTS hac_seq
            START 1
            INCREMENT 1
            CACHE 10
    """)

    # ── HAC code generator function ───────────────────────────────────────────
    op.execute("""
        CREATE OR REPLACE FUNCTION generate_hac_code() RETURNS TEXT AS $$
        BEGIN
            RETURN 'HAC-' || TO_CHAR(NOW(), 'YYYY') || '-' || LPAD(nextval('hac_seq')::TEXT, 5, '0');
        END;
        $$ LANGUAGE plpgsql
    """)

    # ── Patients table ────────────────────────────────────────────────────────
    op.create_table(
        "patients",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False,
                  server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("hac_code", sa.String(20), nullable=False),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("dob", sa.Date(), nullable=True),
        sa.Column("gender", sa.String(20), nullable=True),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column(
            "medical_history",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text(
                """'{"allergies":[],"conditions":[],"medications":[],"surgical_history":[],"notes":""}'::jsonb"""
            ),
        ),
        sa.Column("consent_signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consent_signature_url", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        # Constraints
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("hac_code", name="uq_patients_hac_code"),
    )

    # ── Indexes ───────────────────────────────────────────────────────────────
    op.create_index("ix_patients_branch_id", "patients", ["branch_id"])
    op.create_index("ix_patients_hac_code", "patients", ["hac_code"])
    op.create_index("ix_patients_phone", "patients", ["phone"])
    op.create_index("ix_patients_email", "patients", ["email"])
    # Composite: branch + phone (fast duplicate check)
    op.create_index("ix_patients_branch_phone", "patients", ["branch_id", "phone"])
    # Composite: branch + email
    op.create_index("ix_patients_branch_email", "patients", ["branch_id", "email"])

    # ── updated_at trigger ────────────────────────────────────────────────────
    # Some earlier environments do not define this helper function in migration 001,
    # so create it defensively here before attaching the trigger.
    op.execute("""
        CREATE OR REPLACE FUNCTION set_updated_at() RETURNS TRIGGER AS $$
        BEGIN
            NEW.updated_at = NOW();
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("DROP TRIGGER IF EXISTS trg_patients_updated_at ON patients")
    op.execute("""
        CREATE TRIGGER trg_patients_updated_at
            BEFORE UPDATE ON patients
            FOR EACH ROW EXECUTE FUNCTION set_updated_at()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_patients_updated_at ON patients")
    op.drop_table("patients")
    op.execute("DROP FUNCTION IF EXISTS generate_hac_code()")
    op.execute("DROP SEQUENCE IF EXISTS hac_seq")
