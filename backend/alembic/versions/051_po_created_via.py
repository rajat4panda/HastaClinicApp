"""051 — purchase_orders.created_via (P5-05)

Revision ID: 051_po_created_via
Revises:     050_appointment_followups

What this migration does
------------------------
Adds ``purchase_orders.created_via`` so auto-drafted POs from the
P5-05 sweep are distinguishable from staff-created ones in the same
manager review queue. Without this column the only way to tell them
apart is to grep ``notes`` for a marker string — fragile, and the
manager's filter UI ("show me what the system drafted overnight")
would need to do a LIKE query.

Why a column rather than a JSONB metadata field
------------------------------------------------
The set of values is closed and small (``manual``, ``auto_reorder``,
and a future ``auto_expiry`` from P5-05b). Indexed enum-y columns
filter cleanly. JSONB would be over-engineering for the same
behaviour.

Why VARCHAR rather than a real ENUM type
----------------------------------------
The existing ``purchase_orders.status`` column is also VARCHAR(20)
("DRAFT" | "SENT" | "RECEIVED" | "CANCELLED") — we keep the column
shape consistent with the rest of the table. Switching the table to
ENUMs is its own normalisation pass; not in scope here.

Backward compatibility
----------------------
Existing rows get ``manual`` via the DEFAULT. The application code
sets the value explicitly going forward. No code changes required
for existing PO endpoints — they continue to insert with the column
defaulted to ``manual``.

Idempotency for the sweep
-------------------------
This column is ALSO part of the sweep's idempotency story. The sweep
checks "is there already a DRAFT auto_reorder PO for this branch +
supplier today?" before creating a new one. Without ``created_via``
that check would also match a staff member's manual DRAFT for the
same supplier — a false positive that would silently swallow the
auto-draft.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision      = "051_po_created_via"
down_revision = "050_appointment_followups"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.add_column(
        "purchase_orders",
        sa.Column(
            "created_via",
            sa.String(length=20),
            nullable=False,
            server_default="manual",
        ),
    )
    # Composite index for the manager's review queue:
    #   "show me all DRAFT POs the system created today, by branch".
    op.create_index(
        "ix_po_branch_created_via_status",
        "purchase_orders",
        ["branch_id", "created_via", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_po_branch_created_via_status", table_name="purchase_orders")
    op.drop_column("purchase_orders", "created_via")
