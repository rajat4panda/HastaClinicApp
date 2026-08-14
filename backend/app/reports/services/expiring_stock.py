"""
P4-08 — Expiring stock report.

Every GRN batch with qty_available > 0 expiring within 90 days of date_from,
bucketed (0–30 / 31–60 / 61–90). Suggests PO qty = max(0, reorder_level − on_hand).
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.inventory import GRNItem, InventoryItem
from app.reports.base import BaseReport, ReportColumn, ReportResult


class ExpiringStockReport(BaseReport):
    name  = "expiring_stock"
    title = "Expiring Stock"

    COLUMNS = [
        ReportColumn("name",              "Item",             "text",   False, 30),
        ReportColumn("sku",               "SKU",              "text",   False, 14),
        ReportColumn("batch_number",      "Batch",            "text",   False, 16),
        ReportColumn("expiry_date",       "Expiry",           "date",   False, 14),
        ReportColumn("days_to_expiry",    "Days left",        "number", False, 10),
        ReportColumn("bucket",            "Bucket",           "text",   False, 10),
        ReportColumn("qty_available",     "On hand",          "number", True,  12),
        ReportColumn("reorder_level",     "Reorder level",    "number", False, 14),
        ReportColumn("suggested_po_qty",  "Suggested PO",     "number", False, 14),
    ]

    async def run(
        self,
        *,
        session:   AsyncSession,
        branch_id: UUID,
        date_from: date,
        date_to:   date,
        **_,
    ) -> ReportResult:

        as_of   = date_from
        horizon = as_of + timedelta(days=90)

        stmt = (
            select(GRNItem, InventoryItem)
            .join(InventoryItem, InventoryItem.id == GRNItem.inventory_item_id)
            .where(
                InventoryItem.branch_id == branch_id,
                GRNItem.qty_available   > 0,
                GRNItem.expiry_date.is_not(None),
                GRNItem.expiry_date    >= as_of,
                GRNItem.expiry_date    <= horizon,
            )
            .order_by(GRNItem.expiry_date)
        )
        result = await session.execute(stmt)

        rows: list[dict[str, Any]] = []
        for grn_item, inv_item in result.all():
            days = (grn_item.expiry_date - as_of).days
            bucket = "0–30" if days <= 30 else ("31–60" if days <= 60 else "61–90")
            reorder_level = Decimal(str(inv_item.reorder_level or 0))
            on_hand       = Decimal(str(inv_item.current_stock or 0))
            suggested     = max(Decimal("0"), reorder_level - on_hand)

            rows.append({
                "name":             inv_item.name,
                "sku":              inv_item.sku,
                "batch_number":     grn_item.batch_number or "—",
                "expiry_date":      grn_item.expiry_date,
                "days_to_expiry":   days,
                "bucket":           bucket,
                "qty_available":    grn_item.qty_available,
                "reorder_level":    reorder_level,
                "suggested_po_qty": suggested,
            })

        totals = {
            "qty_available": sum(
                (Decimal(str(r["qty_available"])) for r in rows), Decimal("0")
            ),
        }

        return ReportResult(
            title=self.title,
            columns=self.COLUMNS,
            rows=rows,
            totals=totals,
            filters={"as_of": str(as_of), "horizon_days": "90"},
            notes=(
                "Batches expiring within 90 days of as_of. Suggested PO qty = "
                "max(0, reorder_level − on_hand)."
            ),
        )
