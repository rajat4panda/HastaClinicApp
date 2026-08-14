"""PO draft service (P5-05).

Scans inventory items below their reorder level, groups by supplier,
computes a suggested order quantity per item, and creates one DRAFT
``PurchaseOrder`` per supplier per branch.

Why grouped by supplier
-----------------------
The PRD specifies "aggregates multiple SKUs per supplier into one
PO" — and operationally that's how reorders happen. A clinic with 5
items below par from two suppliers wants two POs (one to fax to each
supplier), not five.

Items without a ``supplier_contact`` get an "Unassigned" group.
Manager triages those manually — they can't be sent to a real
supplier without contact info. We surface them as DRAFT anyway so
they appear in the review queue rather than being silently dropped.

Quantity formula
----------------
  - If ``max_stock`` is set: ``max_stock - current_stock``
    (refill to capacity)
  - Else:                    ``2 * reorder_level - current_stock``
    (refill to twice the trigger; gives the manager headroom before
    the next reorder fires)

Negative results clip to zero (catches the rare case of negative
``current_stock`` from a data-fix that didn't reconcile cleanly).
Quantities are quantized to 2 decimals — same convention as the
existing inventory service.

Idempotency
-----------
Before creating a DRAFT, the service checks whether a DRAFT
auto-reorder PO already exists for the same (branch_id,
supplier_contact). If so, it skips that supplier — the manager has
not reviewed yesterday's draft yet; we don't want to add a second
duplicate to the queue. (Once the manager sends or cancels it, the
slot opens for the next sweep.)

This means the sweep is safe to run multiple times in a day. Day-N
+1's sweep only adds new SKUs to the queue if the previous day's
DRAFT was processed.

Notification
------------
After creation, the service returns a structured summary so the
caller (the Beat-scheduled task) can fan out one notification per
branch — not one per supplier per branch — to the branch manager.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.branch import Branch
from app.db.models.inventory import (
    InventoryItem,
    PurchaseOrder,
    PurchaseOrderItem,
)

logger = logging.getLogger(__name__)


# Money / quantity quantization. INR rupees with 2 decimals — matches
# the conventions in app/inventory/service.py.
_Q = Decimal("0.01")

# Marker for the ``created_via`` column on rows this service creates.
# Centralised so tests + manager UI filter on the same string.
CREATED_VIA = "auto_reorder"

# Placeholder for items whose supplier_contact is NULL. Surfaces the
# row in the manager queue but warns explicitly so the contact info
# can be added before the PO is sent.
UNASSIGNED_SUPPLIER = "(unassigned — set supplier on item)"


# ── Pure helpers (DB-free; testable in isolation) ──────────────────────────

def compute_suggested_quantity(
    current_stock: Decimal,
    reorder_level: Decimal,
    max_stock:     Optional[Decimal] = None,
) -> Decimal:
    """Suggest an order quantity for one item.

    Returns 0 (Decimal) when the item is at or above its reorder
    level — caller should not have called us in that case, but a
    defensive zero beats a misleading negative.
    """
    if reorder_level <= 0:
        # No reorder level configured — caller should have skipped.
        # Return zero so the caller's filter still surfaces a sensible
        # row if it does call us.
        return Decimal("0")

    if max_stock is not None and max_stock > 0:
        target = max_stock
    else:
        target = reorder_level * Decimal("2")

    qty = target - current_stock
    if qty < 0:
        qty = Decimal("0")
    return qty.quantize(_Q, rounding=ROUND_HALF_UP)


def group_by_supplier(
    items: list[InventoryItem],
) -> dict[str, list[InventoryItem]]:
    """Group items by supplier_contact. NULL → UNASSIGNED bucket.

    Empty / whitespace contacts coerce to UNASSIGNED so the manager
    queue surfaces them clearly rather than treating "" as a
    distinct supplier.
    """
    groups: dict[str, list[InventoryItem]] = {}
    for item in items:
        contact = (item.supplier_contact or "").strip()
        key     = contact or UNASSIGNED_SUPPLIER
        groups.setdefault(key, []).append(item)
    return groups


# ── Result types ───────────────────────────────────────────────────────────

@dataclass
class DraftedPO:
    po_id:           UUID
    po_number:       str
    supplier:        str
    item_count:      int
    total_value:     Decimal


@dataclass
class BranchSummary:
    branch_id:       UUID
    branch_name:     str
    items_below_par: int
    pos_drafted:     int
    pos_skipped:     int                  # supplier already had open DRAFT
    drafts:          list[DraftedPO] = field(default_factory=list)


# ── Service ────────────────────────────────────────────────────────────────

class POdraftService:
    """Orchestrates the daily PO-draft sweep for one branch.

    Construct per-branch with an open AsyncSession. Caller commits.
    """

    def __init__(self, session: AsyncSession):
        self._session = session

    async def draft_for_branch(self, branch_id: UUID) -> BranchSummary:
        """Run the full sweep for one branch. Returns a summary."""
        branch = await self._session.get(Branch, branch_id)
        if branch is None:
            raise ValueError(f"Branch {branch_id} not found")

        items = await self._fetch_below_par_items(branch_id)
        if not items:
            return BranchSummary(
                branch_id       = branch_id,
                branch_name     = branch.name,
                items_below_par = 0,
                pos_drafted     = 0,
                pos_skipped     = 0,
            )

        summary = BranchSummary(
            branch_id       = branch_id,
            branch_name     = branch.name,
            items_below_par = len(items),
            pos_drafted     = 0,
            pos_skipped     = 0,
        )

        for supplier, supplier_items in group_by_supplier(items).items():
            existing = await self._has_open_auto_draft(branch_id, supplier)
            if existing:
                logger.info(
                    "po_draft: skipping supplier %r at branch %s — "
                    "open auto DRAFT already exists",
                    supplier, branch_id,
                )
                summary.pos_skipped += 1
                continue

            drafted = await self._create_draft(
                branch_id = branch_id,
                supplier  = supplier,
                items     = supplier_items,
            )
            if drafted is not None:
                summary.drafts.append(drafted)
                summary.pos_drafted += 1

        return summary

    # ── Internals ─────────────────────────────────────────────────────────

    async def _fetch_below_par_items(
        self, branch_id: UUID,
    ) -> list[InventoryItem]:
        """Items where current_stock <= reorder_level AND reorder_level > 0.

        We exclude items with reorder_level=0 because that means "no
        reorder policy configured" — the operator hasn't told us when
        to refill, so silently auto-creating a PO is presumptuous.
        """
        result = await self._session.execute(
            select(InventoryItem).where(
                InventoryItem.branch_id     == branch_id,
                InventoryItem.is_active.is_(True),
                InventoryItem.reorder_level >  0,
                InventoryItem.current_stock <= InventoryItem.reorder_level,
            )
        )
        return list(result.scalars().all())

    async def _has_open_auto_draft(
        self, branch_id: UUID, supplier: str,
    ) -> bool:
        """True if there's already an auto-generated DRAFT PO open
        for this (branch, supplier) — a previous sweep's output that
        the manager hasn't acted on yet."""
        result = await self._session.execute(
            select(PurchaseOrder.id).where(
                PurchaseOrder.branch_id     == branch_id,
                PurchaseOrder.supplier_name == supplier,
                PurchaseOrder.status        == "DRAFT",
                # ``created_via`` filter is what makes this idempotency
                # check distinguish auto from manual DRAFTs.
                PurchaseOrder.created_via   == CREATED_VIA,
            ).limit(1)
        )
        return result.scalars().first() is not None

    async def _create_draft(
        self,
        *,
        branch_id: UUID,
        supplier:  str,
        items:     list[InventoryItem],
    ) -> Optional[DraftedPO]:
        """Create one DRAFT PO with one line per item.

        Returns None if no items had a positive suggested quantity —
        shouldn't normally happen since callers pre-filter to
        below-par, but defensive against a future caller.
        """
        po_number = await self._next_po_number(branch_id)

        line_items: list[PurchaseOrderItem] = []
        total = Decimal("0")
        for item in items:
            qty = compute_suggested_quantity(
                current_stock = Decimal(str(item.current_stock or 0)),
                reorder_level = Decimal(str(item.reorder_level or 0)),
                max_stock     = (
                    Decimal(str(item.max_stock))
                    if item.max_stock is not None else None
                ),
            )
            if qty <= 0:
                continue

            unit_cost = (
                Decimal(str(item.unit_cost))
                if item.unit_cost is not None else Decimal("0")
            )
            line_total = (qty * unit_cost).quantize(_Q, rounding=ROUND_HALF_UP)
            total += line_total

            line_items.append(PurchaseOrderItem(
                inventory_item_id = item.id,
                quantity_ordered  = qty,
                unit_cost         = unit_cost,
                total_cost        = line_total,
                notes             = "auto-drafted from reorder sweep",
            ))

        if not line_items:
            return None

        po = PurchaseOrder(
            branch_id        = branch_id,
            created_by_id    = None,                     # system-generated
            po_number        = po_number,
            supplier_name    = supplier,
            supplier_contact = supplier if supplier != UNASSIGNED_SUPPLIER else None,
            status           = "DRAFT",
            total_value      = total.quantize(_Q, rounding=ROUND_HALF_UP),
            notes            = (
                f"Auto-drafted by reorder sweep for {len(line_items)} "
                f"item(s) below par. Review and adjust before sending."
            ),
            created_via      = CREATED_VIA,
        )
        po.items = line_items
        self._session.add(po)
        await self._session.flush()      # populate po.id

        return DraftedPO(
            po_id        = po.id,
            po_number    = po.po_number,
            supplier     = supplier,
            item_count   = len(line_items),
            total_value  = po.total_value,
        )

    async def _next_po_number(self, branch_id: UUID) -> str:
        """Mirror the existing repo's PO-numbering convention.

        We re-implement here rather than calling the InventoryRepository
        because the repo expects to be constructed with a session and
        carries unrelated state. A simple count-and-format keeps this
        service standalone-testable.
        """
        from sqlalchemy import func
        result = await self._session.execute(
            select(func.count())
            .select_from(PurchaseOrder)
            .where(PurchaseOrder.branch_id == branch_id)
        )
        seq = int(result.scalar() or 0) + 1
        return f"PO-{seq:05d}"
