"""045 — report_schedules table for scheduled report email delivery

Revision ID: 045_report_schedules
Revises:     044_waitlist

Rewritten in raw SQL because ``sa.Enum(..., create_type=False)`` inside
``op.create_table(...)`` does not prevent the DDL visitor from firing
``visit_enum`` → ``CreateEnumType`` under async SQLAlchemy 2.0 + asyncpg.
Matches the raw-SQL pattern already proven in 039_callback_requests and
044_waitlist. Every DDL is idempotent so a half-applied state is
recoverable by just re-running ``alembic upgrade head``.
"""
from __future__ import annotations

from alembic import op


revision      = "045_report_schedules"
down_revision = "044_waitlist"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE report_frequency_enum
                AS ENUM ('DAILY', 'WEEKLY', 'MONTHLY');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)

    op.execute("""
        DO $$ BEGIN
            CREATE TYPE report_export_format_enum
                AS ENUM ('PDF', 'CSV', 'XLSX');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS report_schedules (
            id            UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id     UUID        NOT NULL
                          REFERENCES branches(id) ON DELETE CASCADE,
            created_by_id UUID        REFERENCES users(id) ON DELETE SET NULL,
            report_name   VARCHAR(50)                 NOT NULL,
            format        report_export_format_enum   NOT NULL,
            frequency     report_frequency_enum       NOT NULL,
            send_time     VARCHAR(5)                  NOT NULL DEFAULT '21:00',
            recipients    TEXT[]                      NOT NULL DEFAULT '{}',
            is_active     BOOLEAN                     NOT NULL DEFAULT TRUE,
            last_sent_at  TIMESTAMPTZ,
            last_error    TEXT,
            created_at    TIMESTAMPTZ                 NOT NULL DEFAULT NOW(),
            updated_at    TIMESTAMPTZ                 NOT NULL DEFAULT NOW()
        )
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_report_schedules_branch_id
            ON report_schedules (branch_id)
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_report_schedules_active_time
            ON report_schedules (is_active, send_time, frequency)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_report_schedules_active_time")
    op.execute("DROP INDEX IF EXISTS ix_report_schedules_branch_id")
    op.execute("DROP TABLE IF EXISTS report_schedules")
    op.execute("DROP TYPE  IF EXISTS report_export_format_enum")
    op.execute("DROP TYPE  IF EXISTS report_frequency_enum")