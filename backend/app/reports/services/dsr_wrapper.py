"""
DSR wrapper — proxies to app.accounting.service.get_dsr.

The accounting module returns DSR as a dict (for JSON API). This wrapper
aggregates multi-day ranges and flattens into the ReportResult format that
the export adapters understand.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.accounting.service import get_dsr
from app.reports.base import BaseReport, ReportColumn, ReportResult


class DSRReport(BaseReport):
    name  = "dsr"
    title = "Daily Sales Report"

    COLUMNS = [
        ReportColumn("business_date",  "Date",              "date",     False, 14),
        ReportColumn("cash",           "Cash (₹)",          "currency", True,  14),
        ReportColumn("card",           "Card (₹)",          "currency", True,  14),
        ReportColumn("upi",            "UPI (₹)",           "currency", True,  14),
        ReportColumn("bank_transfer",  "Bank xfer (₹)",     "currency", True,  14),
        ReportColumn("package",        "Package (₹)",       "currency", True,  14),
        ReportColumn("complimentary",  "Complimentary (₹)", "currency", True,  16),
        ReportColumn("gross",          "Gross (₹)",         "currency", True,  14),
        ReportColumn("refunds",        "Refunds (₹)",       "currency", True,  14),
        ReportColumn("net",            "Net (₹)",           "currency", True,  14),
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

        rows: list[dict[str, Any]] = []
        cur = date_from
        while cur <= date_to:
            dsr = await get_dsr(session, branch_id, cur)
            coll = dsr.get("collections", {}) or {}
            refunds = Decimal(str(dsr.get("refunds", 0) or 0))
            gross = sum((Decimal(str(v or 0)) for v in coll.values()), Decimal("0"))
            net = gross - refunds

            rows.append({
                "business_date":  cur,
                "cash":           Decimal(str(coll.get("CASH", 0) or 0)),
                "card":           Decimal(str(coll.get("CARD", 0) or 0)),
                "upi":            Decimal(str(coll.get("UPI",  0) or 0)),
                "bank_transfer":  Decimal(str(coll.get("BANK_TRANSFER", 0) or 0)),
                "package":        Decimal(str(coll.get("PACKAGE", 0) or 0)),
                "complimentary":  Decimal(str(coll.get("COMPLIMENTARY", 0) or 0)),
                "gross":          gross,
                "refunds":        refunds,
                "net":            net,
            })
            cur += timedelta(days=1)

        totals = {
            key: sum((r[key] for r in rows), Decimal("0"))
            for key in (
                "cash", "card", "upi", "bank_transfer",
                "package", "complimentary", "gross", "refunds", "net",
            )
        }

        return ReportResult(
            title=self.title,
            columns=self.COLUMNS,
            rows=rows,
            totals=totals,
            filters={"date_from": str(date_from), "date_to": str(date_to)},
            notes="Aggregated from app.accounting.service.get_dsr for each day in range.",
        )
