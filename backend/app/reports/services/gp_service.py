"""
P4-06 — Gross Profit by Service report.

Revenue: InvoiceItem.total_amount where item_type == SERVICE, grouped by
         description (service name).
COGS:    StockDispersalItem.quantity × GRNItem.unit_cost for every dispersal
         linked to an appointment that matches the invoice's appointment_id.
         P3-10 guarantees every dispersal item carries grn_item_id.

Falls back to StockDispersalItem.unit_cost when grn_item_id is NULL
(legacy records before FEFO migration).

Rows sorted by gross_profit ascending so loss-making services surface first.
"""
from __future__ import annotations

import datetime
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.inventory import (
    GRNItem,
    StockDispersal,
    StockDispersalItem,
)
from app.db.models.invoice import (
    Invoice,
    InvoiceItem,
    InvoiceItemType,
    InvoiceStatus,
)
from app.reports.base import BaseReport, ReportColumn, ReportResult


class GPServiceReport(BaseReport):
    name  = "gp_service"
    title = "Gross Profit by Service"

    COLUMNS = [
        ReportColumn("description",   "Service",      "text",     False, 32),
        ReportColumn("qty_sold",      "Qty sold",     "number",   True,  10),
        ReportColumn("revenue",       "Revenue (₹)",  "currency", True,  16),
        ReportColumn("cogs",          "COGS (₹)",     "currency", True,  16),
        ReportColumn("gross_profit",  "GP (₹)",       "currency", True,  16),
        ReportColumn("gp_pct",        "GP %",         "percent",  False, 10),
    ]

    # Invoices that should count toward revenue
    COUNTED = (InvoiceStatus.CONFIRMED, InvoiceStatus.PARTIALLY_PAID, InvoiceStatus.PAID)

    async def run(
        self,
        *,
        session:   AsyncSession,
        branch_id: UUID,
        date_from: date,
        date_to:   date,
        **_,
    ) -> ReportResult:

        # ── Revenue per service ──────────────────────────────────────────────
        rev_stmt = (
            select(
                InvoiceItem.description.label("description"),
                func.coalesce(func.sum(InvoiceItem.quantity),     0).label("qty_sold"),
                func.coalesce(func.sum(InvoiceItem.total_amount), 0).label("revenue"),
                # collect appointment_ids so we can map them to dispersals
                func.array_agg(InvoiceItem.appointment_id).label("appointment_ids"),
            )
            .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
            .where(
                Invoice.branch_id == branch_id,
                Invoice.status.in_(self.COUNTED),
                InvoiceItem.item_type == InvoiceItemType.SERVICE,
                # invoice_date is stored as String(20); use finalized_at where set,
                # falling back to textual compare. For P4 initial release, filter
                # on finalized_at which is a proper timestamp.
                Invoice.finalized_at.is_not(None),
                func.date(Invoice.finalized_at) >= date_from,
                func.date(Invoice.finalized_at) <= date_to,
            )
            .group_by(InvoiceItem.description)
        )
        rev_rows = (await session.execute(rev_stmt)).all()

        # Flatten appointment_ids per service description
        service_to_appts: dict[str, set] = {}
        rev_by_service: dict[str, dict[str, Any]] = {}
        for r in rev_rows:
            description = r.description
            rev_by_service[description] = {
                "qty_sold": Decimal(str(r.qty_sold or 0)),
                "revenue":  Decimal(str(r.revenue  or 0)),
            }
            service_to_appts[description] = {
                a for a in (r.appointment_ids or []) if a is not None
            }

        # ── COGS per appointment (batch-level unit_cost) ─────────────────────
        # Get the union of all appointment_ids we care about
        all_appts = set()
        for s in service_to_appts.values():
            all_appts.update(s)

        cogs_by_appt: dict[Any, Decimal] = {}
        if all_appts:
            # Prefer batch unit_cost (FEFO); fall back to dispersal line unit_cost
            cogs_stmt = (
                select(
                    StockDispersal.appointment_id.label("appointment_id"),
                    func.sum(
                        StockDispersalItem.quantity
                        * func.coalesce(GRNItem.unit_cost, StockDispersalItem.unit_cost, 0)
                    ).label("cogs"),
                )
                .join(StockDispersalItem, StockDispersalItem.dispersal_id == StockDispersal.id)
                .outerjoin(GRNItem, GRNItem.id == StockDispersalItem.grn_item_id)
                .where(
                    StockDispersal.branch_id == branch_id,
                    StockDispersal.appointment_id.in_(list(all_appts)),
                )
                .group_by(StockDispersal.appointment_id)
            )
            cogs_rows = (await session.execute(cogs_stmt)).all()
            cogs_by_appt = {
                r.appointment_id: Decimal(str(r.cogs or 0)) for r in cogs_rows
            }

        # ── Assemble final rows ─────────────────────────────────────────────
        rows: list[dict[str, Any]] = []
        for desc, bucket in rev_by_service.items():
            appt_ids = service_to_appts.get(desc, set())
            cogs = sum((cogs_by_appt.get(a, Decimal("0")) for a in appt_ids), Decimal("0"))
            revenue = bucket["revenue"]
            gp      = revenue - cogs
            gp_pct  = float(gp / revenue * 100) if revenue > 0 else 0.0
            rows.append({
                "description":  desc,
                "qty_sold":     bucket["qty_sold"],
                "revenue":      revenue,
                "cogs":         cogs,
                "gross_profit": gp,
                "gp_pct":       gp_pct,
            })

        rows.sort(key=lambda r: r["gross_profit"])

        totals = {
            "qty_sold":     sum((r["qty_sold"]     for r in rows), Decimal("0")),
            "revenue":      sum((r["revenue"]      for r in rows), Decimal("0")),
            "cogs":         sum((r["cogs"]         for r in rows), Decimal("0")),
            "gross_profit": sum((r["gross_profit"] for r in rows), Decimal("0")),
        }

        return ReportResult(
            title=self.title,
            columns=self.COLUMNS,
            rows=rows,
            totals=totals,
            filters={"date_from": str(date_from), "date_to": str(date_to)},
            notes=(
                "COGS uses batch unit_cost (FEFO) when available, falling back to "
                "StockDispersalItem.unit_cost for legacy records. Loss-making "
                "services are listed first."
            ),
        )
