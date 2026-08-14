"""
Inventory models — Step 11 update.

Changes:
  InventoryItem: + supplier_contact, max_stock, barcode
  New: PurchaseOrder, PurchaseOrderItem
"""
import enum

from sqlalchemy import (
    Boolean, Column, Date, DateTime, Enum, ForeignKey,
    Integer, Numeric, String, Text, func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class MovementType(str, enum.Enum):
    GRN        = "GRN"
    DISPERSAL  = "DISPERSAL"
    ADJUSTMENT = "ADJUSTMENT"
    RETURN     = "RETURN"
    TRANSFER   = "TRANSFER"


# ── InventoryCategory ──────────────────────────────────────────────────────────

class InventoryCategory(Base):
    __tablename__ = "inventory_categories"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    branch_id   = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False)
    name        = Column(String(200), nullable=False)
    description = Column(Text)

    items = relationship("InventoryItem", back_populates="category", lazy="dynamic")


# ── InventoryItem ──────────────────────────────────────────────────────────────

class InventoryItem(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "inventory_items"

    branch_id        = Column(UUID(as_uuid=True), ForeignKey("branches.id",             ondelete="RESTRICT"), nullable=False, index=True)
    category_id      = Column(Integer,             ForeignKey("inventory_categories.id", ondelete="SET NULL"), nullable=True)
    name             = Column(String(300), nullable=False)
    sku              = Column(String(100), nullable=False, unique=True, index=True)
    barcode          = Column(String(100), nullable=True, index=True)   # Step 11
    unit             = Column(String(50),  nullable=False)
    reorder_level    = Column(Numeric(12, 2), default=0)
    max_stock        = Column(Numeric(12, 2), nullable=True)            # Step 11
    current_stock    = Column(Numeric(14, 2), nullable=False, default=0)
    unit_cost        = Column(Numeric(12, 2))
    supplier_contact = Column(String(300), nullable=True)               # Step 11
    is_active        = Column(Boolean, nullable=False, default=True)
    notes            = Column(Text)

    category  = relationship("InventoryCategory", back_populates="items")
    movements = relationship("StockMovement", back_populates="item", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<InventoryItem {self.sku} stock={self.current_stock}>"


# ── GoodsReceivedNote ──────────────────────────────────────────────────────────

class GoodsReceivedNote(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "goods_received_notes"

    branch_id           = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    created_by_id       = Column(UUID(as_uuid=True), ForeignKey("users.id",    ondelete="SET NULL"),  nullable=True)
    grn_number          = Column(String(50),  nullable=False, unique=True, index=True)
    supplier_name       = Column(String(300), nullable=False)
    supplier_invoice_no = Column(String(100))
    received_date       = Column(Date, nullable=False)
    total_value         = Column(Numeric(14, 2), default=0)
    notes               = Column(Text)

    items      = relationship("GRNItem", back_populates="grn", cascade="all, delete-orphan")
    created_by = relationship("User", foreign_keys=[created_by_id])


class GRNItem(Base):
    __tablename__ = "grn_items"

    id                = Column(Integer, primary_key=True, autoincrement=True)
    grn_id            = Column(UUID(as_uuid=True), ForeignKey("goods_received_notes.id", ondelete="CASCADE"),  nullable=False)
    inventory_item_id = Column(UUID(as_uuid=True), ForeignKey("inventory_items.id",      ondelete="RESTRICT"), nullable=False)
    quantity_received = Column(Numeric(12, 2), nullable=False)
    unit_cost         = Column(Numeric(12, 2), nullable=False)
    total_cost        = Column(Numeric(14, 2), nullable=False)
    batch_number      = Column(String(100))
    expiry_date       = Column(Date)
    # P3-09: tracks remaining available units for FEFO dispersal
    qty_available     = Column(Numeric(12, 2), nullable=False, default=0)

    grn  = relationship("GoodsReceivedNote", back_populates="items")
    item = relationship("InventoryItem")


# ── PurchaseOrder ──────────────────────────────────────────────────────────────

class PurchaseOrder(UUIDMixin, TimestampMixin, Base):
    """
    PO raised to a supplier before goods are received.
    status: DRAFT | SENT | RECEIVED | CANCELLED
    Links to a GRN when received.
    """
    __tablename__ = "purchase_orders"

    branch_id        = Column(UUID(as_uuid=True), ForeignKey("branches.id",            ondelete="RESTRICT"), nullable=False, index=True)
    created_by_id    = Column(UUID(as_uuid=True), ForeignKey("users.id",               ondelete="SET NULL"),  nullable=True)
    grn_id           = Column(UUID(as_uuid=True), ForeignKey("goods_received_notes.id", ondelete="SET NULL"),  nullable=True)
    po_number        = Column(String(50),  nullable=False, unique=True)
    supplier_name    = Column(String(300), nullable=False)
    supplier_contact = Column(String(200), nullable=True)
    expected_date    = Column(Date, nullable=True)
    status           = Column(String(20), nullable=False, default="DRAFT", index=True)
    total_value      = Column(Numeric(14, 2), default=0)
    notes            = Column(Text)

    items      = relationship("PurchaseOrderItem", back_populates="po", cascade="all, delete-orphan")
    created_by = relationship("User", foreign_keys=[created_by_id])
    grn        = relationship("GoodsReceivedNote", foreign_keys=[grn_id])

    def __repr__(self) -> str:
        return f"<PurchaseOrder {self.po_number} [{self.status}]>"


class PurchaseOrderItem(Base):
    __tablename__ = "purchase_order_items"

    id                = Column(Integer, primary_key=True, autoincrement=True)
    po_id             = Column(UUID(as_uuid=True), ForeignKey("purchase_orders.id",  ondelete="CASCADE"),  nullable=False)
    inventory_item_id = Column(UUID(as_uuid=True), ForeignKey("inventory_items.id",  ondelete="RESTRICT"), nullable=False)
    quantity_ordered  = Column(Numeric(12, 2), nullable=False)
    unit_cost         = Column(Numeric(12, 2), nullable=False)
    total_cost        = Column(Numeric(14, 2), nullable=False)
    notes             = Column(Text)

    po   = relationship("PurchaseOrder", back_populates="items")
    item = relationship("InventoryItem")


# ── StockDispersal ─────────────────────────────────────────────────────────────

class StockDispersal(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "stock_dispersals"

    branch_id       = Column(UUID(as_uuid=True), ForeignKey("branches.id",     ondelete="RESTRICT"), nullable=False, index=True)
    appointment_id  = Column(UUID(as_uuid=True), ForeignKey("appointments.id", ondelete="SET NULL"),  nullable=True)
    dispersed_by_id = Column(UUID(as_uuid=True), ForeignKey("users.id",        ondelete="SET NULL"),  nullable=True)
    dispersal_date  = Column(Date, nullable=False)
    # S19 — provenance. 'MANUAL' = staff via inventory UI; 'AUTO_KIT' = the
    # treatment-completion auto-deduction. Also the idempotency key: the
    # deduction path checks for an existing AUTO_KIT dispersal on the appointment
    # before deducting, so a replayed appointment.completed event is a no-op.
    source          = Column(String(20), nullable=False, server_default="MANUAL", default="MANUAL")
    notes           = Column(Text)

    items        = relationship("StockDispersalItem", back_populates="dispersal", cascade="all, delete-orphan")
    dispersed_by = relationship("User", foreign_keys=[dispersed_by_id])


class StockDispersalItem(Base):
    __tablename__ = "stock_dispersal_items"

    id                = Column(Integer, primary_key=True, autoincrement=True)
    dispersal_id      = Column(UUID(as_uuid=True), ForeignKey("stock_dispersals.id", ondelete="CASCADE"),  nullable=False)
    inventory_item_id = Column(UUID(as_uuid=True), ForeignKey("inventory_items.id",  ondelete="RESTRICT"), nullable=False)
    quantity          = Column(Numeric(12, 2), nullable=False)
    unit_cost         = Column(Numeric(12, 2))
    # P3-10: which GRN batch was consumed (enables FEFO traceability)
    grn_item_id       = Column(Integer, ForeignKey("grn_items.id", ondelete="SET NULL"), nullable=True, index=True)

    dispersal = relationship("StockDispersal", back_populates="items")
    item      = relationship("InventoryItem")
    grn_item  = relationship("GRNItem")


# ── StockMovement — append-only ledger ────────────────────────────────────────

class StockMovement(UUIDMixin, Base):
    """Append-only ledger entry for every stock change."""
    __tablename__ = "stock_movements"

    created_at        = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    branch_id         = Column(UUID(as_uuid=True), ForeignKey("branches.id",        ondelete="RESTRICT"), nullable=False, index=True)
    inventory_item_id = Column(UUID(as_uuid=True), ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False, index=True)
    movement_type     = Column(Enum(MovementType, name="movement_type_enum"), nullable=False)
    quantity_delta    = Column(Numeric(14, 2), nullable=False)
    stock_after       = Column(Numeric(14, 2), nullable=False)
    reference_id      = Column(UUID(as_uuid=True))
    reference_type    = Column(String(50))
    notes             = Column(Text)

    item = relationship("InventoryItem", back_populates="movements")
