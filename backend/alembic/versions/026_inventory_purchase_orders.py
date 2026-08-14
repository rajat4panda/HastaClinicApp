"""026 — inventory enhancements: purchase orders + item enrichment

Adds:
  purchase_orders       — PO header (supplier, expected delivery, status)
  purchase_order_items  — line items per PO
  inventory_items.supplier_contact  — supplier name/phone for reorder
  inventory_items.max_stock         — optional max stock level
  inventory_items.barcode           — for mobile scan (Step 11)

Revision ID: 026_inventory_purchase_orders
Revises:     025_memberships_giftcards_promos
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from alembic import op

revision = "026_inventory_purchase_orders"
down_revision = "025_memberships_giftcards_promos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Enrich inventory_items (IF NOT EXISTS — idempotent) ───────────────────
    op.execute("ALTER TABLE inventory_items ADD COLUMN IF NOT EXISTS supplier_contact VARCHAR(300)")
    op.execute("ALTER TABLE inventory_items ADD COLUMN IF NOT EXISTS max_stock NUMERIC(12,2)")
    op.execute("ALTER TABLE inventory_items ADD COLUMN IF NOT EXISTS barcode VARCHAR(100)")
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_indexes
                WHERE tablename='inventory_items' AND indexname='ix_inventory_items_barcode'
            ) THEN
                CREATE INDEX ix_inventory_items_barcode ON inventory_items (barcode)
                WHERE barcode IS NOT NULL;
            END IF;
        END $$;
    """)

    # ── purchase_orders ────────────────────────────────────────────────────────
    op.create_table(
        "purchase_orders",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_by_id", UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("po_number",       sa.String(50),  nullable=False, unique=True),
        sa.Column("supplier_name",   sa.String(300), nullable=False),
        sa.Column("supplier_contact", sa.String(200), nullable=True),
        sa.Column("expected_date",   sa.Date, nullable=True),
        sa.Column("status",          sa.String(20), nullable=False,
                  server_default="DRAFT"),          # DRAFT|SENT|RECEIVED|CANCELLED
        sa.Column("total_value",     sa.Numeric(14, 2), server_default="0"),
        sa.Column("notes",           sa.Text),
        sa.Column("grn_id", UUID(as_uuid=True),
                  sa.ForeignKey("goods_received_notes.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_purchase_orders_branch_id", "purchase_orders", ["branch_id"])
    op.create_index("ix_purchase_orders_status",    "purchase_orders", ["status"])

    # ── purchase_order_items ───────────────────────────────────────────────────
    op.create_table(
        "purchase_order_items",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("po_id", UUID(as_uuid=True),
                  sa.ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("inventory_item_id", UUID(as_uuid=True),
                  sa.ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity_ordered", sa.Numeric(12, 2), nullable=False),
        sa.Column("unit_cost",        sa.Numeric(12, 2), nullable=False),
        sa.Column("total_cost",       sa.Numeric(14, 2), nullable=False),
        sa.Column("notes",            sa.Text),
    )
    op.create_index("ix_po_items_po_id", "purchase_order_items", ["po_id"])


def downgrade() -> None:
    op.drop_index("ix_po_items_po_id", table_name="purchase_order_items")
    op.drop_table("purchase_order_items")

    op.drop_index("ix_purchase_orders_status",    table_name="purchase_orders")
    op.drop_index("ix_purchase_orders_branch_id", table_name="purchase_orders")
    op.drop_table("purchase_orders")

    op.drop_index("ix_inventory_items_barcode", table_name="inventory_items")
    op.drop_column("inventory_items", "barcode")
    op.drop_column("inventory_items", "max_stock")
    op.drop_column("inventory_items", "supplier_contact")
