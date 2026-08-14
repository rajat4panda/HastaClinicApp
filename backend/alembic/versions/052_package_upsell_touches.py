"""052 — package_upsell_touches (P5-06)

Revision ID: 052_package_upsell_touches
Revises:     051_po_created_via

What this migration does
------------------------
Creates ``package_upsell_touches`` — one row per package upsell sent.
UNIQUE on ``patient_package_id`` so re-delivery of the
``package.80_used`` event is a silent no-op (the handler catches the
IntegrityError and treats it as the "already sent" path).

Why a dedicated table rather than a flag on patient_packages
------------------------------------------------------------
Three reasons:

1. **Audit value.** A row per touch tells us *when* the upsell was
   sent, *which channel* it landed on, what the offer terms were
   (e.g. 10% off, valid 30 days). A boolean on patient_packages tells
   us nothing about the touch itself.

2. **Reporting later.** When a renewed package gets purchased after
   an upsell, joining that purchase to this table tells us the
   conversion rate. A flag column makes the join shape awkward.

3. **Future re-send.** If the manager decides the offer should be
   resent (e.g. customer asked for it after the first message
   bounced), we can add a second row with a different offer_code and
   keep the original record intact. A flag column would have to be
   reset, losing the history.

What we deliberately don't do here
----------------------------------
- We don't track *redemption* of the upsell. That joins via order /
  invoice records when the renewed package is sold. Tracking
  redemption explicitly requires a "what offer was applied to this
  invoice" column, which is its own pricing-engine story.
- We don't store the message body. Templates change; storing the
  rendered message in this table would freeze old copy in the audit
  trail. The template ID + offer terms is enough provenance.

Idempotency
-----------
UNIQUE(patient_package_id) is the idempotency key. The handler uses
ON CONFLICT DO NOTHING semantics — a second event for the same
package becomes a silent skip, mirroring P5-03's forfeiture table
and P5-04's followups table.
"""
from __future__ import annotations

from alembic import op


revision      = "052_package_upsell_touches"
down_revision = "051_po_created_via"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE package_upsell_touches (
            id                  UUID         PRIMARY KEY DEFAULT gen_random_uuid(),

            patient_package_id  UUID         NOT NULL
                                  REFERENCES patient_packages(id) ON DELETE CASCADE,
            patient_id          UUID         NOT NULL
                                  REFERENCES patients(id)         ON DELETE RESTRICT,
            branch_id           UUID         NOT NULL
                                  REFERENCES branches(id)         ON DELETE CASCADE,
            package_id          UUID         NOT NULL
                                  REFERENCES packages(id)         ON DELETE RESTRICT,

            -- Offer snapshot. Stored alongside the row so a later change to
            -- the campaign config can't rewrite history.
            offer_code          VARCHAR(50)  NOT NULL,    -- e.g. 'PKG_RENEW_10OFF'
            offer_discount_pct  NUMERIC(5,2) NULL,         -- 10.00 → 10% off renewal
            offer_expires_at    TIMESTAMPTZ  NULL,         -- when the discount stops being honoured

            -- Threshold context — what percentage was hit at trigger time.
            -- Captured for analytics ("does upsell at 75% convert better
            -- than at 80%?") without forcing us to recompute later.
            sessions_used_at_trigger    INTEGER NOT NULL,
            sessions_total_at_trigger   INTEGER NOT NULL,
            percent_used_at_trigger     NUMERIC(5,2) NOT NULL,

            -- Comms outcome
            delivery_status     VARCHAR(20) NOT NULL DEFAULT 'PENDING',
              -- 'PENDING' | 'SENT' | 'FAILED'
            delivery_channel    VARCHAR(20) NULL,         -- 'whatsapp' | 'sms' | 'email'
            delivery_error      TEXT        NULL,
            sent_at             TIMESTAMPTZ NULL,

            created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),

            CONSTRAINT chk_percent_in_range
                CHECK (percent_used_at_trigger >= 0
                   AND percent_used_at_trigger <= 100),
            CONSTRAINT chk_sessions_non_negative
                CHECK (sessions_used_at_trigger >= 0
                   AND sessions_total_at_trigger > 0)
        )
        """
    )

    # Idempotency: one upsell per patient package.
    op.execute(
        "CREATE UNIQUE INDEX uq_package_upsell_touches_patient_package "
        "ON package_upsell_touches (patient_package_id)"
    )

    # Branch-scoped reporting + funnel queries.
    op.execute(
        "CREATE INDEX ix_package_upsell_touches_branch_created "
        "ON package_upsell_touches (branch_id, created_at)"
    )

    # Conversion-tracking joins want a quick "did this patient get an
    # upsell touch in the last N days" lookup.
    op.execute(
        "CREATE INDEX ix_package_upsell_touches_patient_created "
        "ON package_upsell_touches (patient_id, created_at)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_package_upsell_touches_patient_created")
    op.execute("DROP INDEX IF EXISTS ix_package_upsell_touches_branch_created")
    op.execute("DROP INDEX IF EXISTS uq_package_upsell_touches_patient_package")
    op.execute("DROP TABLE IF EXISTS package_upsell_touches")
