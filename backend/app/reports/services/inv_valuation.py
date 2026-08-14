"""
P4-07 — Inventory valuation report.

For each InventoryItem, show current_stock × unit_cost and 30-day velocity
derived from StockMovement (negative deltas = dispersals/consumption).

Also breaks value down by GRN batch when batches exist (FEFO traceability).
"""
from __future__ import annotations

import datetime
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.inventory import (
    GRNItem,
    InventoryItem,
    MovementType,
    StockMovement,
)
from app.reports.base import BaseReport, ReportColumn, ReportResult


class InventoryValuationReport(BaseReport):
    name  = "inv_valuation"
    title = "Inventory Valuation"

    COLUMNS = [
        ReportColumn("sku",            "SKU",           "text",     False, 14),
        ReportColumn("name",           "Item",          "text",     False, 30),
        ReportColumn("current_stock",  "On hand",       "number",   True,  12),
        ReportColumn("unit_cost",      "Unit cost (₹)", "currency", False, 14),
        ReportColumn("stock_value",    "Value (₹)",     "currency", True,  16),
        ReportColumn("velocity_30d",   "30d out",       "number",   False, 12),
        ReportColumn("days_cover",     "Days cover",    "number",   False, 12),
        ReportColumn("batch_summary",  "Batches",       "text",     False, 30),
    ]

    # "as-of" date is date_to; date_from is ignored for a stock snapshot,
    # but we still accept it uniformly so the router signature is consistent.
    async def run(
        self,
        *,
        session:   AsyncSession,
        branch_id: UUID,
        date_from: date,
        date_to:   date,
        **_,
    ) -> ReportResult:

        as_of      = date_to
        thirty_ago = as_of - timedelta(days=30)

        # ── Items in this branch ────────────────────────────────────────────
        items_stmt = (
            select(InventoryItem)
            .where(
                InventoryItem.branch_id == branch_id,
                InventoryItem.is_active.is_(True),
            )
            .order_by(InventoryItem.name)
        )
        items = (await session.execute(items_stmt)).scalars().all()

        if not items:
            return ReportResult(
                title=self.title, columns=self.COLUMNS, rows=[], totals={},
                filters={"as_of": str(as_of)}, notes="No active inventory items.",
            )

        item_ids = [i.id for i in items]

        # ── 30-day outflow velocity ─────────────────────────────────────────
        vel_stmt = (
            select(
                StockMovement.inventory_item_id.label("item_id"),
                func.coalesce(func.sum(StockMovement.quantity_delta) * -1, 0).label("out_qty"),
            )
            .where(
                StockMovement.branch_id == branch_id,
                StockMovement.inventory_item_id.in_(item_ids),
                StockMovement.quantity_delta < 0,    # outflows only
                func.date(StockMovement.created_at) >= thirty_ago,
                func.date(StockMovement.created_at) <= as_of,
            )
            .group_by(StockMovement.inventory_item_id)
        )
        velocity_by_item: dict[Any, Decimal] = {
            r.item_id: Decimal(str(r.out_qty or 0))
            for r in (await session.execute(vel_stmt)).all()
        }

        # ── Batch summary per item (batches with qty_available > 0) ─────────
        batch_stmt = (
            select(
                GRNItem.inventory_item_id.label("item_id"),
                GRNItem.batch_number,
                GRNItem.expiry_date,
                GRNItem.qty_available,
            )
            .where(
                GRNItem.inventory_item_id.in_(item_ids),
                GRNItem.qty_available > 0,
            )
            .order_by(GRNItem.inventory_item_id, GRNItem.expiry_date)
        )
        batches_by_item: dict[Any, list] = {}
        for b in (await session.execute(batch_stmt)).all():
            batches_by_item.setdefault(b.item_id, []).append(b)

        # ── Build rows ──────────────────────────────────────────────────────
        rows: list[dict[str, Any]] = []
        for it in items:
            stock     = Decimal(str(it.current_stock or 0))
            unit_cost = Decimal(str(it.unit_cost     or 0))
            value     = stock * unit_cost
            vel       = velocity_by_item.get(it.id, Decimal("0"))
            daily     = float(vel) / 30 if vel else 0.0
            days_cov  = round(float(stock) / daily) if daily > 0 else None

            # Compact batch summary: "B123 (12 exp 2026-05-01), B124 (5 exp 2026-07-10)"
            batch_items = batches_by_item.get(it.id, [])
            if batch_items:
                summary = ", ".join(
                    f"{b.batch_number or '—'} ({b.qty_available} exp {b.expiry_date or 'n/a'})"
                    for b in batch_items[:3]
                )
                if len(batch_items) > 3:
                    summary += f" … +{len(batch_items) - 3} more"
            else:
                summary = "—"

            rows.append({
                "sku":           it.sku,
                "name":          it.name,
                "current_stock": stock,
                "unit_cost":     unit_cost,
                "stock_value":   value,
                "velocity_30d":  vel,
                "days_cover":    days_cov if days_cov is not None else "∞",
                "batch_summary": summary,
            })

        totals = {
            "current_stock": sum((r["current_stock"] for r in rows), Decimal("0")),
            "stock_value":   sum((r["stock_value"]   for r in rows), Decimal("0")),
        }

        return ReportResult(
            title=self.title,
            columns=self.COLUMNS,
            rows=rows,
            totals=totals,
            filters={"as_of": str(as_of)},
            notes=(
                "Value = current_stock × unit_cost. "
                "Velocity counts negative StockMovement deltas in the 30 days before as_of."
            ),
        )
