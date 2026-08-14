"""
S16.5-lite — Marketing preference audit trail (DPDP/GDPR compliance)

Records every change to a patient's three marketing opt-out flags so
we have a defensible record of when and how each consent state changed.
Required by:
  * DPDP Act 2023 §6 (right to withdraw consent, audit of withdrawal)
  * GDPR Art 7(1) (controller must demonstrate consent)
  * CAN-SPAM 16 CFR §316.5 (10-day honour on opt-out + record-keeping)

Schema
------
One row per (patient, channel, change). We DON'T overwrite — the audit
is append-only. The current state lives on patients.marketing_*_opted_out;
this table is purely historical.

Why per-channel rows
-------------------
A single PATCH from the customer app may toggle 1, 2, or 3 channels at
once. Storing one row per channel keeps the per-channel history queryable
without JSON parsing — "show me when this patient opted out of email"
becomes a trivial WHERE clause.

Why not a generic audit_log table
---------------------------------
The platform doesn't have a generic audit log yet (it's planned for S18+).
Building one just for this would be over-scoped; a focused table now is
easy to merge into the eventual generic log via a thin adapter view.

Revision: 072_marketing_preference_audit
Revises:  071_marketing_automation
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op


# revision identifiers
revision      = "072_marketing_preference_audit"
down_revision = "071_marketing_automation"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS marketing_preference_audit (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            patient_id      UUID NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
            customer_id     UUID REFERENCES customers(id) ON DELETE SET NULL,
            channel         VARCHAR(20) NOT NULL,
            was_opted_out   BOOLEAN NOT NULL,
            became_opted_out BOOLEAN NOT NULL,
            source          VARCHAR(40) NOT NULL,
            actor_user_id   UUID REFERENCES users(id) ON DELETE SET NULL,
            ip              VARCHAR(64),
            user_agent      VARCHAR(255),
            note            TEXT,
            changed_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT mp_audit_channel_chk CHECK (
                channel IN ('whatsapp','email','sms')
            ),
            CONSTRAINT mp_audit_source_chk CHECK (
                source IN ('customer_app','staff_admin','unsubscribe_link',
                           'webhook_reply','import','system_backfill')
            )
        )
        """
    )

    # Patient-scoped index — most common query is
    # "history for this patient, optionally filtered by channel".
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_mp_audit_patient_changed
            ON marketing_preference_audit (patient_id, changed_at DESC)
        """
    )

    # Customer-scoped index — for "show me everything this customer ever
    # changed across all their linked patients" (cross-branch view).
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_mp_audit_customer_changed
            ON marketing_preference_audit (customer_id, changed_at DESC)
            WHERE customer_id IS NOT NULL
        """
    )

    # Compliance index — "every opt-out event in the last 90 days" for
    # the regulatory reports.
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_mp_audit_optout_recent
            ON marketing_preference_audit (changed_at DESC)
            WHERE became_opted_out = true
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_mp_audit_optout_recent")
    op.execute("DROP INDEX IF EXISTS ix_mp_audit_customer_changed")
    op.execute("DROP INDEX IF EXISTS ix_mp_audit_patient_changed")
    op.execute("DROP TABLE IF EXISTS marketing_preference_audit")
