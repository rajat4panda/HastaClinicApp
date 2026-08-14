"""009 create inventory

Revision ID: 009_create_inventory
Revises: 008_create_payments
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.dialects.postgresql import ENUM as PgEnum

revision = "009_create_inventory"
down_revision = "008_create_payments"
branch_labels = None
depends_on = None

move_type = PgEnum("GRN","DISPERSAL","ADJUSTMENT","RETURN","TRANSFER",
                   name="movement_type_enum", create_type=False)


def upgrade() -> None:
    op.execute("""DO $$ BEGIN CREATE TYPE movement_type_enum AS ENUM
        ('GRN','DISPERSAL','ADJUSTMENT','RETURN','TRANSFER');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;""")

    op.create_table("inventory_categories",
        sa.Column("id",          sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("branch_id",   UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name",        sa.String(200), nullable=False),
        sa.Column("description", sa.Text),
    )
    op.create_index("ix_inventory_categories_branch", "inventory_categories", ["branch_id"])

    op.create_table("inventory_items",
        sa.Column("id",            UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id",     UUID(as_uuid=True), sa.ForeignKey("branches.id",             ondelete="RESTRICT"), nullable=False),
        sa.Column("category_id",   sa.Integer,          sa.ForeignKey("inventory_categories.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name",          sa.String(300), nullable=False),
        sa.Column("sku",           sa.String(100), nullable=False),
        sa.Column("unit",          sa.String(50),  nullable=False),
        sa.Column("reorder_level", sa.Numeric(12,2), server_default="0"),
        sa.Column("current_stock", sa.Numeric(14,2), nullable=False, server_default="0"),
        sa.Column("unit_cost",     sa.Numeric(12,2)),
        sa.Column("is_active",     sa.Boolean, nullable=False, server_default="true"),
        sa.Column("notes",         sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_unique_constraint("uq_inventory_items_sku", "inventory_items", ["sku"])
    op.create_index("ix_inventory_items_sku",       "inventory_items", ["sku"])
    op.create_index("ix_inventory_items_branch_id", "inventory_items", ["branch_id"])

    op.create_table("goods_received_notes",
        sa.Column("id",                  UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id",           UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_by_id",       UUID(as_uuid=True), sa.ForeignKey("users.id",    ondelete="SET NULL"),  nullable=True),
        sa.Column("grn_number",          sa.String(50),  nullable=False),
        sa.Column("supplier_name",       sa.String(300), nullable=False),
        sa.Column("supplier_invoice_no", sa.String(100)),
        sa.Column("received_date",       sa.Date, nullable=False),
        sa.Column("total_value",         sa.Numeric(14,2), server_default="0"),
        sa.Column("notes",               sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_unique_constraint("uq_grn_number", "goods_received_notes", ["grn_number"])
    op.create_index("ix_grn_branch_date", "goods_received_notes", ["branch_id","received_date"])

    op.create_table("grn_items",
        sa.Column("id",                sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("grn_id",            UUID(as_uuid=True), sa.ForeignKey("goods_received_notes.id", ondelete="CASCADE"),  nullable=False),
        sa.Column("inventory_item_id", UUID(as_uuid=True), sa.ForeignKey("inventory_items.id",      ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity_received", sa.Numeric(12,2), nullable=False),
        sa.Column("unit_cost",         sa.Numeric(12,2), nullable=False),
        sa.Column("total_cost",        sa.Numeric(14,2), nullable=False),
        sa.Column("batch_number",      sa.String(100)),
        sa.Column("expiry_date",       sa.Date),
    )
    op.create_index("ix_grn_items_grn_id", "grn_items", ["grn_id"])

    op.create_table("stock_dispersals",
        sa.Column("id",              UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id",       UUID(as_uuid=True), sa.ForeignKey("branches.id",     ondelete="RESTRICT"), nullable=False),
        sa.Column("appointment_id",  UUID(as_uuid=True), sa.ForeignKey("appointments.id", ondelete="SET NULL"),  nullable=True),
        sa.Column("dispersed_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id",        ondelete="SET NULL"),  nullable=True),
        sa.Column("dispersal_date",  sa.Date, nullable=False),
        sa.Column("notes",           sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_dispersals_branch_date", "stock_dispersals", ["branch_id","dispersal_date"])

    op.create_table("stock_dispersal_items",
        sa.Column("id",                sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("dispersal_id",      UUID(as_uuid=True), sa.ForeignKey("stock_dispersals.id", ondelete="CASCADE"),  nullable=False),
        sa.Column("inventory_item_id", UUID(as_uuid=True), sa.ForeignKey("inventory_items.id",  ondelete="RESTRICT"), nullable=False),
        sa.Column("quantity",          sa.Numeric(12,2), nullable=False),
        sa.Column("unit_cost",         sa.Numeric(12,2)),
    )
    op.create_index("ix_dispersal_items_dispersal_id", "stock_dispersal_items", ["dispersal_id"])

    op.create_table("stock_movements",
        sa.Column("id",                UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id",         UUID(as_uuid=True), sa.ForeignKey("branches.id",       ondelete="RESTRICT"), nullable=False),
        sa.Column("inventory_item_id", UUID(as_uuid=True), sa.ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("movement_type",     move_type, nullable=False),
        sa.Column("quantity_delta",    sa.Numeric(14,2), nullable=False),
        sa.Column("stock_after",       sa.Numeric(14,2), nullable=False),
        sa.Column("reference_id",      UUID(as_uuid=True)),
        sa.Column("reference_type",    sa.String(50)),
        sa.Column("notes",             sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_stock_movements_item",   "stock_movements", ["inventory_item_id","created_at"])
    op.create_index("ix_stock_movements_branch", "stock_movements", ["branch_id","created_at"])
    op.execute("ALTER TABLE stock_movements ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE RULE no_update_stock_movements AS ON UPDATE TO stock_movements DO INSTEAD NOTHING")
    op.execute("CREATE RULE no_delete_stock_movements AS ON DELETE TO stock_movements DO INSTEAD NOTHING")


def downgrade() -> None:
    op.execute("DROP RULE IF EXISTS no_delete_stock_movements ON stock_movements")
    op.execute("DROP RULE IF EXISTS no_update_stock_movements ON stock_movements")
    op.drop_table("stock_movements")
    op.drop_table("stock_dispersal_items")
    op.drop_table("stock_dispersals")
    op.drop_table("grn_items")
    op.drop_table("goods_received_notes")
    op.drop_table("inventory_items")
    op.drop_table("inventory_categories")
    op.execute("DROP TYPE IF EXISTS movement_type_enum")
