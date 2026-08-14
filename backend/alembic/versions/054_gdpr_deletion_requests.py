"""054 — GDPR deletion requests table (S2.4)

Revision ID: 054_gdpr_deletion_requests
Revises:     053_field_level_encryption

Creates ``gdpr_deletion_requests`` which tracks the 30-day soft-delete
window for customer accounts (GDPR Article 17 — right to erasure).

A single row represents one request from a customer. Lifecycle:

    REQUESTED  ──┬──> ANONYMIZED (after 30 days, by Celery)
                 └──> CANCELLED  (customer changed their mind)

A customer who cancels and then re-requests gets a new row; old rows
remain for audit.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "054_gdpr_deletion_requests"
down_revision = "053_field_level_encryption"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gdpr_deletion_requests",
        sa.Column("id", UUID(as_uuid=True),
                  server_default=sa.text("gen_random_uuid()"),
                  primary_key=True),
        sa.Column("customer_id", UUID(as_uuid=True),
                  sa.ForeignKey("customers.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("status", sa.String(20),
                  nullable=False, server_default="REQUESTED"),

        sa.Column("requested_at", sa.DateTime(timezone=True),
                  nullable=False, server_default=sa.text("now()")),
        sa.Column("scheduled_anonymization_at", sa.DateTime(timezone=True),
                  nullable=False),

        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.Text, nullable=True),

        sa.Column("anonymized_at", sa.DateTime(timezone=True), nullable=True),

        sa.Column("requester_ip", sa.String(45), nullable=True),
        sa.Column("requester_user_agent", sa.Text, nullable=True),
        sa.Column("reason", sa.Text, nullable=True),
    )

    op.create_index(
        "ix_gdpr_deletion_requests_customer_status",
        "gdpr_deletion_requests",
        ["customer_id", "status"],
    )

    # The sweep query filters by (status = REQUESTED AND scheduled <= now()).
    # This partial index keeps the hourly sweep cheap regardless of historical
    # row count.
    op.execute("""
        CREATE INDEX ix_gdpr_pending_due
            ON gdpr_deletion_requests (scheduled_anonymization_at)
            WHERE status = 'REQUESTED'
    """)

    # CHECK constraint pins valid status values (defence in depth — the app
    # enum already enforces this).
    op.create_check_constraint(
        "ck_gdpr_status_valid",
        "gdpr_deletion_requests",
        "status IN ('REQUESTED', 'CANCELLED', 'ANONYMIZED')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_gdpr_status_valid", "gdpr_deletion_requests", type_="check")
    op.execute("DROP INDEX IF EXISTS ix_gdpr_pending_due")
    op.drop_index("ix_gdpr_deletion_requests_customer_status",
                  table_name="gdpr_deletion_requests")
    op.drop_table("gdpr_deletion_requests")
