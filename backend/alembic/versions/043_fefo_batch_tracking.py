"""043 — FEFO batch tracking (P3-09 / P3-10)

Adds two columns that enable first-expiry-first-out dispersal:

  grn_items.qty_available
    Tracks how much of each received batch remains available.
    Seeded from quantity_received for all existing rows.
    Decremented by the inventory service on each dispersal.

  stock_dispersal_items.grn_item_id
    Links each dispersal line to the specific GRN batch that was consumed.
    Nullable for rows created before this migration.
    Enables batch-level traceability: 'which patients received batch X?'
"""
from __future__ import annotations

from alembic import op

revision      = '043_fefo_batch_tracking'
down_revision = '042_appointment_aftercare_notes'
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # P3-09: track available quantity per GRN batch
    op.execute("""
        ALTER TABLE grn_items
            ADD COLUMN IF NOT EXISTS qty_available NUMERIC(12, 2)
    """)
    # Backfill existing rows so available = received
    op.execute("""
        UPDATE grn_items
           SET qty_available = quantity_received
         WHERE qty_available IS NULL
    """)
    op.execute("""
        ALTER TABLE grn_items
            ALTER COLUMN qty_available SET NOT NULL,
            ALTER COLUMN qty_available SET DEFAULT 0,
            ADD CONSTRAINT grn_items_qty_available_nonneg
                CHECK (qty_available >= 0)
    """)

    # P3-10: link each dispersal line back to the consumed batch
    op.execute("""
        ALTER TABLE stock_dispersal_items
            ADD COLUMN IF NOT EXISTS grn_item_id INTEGER
                REFERENCES grn_items(id) ON DELETE SET NULL
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_sdi_grn_item
            ON stock_dispersal_items(grn_item_id)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_sdi_grn_item")
    op.execute("ALTER TABLE stock_dispersal_items DROP COLUMN IF EXISTS grn_item_id")
    op.execute("ALTER TABLE grn_items DROP CONSTRAINT IF EXISTS grn_items_qty_available_nonneg")
    op.execute("ALTER TABLE grn_items DROP COLUMN IF EXISTS qty_available")
