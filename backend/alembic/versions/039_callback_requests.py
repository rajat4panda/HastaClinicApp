"""039 — callback_requests table (P2-08)

Stores inbound callback requests submitted via the public customer app.
No auth required to create; staff view is gated behind role.
"""
from __future__ import annotations

from alembic import op

revision      = '039_callback_requests'
down_revision = '038_therapist_profile_fields'
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # Use raw SQL for everything — this completely bypasses SQLAlchemy's
    # automatic CREATE TYPE handling which fires even with create_type=False
    # in the async SQLAlchemy 2.0 + asyncpg context.

    op.execute("""
        DO $$ BEGIN
            CREATE TYPE callback_status AS ENUM
                ('PENDING', 'CONTACTED', 'RESOLVED', 'CANCELLED');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS callback_requests (
            id             UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id      UUID         REFERENCES branches(id) ON DELETE SET NULL,
            name           VARCHAR(200) NOT NULL,
            phone          VARCHAR(20)  NOT NULL,
            preferred_time VARCHAR(100),
            notes          TEXT,
            status         callback_status NOT NULL DEFAULT 'PENDING',
            notified_at    TIMESTAMPTZ,
            contacted_by   UUID         REFERENCES users(id) ON DELETE SET NULL,
            contacted_at   TIMESTAMPTZ,
            ip_address     VARCHAR(45),
            source         VARCHAR(50)  DEFAULT 'customer_app',
            created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW()
        )
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_callback_requests_status
            ON callback_requests (status)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_callback_requests_branch_status
            ON callback_requests (branch_id, status)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_callback_requests_created_at
            ON callback_requests (created_at)
    """)


def downgrade() -> None:
    op.execute('DROP TABLE IF EXISTS callback_requests')
    op.execute('DROP TYPE  IF EXISTS callback_status')
