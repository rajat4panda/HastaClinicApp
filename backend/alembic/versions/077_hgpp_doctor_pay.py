"""
S31 — HGPP doctor-pay engine (Rate Card / Participants / Monthly Records)

Digitises the "HGPP_HASTA-Incentive-FullYear" workbook:

hgpp_rate_cards      Rate Card sheet: unit rates + three slab tables +
                     qualifying gates as one JSONB config, versioned by
                     effective_from. Exactly one ACTIVE per branch
                     (partial unique index).
hgpp_participants    Which staff are on the scheme + monthly base salary.
hgpp_monthly_records One row per (staff, month): the sheet's MONTHLY
                     INPUTS columns plus, once LOCKED, a frozen snapshot
                     of the full earnings breakdown. Cash figures for
                     OPEN months are computed live from payments —
                     never stored — so there is nothing to invalidate.

Status uses VARCHAR + CHECK, not a PG enum (066/068 learnings: enum
idempotency ceremony not worth it for a 2-value set). The SQLAlchemy
model declares Enum(..., create_type=False) with the same value set,
which binds fine to a VARCHAR column.

Revision: 077_hgpp_doctor_pay
Revises:  076_whatsapp_inbox
"""
from alembic import op

revision      = "077_hgpp_doctor_pay"
down_revision = "076_whatsapp_inbox"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS hgpp_rate_cards (
            id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id      UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
            name           VARCHAR(120) NOT NULL DEFAULT 'HGPP Rate Card',
            config         JSONB NOT NULL,
            is_active      BOOLEAN NOT NULL DEFAULT TRUE,
            effective_from DATE NOT NULL,
            note           TEXT,
            created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_hgpp_rate_cards_branch_id "
        "ON hgpp_rate_cards (branch_id)"
    )
    # Exactly one ACTIVE card per branch.
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_hgpp_rate_card_active "
        "ON hgpp_rate_cards (branch_id) WHERE is_active"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS hgpp_participants (
            id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id           UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
            staff_id            UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            base_salary_monthly NUMERIC(12,2) NOT NULL DEFAULT 0,
            is_active           BOOLEAN NOT NULL DEFAULT TRUE,
            joined_from         DATE,
            created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_hgpp_participant UNIQUE (branch_id, staff_id),
            CONSTRAINT hgpp_salary_nonneg_chk CHECK (base_salary_monthly >= 0)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_hgpp_participants_branch_id "
        "ON hgpp_participants (branch_id)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS hgpp_monthly_records (
            id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id            UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
            staff_id             UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            month                DATE NOT NULL,
            consults_seen        INTEGER NOT NULL DEFAULT 0,
            conversion_pct       NUMERIC(6,4) NOT NULL DEFAULT 0,
            repeat_patients      INTEGER NOT NULL DEFAULT 0,
            google_reviews       INTEGER NOT NULL DEFAULT 0,
            videos               INTEGER NOT NULL DEFAULT 0,
            camps                INTEGER NOT NULL DEFAULT 0,
            satisfaction_pct     NUMERIC(6,4) NOT NULL DEFAULT 0,
            responses            INTEGER NOT NULL DEFAULT 0,
            status               VARCHAR(10) NOT NULL DEFAULT 'OPEN',
            locked_at            TIMESTAMPTZ,
            locked_by            UUID REFERENCES users(id) ON DELETE SET NULL,
            note                 TEXT,
            snap_collected       NUMERIC(14,2),
            snap_packages_done   INTEGER,
            snap_procedures_done INTEGER,
            snap_base_salary     NUMERIC(12,2),
            snap_total_take_home NUMERIC(12,2),
            snap_incentive_only  NUMERIC(12,2),
            snap_breakdown       JSONB,
            created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_hgpp_month_record UNIQUE (branch_id, staff_id, month),
            CONSTRAINT hgpp_month_status_chk CHECK (status IN ('OPEN','LOCKED')),
            CONSTRAINT hgpp_month_first_day_chk CHECK (EXTRACT(DAY FROM month) = 1),
            CONSTRAINT hgpp_pct_range_chk CHECK (
                conversion_pct BETWEEN 0 AND 1 AND satisfaction_pct BETWEEN 0 AND 1
            )
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_hgpp_records_branch_month "
        "ON hgpp_monthly_records (branch_id, month)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_hgpp_monthly_records_staff_id "
        "ON hgpp_monthly_records (staff_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS hgpp_monthly_records")
    op.execute("DROP TABLE IF EXISTS hgpp_participants")
    op.execute("DROP TABLE IF EXISTS hgpp_rate_cards")
