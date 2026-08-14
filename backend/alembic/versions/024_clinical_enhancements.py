"""024 — clinical notes enhancements: body map + follow-up date

Adds to clinical_notes:
  - body_map_annotations JSONB  — [{zone, label, color, notes}, ...]
  - follow_up_date       Date   — concrete follow-up date (derived from
                                  follow_up_days; stored separately so
                                  Celery can query it directly without math)

Revision ID: 024_clinical_enhancements
Revises:     023_create_staff_resources
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from alembic import op

revision = "024_clinical_enhancements"
down_revision = "023_create_staff_resources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "clinical_notes",
        sa.Column(
            "body_map_annotations",
            JSONB,
            nullable=True,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "clinical_notes",
        sa.Column("follow_up_date", sa.Date, nullable=True),
    )
    # Index for the daily follow-up reminder Celery task
    op.create_index(
        "ix_clinical_notes_follow_up_date",
        "clinical_notes",
        ["follow_up_date"],
    )


def downgrade() -> None:
    op.drop_index("ix_clinical_notes_follow_up_date", table_name="clinical_notes")
    op.drop_column("clinical_notes", "follow_up_date")
    op.drop_column("clinical_notes", "body_map_annotations")
