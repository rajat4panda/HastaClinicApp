"""033 customer-patient links (P1-07)

Creates the ``customer_patients`` join table that replaces the fragile
``SELECT Patient WHERE phone = customer.phone LIMIT 1`` pattern used in
customer-facing routes.

Why a join table, not a single ``customers.patient_id`` FK
──────────────────────────────────────────────────────────────────────
The Phased Plan literally says "add ``customers.patient_id`` FK", but a
single FK forces a winner when a customer is a patient at more than one
branch. HASTA's ``patients`` table has a composite index on
``(branch_id, phone)`` — phone alone is NOT unique; a walk-in at branch
A and branch B produces two separate patient rows for the same person.

A single FK would (silently) pick one branch and make the other
branch's appointment/invoice history invisible to the customer app.
Today the bug is masked behind ``.limit(1)`` in the Python code; a FK
would just move it into the schema.

A join table models the many-to-many reality correctly:
    - Phase 1 single-clinic deployments: 1 customer : 1 patient — works
    - Phase 7 franchise deployments:    1 customer : N patients — works
    - Customer app queries span all linked branches without data loss

Backfill
──────────────────────────────────────────────────────────────────────
For every existing customer, link them to every patient row that shares
their phone number. ``ON CONFLICT DO NOTHING`` makes this idempotent.
One pure-SQL statement, atomic inside the migration transaction.

Revision ID: 033_customer_patient_links
Revises: 032_audit_log_triggers
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID


revision = "033_customer_patient_links"
down_revision = "032_audit_log_triggers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. Create the join table ─────────────────────────────────────────
    op.create_table(
        "customer_patients",
        sa.Column(
            "customer_id",
            UUID(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "patient_id",
            UUID(as_uuid=True),
            sa.ForeignKey("patients.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "linked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        # link_source tells us how this row came to exist. Values:
        #   'phone_backfill'    — one-time backfill during this migration
        #   'otp_verification'  — created during customer login
        #   'booking_flow'      — created when customer booked at a branch
        # Useful later for compliance questions ("why is customer X
        # linked to patient Y?") and for debugging bad links.
        sa.Column(
            "link_source",
            sa.String(20),
            nullable=False,
            server_default="phone_backfill",
        ),
        sa.PrimaryKeyConstraint("customer_id", "patient_id", name="pk_customer_patients"),
    )

    # Secondary index for the "given a patient, who are the linked
    # customers?" direction (rare but needed for admin tools). The PK
    # already provides a fast (customer_id, patient_id) lookup.
    op.create_index(
        "ix_customer_patients_patient_id",
        "customer_patients",
        ["patient_id"],
    )

    # ── 2. Backfill existing matches by phone ────────────────────────────
    # Single statement, idempotent. Safe to re-run if the migration is
    # ever replayed.
    op.execute(
        """
        INSERT INTO customer_patients (customer_id, patient_id, link_source)
        SELECT c.id, p.id, 'phone_backfill'
        FROM customers c
        JOIN patients p ON p.phone = c.phone
        ON CONFLICT (customer_id, patient_id) DO NOTHING
        """
    )


def downgrade() -> None:
    op.drop_index("ix_customer_patients_patient_id", table_name="customer_patients")
    op.drop_table("customer_patients")
