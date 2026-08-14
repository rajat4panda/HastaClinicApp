"""
GST Summary wrapper — proxies to app.accounting.service.get_gst_summary.

Flattens the by-HSN breakdown into ReportResult rows suitable for
GSTR-1 XLSX export. Accepts a date range but only uses the month of
date_from (GSTR-1 is a monthly filing).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.accounting.service import get_gst_summary
from app.reports.base import BaseReport, ReportColumn, ReportResult


class GSTSummaryReport(BaseReport):
    name  = "gst_summary"
    title = "GST Summary (monthly)"

    COLUMNS = [
        ReportColumn("hsn_sac",        "HSN / SAC",       "text",     False, 14),
        ReportColumn("taxable_value",  "Taxable (₹)",     "currency", True,  16),
        ReportColumn("gst_rate",       "GST %",           "percent",  False, 10),
        ReportColumn("cgst_amount",    "CGST (₹)",        "currency", True,  14),
        ReportColumn("sgst_amount",    "SGST (₹)",        "currency", True,  14),
        ReportColumn("igst_amount",    "IGST (₹)",        "currency", True,  14),
        ReportColumn("total_tax",      "Total tax (₹)",   "currency", True,  14),
        ReportColumn("invoice_value",  "Invoice (₹)",     "currency", True,  16),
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

        year  = date_from.year
        month = date_from.month
        summary = await get_gst_summary(session, branch_id, year, month)

        # accounting.service returns { by_hsn: [{hsn, taxable, cgst, sgst, igst, total_tax, rate, ...}] }
        raw_rows = summary.get("by_hsn", []) or []

        rows: list[dict[str, Any]] = []
        for r in raw_rows:
            taxable = Decimal(str(r.get("taxable_value", r.get("taxable", 0)) or 0))
            cgst    = Decimal(str(r.get("cgst_amount",  r.get("cgst",  0)) or 0))
            sgst    = Decimal(str(r.get("sgst_amount",  r.get("sgst",  0)) or 0))
            igst    = Decimal(str(r.get("igst_amount",  r.get("igst",  0)) or 0))
            total   = cgst + sgst + igst
            rate    = float(r.get("gst_rate", r.get("rate", 0)) or 0)
            rows.append({
                "hsn_sac":       r.get("hsn_sac", r.get("hsn", "—")),
                "taxable_value": taxable,
                "gst_rate":      rate,
                "cgst_amount":   cgst,
                "sgst_amount":   sgst,
                "igst_amount":   igst,
                "total_tax":     total,
                "invoice_value": taxable + total,
            })

        totals = {
            key: sum((r[key] for r in rows), Decimal("0"))
            for key in ("taxable_value", "cgst_amount", "sgst_amount",
                        "igst_amount", "total_tax", "invoice_value")
        }

        return ReportResult(
            title=self.title,
            columns=self.COLUMNS,
            rows=rows,
            totals=totals,
            filters={"year": year, "month": f"{month:02d}"},
            notes=(
                f"GSTR-1 summary for {year}-{month:02d}. "
                "Delegates to app.accounting.service.get_gst_summary."
            ),
        )
