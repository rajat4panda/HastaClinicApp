"""
InventoryRepository — all DB access for the inventory domain (Step 11).
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.inventory import (
    GoodsReceivedNote, GRNItem, InventoryCategory, InventoryItem,
    PurchaseOrder, PurchaseOrderItem,
    StockDispersal, StockDispersalItem, StockMovement, MovementType,
)


class InventoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    # ── Categories ────────────────────────────────────────────────────────────

    async def list_categories(self, branch_id: UUID) -> list[InventoryCategory]:
        r = await self._s.execute(
            select(InventoryCategory)
            .where(InventoryCategory.branch_id == branch_id)
            .order_by(InventoryCategory.name)
        )
        return list(r.scalars().all())

    async def create_category(self, branch_id: UUID, name: str, description: Optional[str]) -> InventoryCategory:
        cat = InventoryCategory(branch_id=branch_id, name=name, description=description)
        self._s.add(cat)
        await self._s.flush()
        return cat

    # ── Items ─────────────────────────────────────────────────────────────────

    async def list_items(
        self, branch_id: UUID, active_only: bool = True,
        category_id: Optional[int] = None, search: Optional[str] = None,
        low_stock_only: bool = False,
    ) -> list[InventoryItem]:
        stmt = (
            select(InventoryItem)
            .options(selectinload(InventoryItem.category))
            .where(InventoryItem.branch_id == branch_id)
        )
        if active_only:
            stmt = stmt.where(InventoryItem.is_active.is_(True))
        if category_id:
            stmt = stmt.where(InventoryItem.category_id == category_id)
        if search:
            like = f"%{search.lower()}%"
            stmt = stmt.where(
                InventoryItem.name.ilike(like) | InventoryItem.sku.ilike(like)
            )
        if low_stock_only:
            stmt = stmt.where(InventoryItem.current_stock <= InventoryItem.reorder_level)
        r = await self._s.execute(stmt.order_by(InventoryItem.name))
        return list(r.scalars().all())

    async def get_item(self, item_id: UUID, branch_id: UUID) -> Optional[InventoryItem]:
        r = await self._s.execute(
            select(InventoryItem)
            .options(selectinload(InventoryItem.category))
            .where(InventoryItem.id == item_id, InventoryItem.branch_id == branch_id)
        )
        return r.scalar_one_or_none()

    async def get_item_for_update(self, item_id: UUID, branch_id: UUID) -> Optional[InventoryItem]:
        """Row-locked fetch for stock updates."""
        r = await self._s.execute(
            select(InventoryItem)
            .where(InventoryItem.id == item_id, InventoryItem.branch_id == branch_id)
            .with_for_update()
        )
        return r.scalar_one_or_none()

    async def create_item(self, item: InventoryItem) -> InventoryItem:
        self._s.add(item)
        await self._s.flush()
        return item

    async def save_item(self, item: InventoryItem) -> InventoryItem:
        self._s.add(item)
        await self._s.flush()
        return item

    # ── Stock movement ledger ─────────────────────────────────────────────────

    async def append_movement(
        self,
        branch_id:    UUID,
        item_id:      UUID,
        mv_type:      MovementType,
        delta:        Decimal,
        stock_after:  Decimal,
        reference_id: Optional[UUID] = None,
        ref_type:     Optional[str]  = None,
        notes:        Optional[str]  = None,
    ) -> StockMovement:
        mv = StockMovement(
            branch_id=branch_id,
            inventory_item_id=item_id,
            movement_type=mv_type,
            quantity_delta=delta,
            stock_after=stock_after,
            reference_id=reference_id,
            reference_type=ref_type,
            notes=notes,
        )
        self._s.add(mv)
        await self._s.flush()
        return mv

    async def list_movements(
        self,
        branch_id: UUID,
        item_id:   Optional[UUID] = None,
        limit:     int = 100,
    ) -> list[StockMovement]:
        stmt = (
            select(StockMovement)
            .options(selectinload(StockMovement.item))
            .where(StockMovement.branch_id == branch_id)
        )
        if item_id:
            stmt = stmt.where(StockMovement.inventory_item_id == item_id)
        r = await self._s.execute(
            stmt.order_by(StockMovement.created_at.desc()).limit(limit)
        )
        return list(r.scalars().all())

    # ── GRN ───────────────────────────────────────────────────────────────────

    async def next_grn_number(self, branch_id: UUID) -> str:
        r = await self._s.execute(
            select(func.count()).select_from(GoodsReceivedNote)
            .where(GoodsReceivedNote.branch_id == branch_id)
        )
        seq = (r.scalar_one() or 0) + 1
        return f"GRN-{seq:05d}"

    async def create_grn(self, grn: GoodsReceivedNote) -> GoodsReceivedNote:
        self._s.add(grn)
        await self._s.flush()
        return grn

    async def list_grns(self, branch_id: UUID, limit: int = 50) -> list[GoodsReceivedNote]:
        r = await self._s.execute(
            select(GoodsReceivedNote)
            .options(selectinload(GoodsReceivedNote.items)
                     .selectinload(GRNItem.item))
            .where(GoodsReceivedNote.branch_id == branch_id)
            .order_by(GoodsReceivedNote.received_date.desc())
            .limit(limit)
        )
        return list(r.scalars().all())

    async def get_grn(self, grn_id: UUID, branch_id: UUID) -> Optional[GoodsReceivedNote]:
        r = await self._s.execute(
            select(GoodsReceivedNote)
            .options(selectinload(GoodsReceivedNote.items)
                     .selectinload(GRNItem.item))
            .where(GoodsReceivedNote.id == grn_id,
                   GoodsReceivedNote.branch_id == branch_id)
        )
        return r.scalar_one_or_none()

    # ── Purchase Orders ───────────────────────────────────────────────────────

    async def next_po_number(self, branch_id: UUID) -> str:
        r = await self._s.execute(
            select(func.count()).select_from(PurchaseOrder)
            .where(PurchaseOrder.branch_id == branch_id)
        )
        seq = (r.scalar_one() or 0) + 1
        return f"PO-{seq:05d}"

    async def create_po(self, po: PurchaseOrder) -> PurchaseOrder:
        self._s.add(po)
        await self._s.flush()
        return po

    async def list_pos(
        self, branch_id: UUID, status: Optional[str] = None, limit: int = 50
    ) -> list[PurchaseOrder]:
        stmt = (
            select(PurchaseOrder)
            .options(selectinload(PurchaseOrder.items)
                     .selectinload(PurchaseOrderItem.item))
            .where(PurchaseOrder.branch_id == branch_id)
        )
        if status:
            stmt = stmt.where(PurchaseOrder.status == status)
        r = await self._s.execute(
            stmt.order_by(PurchaseOrder.created_at.desc()).limit(limit)
        )
        return list(r.scalars().all())

    async def get_po(self, po_id: UUID, branch_id: UUID) -> Optional[PurchaseOrder]:
        r = await self._s.execute(
            select(PurchaseOrder)
            .options(selectinload(PurchaseOrder.items)
                     .selectinload(PurchaseOrderItem.item))
            .where(PurchaseOrder.id == po_id, PurchaseOrder.branch_id == branch_id)
        )
        return r.scalar_one_or_none()

    async def save_po(self, po: PurchaseOrder) -> PurchaseOrder:
        self._s.add(po)
        await self._s.flush()
        return po

    # ── Dispersals ────────────────────────────────────────────────────────────

    async def get_fefo_batches(
        self, inventory_item_id: UUID, branch_id: UUID
    ) -> list:
        """P3-10: Return GRNItems with qty_available > 0 in FEFO order.

        First-expiry-first-out: batches with the earliest expiry_date are
        returned first.  Batches without an expiry date come last.
        Row-level locks (FOR UPDATE) prevent concurrent dispersals from
        double-consuming the same batch.
        """
        from app.db.models.inventory import GRNItem, GoodsReceivedNote
        stmt = (
            select(GRNItem)
            .join(GoodsReceivedNote, GRNItem.grn_id == GoodsReceivedNote.id)
            .where(
                GRNItem.inventory_item_id == inventory_item_id,
                GoodsReceivedNote.branch_id == branch_id,
                GRNItem.qty_available > 0,
            )
            .order_by(
                GRNItem.expiry_date.asc().nullslast(),
                GRNItem.id.asc(),
            )
            .with_for_update()
        )
        result = await self._s.execute(stmt)
        return list(result.scalars().all())

    async def create_dispersal(self, dispersal: StockDispersal) -> StockDispersal:
        self._s.add(dispersal)
        await self._s.flush()
        return dispersal

    async def list_dispersals(
        self, branch_id: UUID, appointment_id: Optional[UUID] = None, limit: int = 50
    ) -> list[StockDispersal]:
        stmt = (
            select(StockDispersal)
            .options(selectinload(StockDispersal.items)
                     .selectinload(StockDispersalItem.item))
            .where(StockDispersal.branch_id == branch_id)
        )
        if appointment_id:
            stmt = stmt.where(StockDispersal.appointment_id == appointment_id)
        r = await self._s.execute(
            stmt.order_by(StockDispersal.dispersal_date.desc()).limit(limit)
        )
        return list(r.scalars().all())

    # ── Alerts ────────────────────────────────────────────────────────────────

    async def get_expiring_grn_items(
        self, branch_id: UUID, within_days: int = 90
    ) -> list[GRNItem]:
        cutoff = datetime.date.today() + datetime.timedelta(days=within_days)
        r = await self._s.execute(
            select(GRNItem)
            .join(GoodsReceivedNote, GRNItem.grn_id == GoodsReceivedNote.id)
            .options(selectinload(GRNItem.item))
            .where(
                GoodsReceivedNote.branch_id == branch_id,
                GRNItem.expiry_date.isnot(None),
                GRNItem.expiry_date <= cutoff,
                GRNItem.expiry_date >= datetime.date.today(),
            )
            .order_by(GRNItem.expiry_date)
        )
        return list(r.scalars().all())
