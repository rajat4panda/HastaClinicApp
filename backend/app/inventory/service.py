"""
InventoryService — Step 11 business logic.

Key invariants enforced here (never in the repo):
  1. Stock can never go negative (checked before dispersal)
  2. Every stock change appends to StockMovement ledger
  3. GRN updates both current_stock and unit_cost (weighted avg)
"""
from __future__ import annotations

import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.inventory import (
    GoodsReceivedNote, GRNItem, InventoryCategory, InventoryItem,
    MovementType, PurchaseOrder, PurchaseOrderItem,
    StockDispersal, StockDispersalItem,
)
from app.inventory.repository import InventoryRepository
from app.inventory.schemas import (
    CategoryCreate, CategoryResponse,
    DispersalCreate, DispersalItemResponse, DispersalResponse,
    ExpiryAlertResponse, GRNCreate, GRNItemResponse, GRNResponse,
    ItemCreate, ItemResponse, ItemUpdate,
    MovementResponse, POCreate, POItemResponse, POResponse, POStatusUpdate,
    ReorderAlertResponse, StocktakeRequest, StocktakeResponse, StocktakeResultItem,
)

Q = Decimal("0.01")
D = lambda v: Decimal(str(v)).quantize(Q, rounding=ROUND_HALF_UP)


def _item_resp(item: InventoryItem) -> ItemResponse:
    cat = item.category if hasattr(item, "category") and item.category else None
    current = D(item.current_stock)
    reorder = D(item.reorder_level or 0)
    return ItemResponse(
        id=item.id, branch_id=item.branch_id,
        name=item.name, sku=item.sku,
        barcode=item.barcode,
        unit=item.unit,
        category_id=item.category_id,
        category_name=cat.name if cat else None,
        reorder_level=reorder,
        max_stock=D(item.max_stock) if item.max_stock else None,
        current_stock=current,
        unit_cost=D(item.unit_cost) if item.unit_cost else None,
        supplier_contact=item.supplier_contact,
        is_active=item.is_active,
        notes=item.notes,
        is_low_stock=current <= reorder and reorder > 0,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


class InventoryService:
    def __init__(self, session: AsyncSession) -> None:
        self._repo = InventoryRepository(session)
        self._s    = session

    # ── Categories ────────────────────────────────────────────────────────────

    async def list_categories(self, branch_id: UUID) -> list[CategoryResponse]:
        cats = await self._repo.list_categories(branch_id)
        return [CategoryResponse(id=c.id, branch_id=c.branch_id,
                                 name=c.name, description=c.description) for c in cats]

    async def create_category(self, branch_id: UUID, data: CategoryCreate) -> CategoryResponse:
        cat = await self._repo.create_category(branch_id, data.name, data.description)
        await self._s.commit()
        return CategoryResponse(id=cat.id, branch_id=cat.branch_id,
                                name=cat.name, description=cat.description)

    # ── Items ─────────────────────────────────────────────────────────────────

    async def list_items(
        self, branch_id: UUID, active_only: bool = True,
        category_id: Optional[int] = None, search: Optional[str] = None,
        low_stock_only: bool = False,
    ) -> list[ItemResponse]:
        items = await self._repo.list_items(branch_id, active_only, category_id, search, low_stock_only)
        return [_item_resp(i) for i in items]

    async def get_item(self, item_id: UUID, branch_id: UUID) -> ItemResponse:
        item = await self._repo.get_item(item_id, branch_id)
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")
        return _item_resp(item)

    async def create_item(self, branch_id: UUID, data: ItemCreate) -> ItemResponse:
        item = InventoryItem(
            branch_id=branch_id,
            name=data.name.strip(),
            sku=data.sku.strip().upper(),
            barcode=data.barcode,
            unit=data.unit,
            category_id=data.category_id,
            reorder_level=data.reorder_level,
            max_stock=data.max_stock,
            unit_cost=data.unit_cost,
            supplier_contact=data.supplier_contact,
            is_active=data.is_active,
            notes=data.notes,
        )
        created = await self._repo.create_item(item)
        await self._s.commit()
        return _item_resp(created)

    async def update_item(self, item_id: UUID, branch_id: UUID, data: ItemUpdate) -> ItemResponse:
        item = await self._repo.get_item(item_id, branch_id)
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")
        for field, value in data.model_dump(exclude_none=True).items():
            setattr(item, field, value)
        await self._repo.save_item(item)
        await self._s.commit()
        return _item_resp(item)

    # ── GRN — receive stock ───────────────────────────────────────────────────

    async def create_grn(self, branch_id: UUID, data: GRNCreate, user_id: UUID) -> GRNResponse:
        grn_number = await self._repo.next_grn_number(branch_id)

        grn = GoodsReceivedNote(
            branch_id=branch_id,
            created_by_id=user_id,
            grn_number=grn_number,
            supplier_name=data.supplier_name.strip(),
            supplier_invoice_no=data.supplier_invoice_no,
            received_date=data.received_date,
            notes=data.notes,
        )
        created_grn = await self._repo.create_grn(grn)

        total_value = Decimal("0")
        grn_items_resp = []

        for li in data.items:
            # Lock item for stock update
            item = await self._repo.get_item_for_update(li.inventory_item_id, branch_id)
            if not item:
                raise HTTPException(
                    status_code=404,
                    detail=f"Inventory item {li.inventory_item_id} not found",
                )

            qty    = D(li.quantity_received)
            cost   = D(li.unit_cost)
            t_cost = (qty * cost).quantize(Q)
            total_value += t_cost

            grn_item = GRNItem(
                grn_id=created_grn.id,
                inventory_item_id=item.id,
                quantity_received=qty,
                unit_cost=cost,
                total_cost=t_cost,
                batch_number=li.batch_number,
                expiry_date=li.expiry_date,
                qty_available=qty,      # P3-09: initialise FEFO counter
            )
            self._s.add(grn_item)

            # Update stock — weighted average cost
            old_stock = D(item.current_stock)
            old_cost  = D(item.unit_cost or 0)
            new_stock = old_stock + qty
            if new_stock > 0:
                item.unit_cost = ((old_stock * old_cost + qty * cost) / new_stock).quantize(Q)
            item.current_stock = new_stock
            await self._repo.save_item(item)

            # Ledger entry
            await self._repo.append_movement(
                branch_id=branch_id,
                item_id=item.id,
                mv_type=MovementType.GRN,
                delta=qty,
                stock_after=new_stock,
                reference_id=created_grn.id,
                ref_type="GRN",
                notes=f"GRN {grn_number} — {data.supplier_name}",
            )

            grn_items_resp.append(GRNItemResponse(
                id=grn_item.id,
                inventory_item_id=item.id,
                item_name=item.name,
                item_sku=item.sku,
                quantity_received=qty,
                unit_cost=cost,
                total_cost=t_cost,
                batch_number=li.batch_number,
                expiry_date=li.expiry_date,
            ))

        created_grn.total_value = total_value
        await self._s.flush()
        await self._s.commit()

        return GRNResponse(
            id=created_grn.id, branch_id=branch_id,
            grn_number=grn_number,
            supplier_name=data.supplier_name,
            supplier_invoice_no=data.supplier_invoice_no,
            received_date=data.received_date,
            total_value=total_value,
            notes=data.notes,
            items=grn_items_resp,
            created_at=created_grn.created_at,
            updated_at=created_grn.updated_at,
        )

    async def list_grns(self, branch_id: UUID) -> list[GRNResponse]:
        grns = await self._repo.list_grns(branch_id)
        return [self._grn_resp(g) for g in grns]

    # ── Purchase Orders ───────────────────────────────────────────────────────

    async def create_po(self, branch_id: UUID, data: POCreate, user_id: UUID) -> POResponse:
        po_number = await self._repo.next_po_number(branch_id)
        total = sum(D(li.quantity_ordered) * D(li.unit_cost) for li in data.items)

        po = PurchaseOrder(
            branch_id=branch_id,
            created_by_id=user_id,
            po_number=po_number,
            supplier_name=data.supplier_name.strip(),
            supplier_contact=data.supplier_contact,
            expected_date=data.expected_date,
            status="DRAFT",
            total_value=total,
            notes=data.notes,
        )
        po.items = [
            PurchaseOrderItem(
                inventory_item_id=li.inventory_item_id,
                quantity_ordered=D(li.quantity_ordered),
                unit_cost=D(li.unit_cost),
                total_cost=(D(li.quantity_ordered) * D(li.unit_cost)).quantize(Q),
                notes=li.notes,
            )
            for li in data.items
        ]
        created = await self._repo.create_po(po)
        await self._s.commit()
        return await self._po_resp_full(created, branch_id)

    async def list_pos(self, branch_id: UUID, status: Optional[str] = None) -> list[POResponse]:
        pos = await self._repo.list_pos(branch_id, status)
        return [self._po_resp(p) for p in pos]

    async def update_po_status(
        self, po_id: UUID, branch_id: UUID, data: POStatusUpdate
    ) -> POResponse:
        valid = {"DRAFT", "SENT", "RECEIVED", "CANCELLED"}
        if data.status not in valid:
            raise HTTPException(status_code=422, detail=f"status must be one of {valid}")
        po = await self._repo.get_po(po_id, branch_id)
        if not po:
            raise HTTPException(status_code=404, detail="PO not found")
        po.status = data.status
        await self._repo.save_po(po)
        await self._s.commit()
        return self._po_resp(po)

    # ── Stock dispersal ───────────────────────────────────────────────────────

    async def create_dispersal(
        self, branch_id: UUID, data: DispersalCreate, user_id: UUID
    ) -> DispersalResponse:
        dispersal = StockDispersal(
            branch_id=branch_id,
            appointment_id=data.appointment_id,
            dispersed_by_id=user_id,
            dispersal_date=data.dispersal_date,
            notes=data.notes,
        )
        self._s.add(dispersal)
        await self._s.flush()

        items_resp = []
        for li in data.items:
            item = await self._repo.get_item_for_update(li.inventory_item_id, branch_id)
            if not item:
                raise HTTPException(
                    status_code=404,
                    detail=f"Item {li.inventory_item_id} not found",
                )

            qty_needed = D(li.quantity)
            current    = D(item.current_stock)
            if current < qty_needed:
                raise HTTPException(
                    status_code=409,
                    detail=f"Insufficient stock for '{item.name}'. Available: {current} {item.unit}",
                )

            # P3-10: FEFO — consume from earliest-expiring batches first
            fefo_batches = await self._repo.get_fefo_batches(item.id, branch_id)
            qty_remaining = qty_needed

            for batch in fefo_batches:
                if qty_remaining <= 0:
                    break

                take = min(D(batch.qty_available), qty_remaining)
                batch.qty_available = D(batch.qty_available) - take

                d_item = StockDispersalItem(
                    dispersal_id      = dispersal.id,
                    inventory_item_id = item.id,
                    quantity          = take,
                    unit_cost         = D(batch.unit_cost) if batch.unit_cost else D(item.unit_cost) if item.unit_cost else None,
                    grn_item_id       = batch.id,
                )
                self._s.add(d_item)

                items_resp.append(DispersalItemResponse(
                    id                = 0,          # flushed below
                    inventory_item_id = item.id,
                    item_name         = item.name,
                    quantity          = take,
                    unit_cost         = d_item.unit_cost,
                    grn_item_id       = batch.id,
                    batch_number      = batch.batch_number,
                    expiry_date       = batch.expiry_date,
                ))

                qty_remaining -= take

            # If no batch data exists fall back to plain deduction
            if qty_remaining > 0 and not fefo_batches:
                d_item = StockDispersalItem(
                    dispersal_id      = dispersal.id,
                    inventory_item_id = item.id,
                    quantity          = qty_needed,
                    unit_cost         = D(item.unit_cost) if item.unit_cost else None,
                )
                self._s.add(d_item)
                items_resp.append(DispersalItemResponse(
                    id=0, inventory_item_id=item.id,
                    item_name=item.name, quantity=qty_needed,
                    unit_cost=d_item.unit_cost,
                ))
                qty_remaining = D("0")

            new_stock = current - qty_needed
            item.current_stock = new_stock
            await self._repo.save_item(item)

            await self._repo.append_movement(
                branch_id   = branch_id,
                item_id     = item.id,
                mv_type     = MovementType.DISPERSAL,
                delta       = -qty_needed,
                stock_after = new_stock,
                reference_id  = dispersal.id,
                ref_type      = "DISPERSAL",
                notes         = data.notes,
            )

        await self._s.commit()
        return DispersalResponse(
            id             = dispersal.id,
            branch_id      = branch_id,
            appointment_id = data.appointment_id,
            dispersal_date = data.dispersal_date,
            notes          = data.notes,
            items          = items_resp,
            created_at     = dispersal.created_at,
            updated_at     = dispersal.updated_at,
        )

    async def list_dispersals(
        self, branch_id: UUID, appointment_id: Optional[UUID] = None
    ) -> list[DispersalResponse]:
        rows = await self._repo.list_dispersals(branch_id, appointment_id)
        return [self._dispersal_resp(d) for d in rows]

    # ── Auto kit dispersal (S19 / P5-04b) ─────────────────────────────────────
    async def disperse_kit(
        self,
        *,
        branch_id:       UUID,
        appointment_id:  UUID,
        line_items:      list[tuple[UUID, Decimal]],
        dispersed_by_id: Optional[UUID] = None,
        notes:           Optional[str] = None,
    ) -> dict:
        """FEFO-deduct a treatment kit for a completed appointment.

        Unlike :meth:`create_dispersal` this is built for the automated
        post-completion path, so it differs in two deliberate ways:

        * **Never raises on stock.** Insufficient or missing stock must not
          block the completion fan-out. Whatever is available is deducted; the
          rest is reported as a shortfall (logged by the caller for the
          inventory team to reconcile).
        * **Does not commit.** It flushes within the caller's transaction so
          the dispersal is atomic with the four followup touches.

        The created ``StockDispersal`` is tagged ``source='AUTO_KIT'`` and
        linked to the appointment — which is also the idempotency key the
        caller checks before calling us.

        Returns ``{"dispersal_id", "dispersed": [...], "shortfalls": [...]}``.
        """
        dispersal = StockDispersal(
            branch_id       = branch_id,
            appointment_id  = appointment_id,
            dispersed_by_id = dispersed_by_id,
            dispersal_date  = datetime.date.today(),
            source          = "AUTO_KIT",
            notes           = notes or "Auto-deducted treatment kit on completion",
        )
        self._s.add(dispersal)
        await self._s.flush()

        dispersed:  list[dict] = []
        shortfalls: list[dict] = []

        for item_id, qty in line_items:
            requested = D(qty)
            if requested <= 0:
                continue

            item = await self._repo.get_item_for_update(item_id, branch_id)
            if not item:
                # Item not found in this branch (foreign-branch kit row or
                # deleted item). Record and skip — never touch other stock.
                shortfalls.append({
                    "inventory_item_id": item_id, "requested": requested,
                    "dispersed": D(0), "reason": "item_not_found_in_branch",
                })
                continue

            available = D(item.current_stock)
            take      = min(available, requested) if available > 0 else D(0)

            if take > 0:
                # FEFO consume across batches, mirroring create_dispersal.
                fefo_batches  = await self._repo.get_fefo_batches(item.id, branch_id)
                qty_remaining = take
                for batch in fefo_batches:
                    if qty_remaining <= 0:
                        break
                    chunk = min(D(batch.qty_available), qty_remaining)
                    if chunk <= 0:
                        continue
                    batch.qty_available = D(batch.qty_available) - chunk
                    self._s.add(StockDispersalItem(
                        dispersal_id      = dispersal.id,
                        inventory_item_id = item.id,
                        quantity          = chunk,
                        unit_cost         = D(batch.unit_cost) if batch.unit_cost
                                            else (D(item.unit_cost) if item.unit_cost else None),
                        grn_item_id       = batch.id,
                    ))
                    qty_remaining -= chunk

                # No batch data (or batches didn't cover it): plain deduction
                # for the untracked remainder.
                if qty_remaining > 0:
                    self._s.add(StockDispersalItem(
                        dispersal_id      = dispersal.id,
                        inventory_item_id = item.id,
                        quantity          = qty_remaining,
                        unit_cost         = D(item.unit_cost) if item.unit_cost else None,
                    ))

                new_stock = available - take
                item.current_stock = new_stock
                await self._repo.save_item(item)
                await self._repo.append_movement(
                    branch_id    = branch_id,
                    item_id      = item.id,
                    mv_type      = MovementType.DISPERSAL,
                    delta        = -take,
                    stock_after  = new_stock,
                    reference_id = dispersal.id,
                    ref_type     = "AUTO_KIT",
                    notes        = f"Auto kit · appt {appointment_id}",
                )

            dispersed.append({
                "inventory_item_id": item.id, "requested": requested, "dispersed": take,
            })
            if take < requested:
                shortfalls.append({
                    "inventory_item_id": item.id, "requested": requested,
                    "dispersed": take, "reason": "insufficient_stock",
                })

        await self._s.flush()
        return {
            "dispersal_id": dispersal.id,
            "dispersed":    dispersed,
            "shortfalls":   shortfalls,
        }

    # ── Stocktake ─────────────────────────────────────────────────────────────

    async def conduct_stocktake(
        self, branch_id: UUID, data: StocktakeRequest, user_id: UUID
    ) -> StocktakeResponse:
        now     = datetime.datetime.utcnow()
        results = []

        for entry in data.items:
            item = await self._repo.get_item_for_update(entry.inventory_item_id, branch_id)
            if not item:
                continue

            prev      = D(item.current_stock)
            actual    = D(entry.actual_qty)
            variance  = actual - prev

            if variance != 0:
                item.current_stock = actual
                await self._repo.save_item(item)
                await self._repo.append_movement(
                    branch_id=branch_id,
                    item_id=item.id,
                    mv_type=MovementType.ADJUSTMENT,
                    delta=variance,
                    stock_after=actual,
                    notes=entry.notes or "Stocktake adjustment",
                )

            results.append(StocktakeResultItem(
                inventory_item_id=item.id,
                item_name=item.name,
                previous_qty=prev,
                actual_qty=actual,
                variance=variance,
            ))

        await self._s.commit()
        return StocktakeResponse(branch_id=branch_id, conducted_at=now, results=results)

    # ── Movement history ──────────────────────────────────────────────────────

    async def list_movements(
        self, branch_id: UUID, item_id: Optional[UUID] = None
    ) -> list[MovementResponse]:
        movs = await self._repo.list_movements(branch_id, item_id)
        return [
            MovementResponse(
                id=m.id,
                created_at=m.created_at,
                inventory_item_id=m.inventory_item_id,
                item_name=m.item.name if m.item else "—",
                movement_type=m.movement_type.value if hasattr(m.movement_type, "value") else str(m.movement_type),
                quantity_delta=D(m.quantity_delta),
                stock_after=D(m.stock_after),
                reference_type=m.reference_type,
                notes=m.notes,
            )
            for m in movs
        ]

    # ── Alerts ────────────────────────────────────────────────────────────────

    async def get_reorder_alerts(self, branch_id: UUID) -> list[ReorderAlertResponse]:
        items = await self._repo.list_items(branch_id, low_stock_only=True)
        return [
            ReorderAlertResponse(
                inventory_item_id=i.id,
                item_name=i.name,
                sku=i.sku,
                unit=i.unit,
                current_stock=D(i.current_stock),
                reorder_level=D(i.reorder_level or 0),
                supplier_contact=i.supplier_contact,
                deficit=(D(i.reorder_level or 0) - D(i.current_stock)).quantize(Q),
            )
            for i in items
            if D(i.reorder_level or 0) > 0
        ]

    async def get_expiry_alerts(
        self, branch_id: UUID, within_days: int = 90
    ) -> list[ExpiryAlertResponse]:
        today = datetime.date.today()
        items = await self._repo.get_expiring_grn_items(branch_id, within_days)
        return [
            ExpiryAlertResponse(
                grn_item_id=gi.id,
                inventory_item_id=gi.inventory_item_id,
                item_name=gi.item.name if gi.item else "—",
                batch_number=gi.batch_number,
                expiry_date=gi.expiry_date,
                quantity=D(gi.quantity_received),
                days_to_expiry=(gi.expiry_date - today).days,
            )
            for gi in items
        ]

    # ── Serialisation helpers ─────────────────────────────────────────────────

    def _grn_resp(self, grn: GoodsReceivedNote) -> GRNResponse:
        items = []
        for gi in (grn.items or []):
            items.append(GRNItemResponse(
                id=gi.id,
                inventory_item_id=gi.inventory_item_id,
                item_name=gi.item.name if gi.item else "—",
                item_sku=gi.item.sku  if gi.item else "—",
                quantity_received=D(gi.quantity_received),
                unit_cost=D(gi.unit_cost),
                total_cost=D(gi.total_cost),
                batch_number=gi.batch_number,
                expiry_date=gi.expiry_date,
            ))
        return GRNResponse(
            id=grn.id, branch_id=grn.branch_id,
            grn_number=grn.grn_number,
            supplier_name=grn.supplier_name,
            supplier_invoice_no=grn.supplier_invoice_no,
            received_date=grn.received_date,
            total_value=D(grn.total_value or 0),
            notes=grn.notes,
            items=items,
            created_at=grn.created_at,
            updated_at=grn.updated_at,
        )

    def _po_resp(self, po: PurchaseOrder) -> POResponse:
        items = [
            POItemResponse(
                id=pi.id,
                inventory_item_id=pi.inventory_item_id,
                item_name=pi.item.name if pi.item else "—",
                item_sku=pi.item.sku  if pi.item else "—",
                quantity_ordered=D(pi.quantity_ordered),
                unit_cost=D(pi.unit_cost),
                total_cost=D(pi.total_cost),
                notes=pi.notes,
            )
            for pi in (po.items or [])
        ]
        return POResponse(
            id=po.id, branch_id=po.branch_id,
            po_number=po.po_number,
            supplier_name=po.supplier_name,
            supplier_contact=po.supplier_contact,
            expected_date=po.expected_date,
            status=po.status,
            total_value=D(po.total_value or 0),
            notes=po.notes,
            grn_id=po.grn_id,
            items=items,
            created_at=po.created_at,
            updated_at=po.updated_at,
        )

    async def _po_resp_full(self, po: PurchaseOrder, branch_id: UUID) -> POResponse:
        full = await self._repo.get_po(po.id, branch_id)
        return self._po_resp(full or po)

    def _dispersal_resp(self, d: StockDispersal) -> DispersalResponse:
        items = [
            DispersalItemResponse(
                id=di.id,
                inventory_item_id=di.inventory_item_id,
                item_name=di.item.name if di.item else "—",
                quantity=D(di.quantity),
                unit_cost=D(di.unit_cost) if di.unit_cost else None,
            )
            for di in (d.items or [])
        ]
        return DispersalResponse(
            id=d.id, branch_id=d.branch_id,
            appointment_id=d.appointment_id,
            dispersal_date=d.dispersal_date,
            notes=d.notes,
            items=items,
            created_at=d.created_at,
            updated_at=d.updated_at,
        )
