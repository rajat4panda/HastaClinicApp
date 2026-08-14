"""063 — Invoice items: MEMBERSHIP_REDEMPTION (S10-04)

Revision ID: 063_invoice_membership_redemption
Revises:     062_referrals

Extends:
  invoice_item_type_enum — adds MEMBERSHIP_REDEMPTION

Adds:
  invoice_items.membership_redemption_id
    Soft link from a ₹0 invoice line back to the redemption ledger row.
    Set on POS when the cashier hits "Redeem membership" for a line.
    Lets the receipt show "Covered by Glow Annual · Facial 7 of 12"
    and lets reports trace which redemption a free line represents.

  NOT an FK in the strict sense because membership_redemptions can be
  reversed (a redemption row may be soft-deleted later); we don't want
  cascading deletes to affect invoice history.

Idempotent: all ADD statements use IF NOT EXISTS / DO-block guards.
"""
from __future__ import annotations

from alembic import op

revision      = "063_invoice_membership_redemption"
down_revision = "062_referrals"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # Add MEMBERSHIP_REDEMPTION value to invoice_item_type_enum
    op.execute("""
        DO $$ BEGIN
            ALTER TYPE invoice_item_type_enum
            ADD VALUE IF NOT EXISTS 'MEMBERSHIP_REDEMPTION';
        EXCEPTION WHEN others THEN null;
        END $$;
    """)

    # Soft link column — not a hard FK because redemption_id may be
    # nulled / row deleted later without invalidating the invoice.
    op.execute("""
        ALTER TABLE invoice_items
        ADD COLUMN IF NOT EXISTS membership_redemption_id uuid NULL;
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_invoice_items_membership_redemption
        ON invoice_items (membership_redemption_id)
        WHERE membership_redemption_id IS NOT NULL;
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_invoice_items_membership_redemption;")
    op.execute("ALTER TABLE invoice_items DROP COLUMN IF EXISTS membership_redemption_id;")
    # Note: cannot drop enum values in Postgres without recreating the
    # type — leaving MEMBERSHIP_REDEMPTION in place is harmless.
