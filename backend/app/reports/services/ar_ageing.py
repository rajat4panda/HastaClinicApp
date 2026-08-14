"""
P4-04 — Accounts Receivable ageing report.

Lists every unpaid invoice (status in DRAFT, CONFIRMED, PARTIALLY_PAID)
for the branch, bucketed by days since invoice_date.
"""
from __future__ import annotations

import datetime
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.invoice import Invoice, InvoiceStatus
from app.db.models.patient import Patient
from app.reports.base import BaseReport, ReportColumn, ReportResult


class ARAgingReport(BaseReport):
    name  = "ar_ageing"
    title = "Accounts Receivable Ageing"

    COLUMNS = [
        ReportColumn("patient_name",  "Patient",        "text",     False, 28),
        ReportColumn("invoice_number","Invoice #",      "text",     False, 18),
        ReportColumn("invoice_date",  "Invoice date",   "text",     False, 14),
        ReportColumn("total_amount",  "Total (₹)",      "currency", True,  14),
        ReportColumn("amount_paid",   "Paid (₹)",       "currency", True,  14),
        ReportColumn("balance_due",   "Balance (₹)",    "currency", True,  14),
        ReportColumn("days_overdue",  "Days overdue",   "number",   False, 12),
        ReportColumn("bucket",        "Bucket",         "text",     False, 10),
    ]

    OPEN_STATUSES = (
        InvoiceStatus.CONFIRMED,
        InvoiceStatus.PARTIALLY_PAID,
    )

    async def run(
        self,
        *,
        session:   AsyncSession,
        branch_id: UUID,
        date_from: date,
        date_to:   date,
        **_,
    ) -> ReportResult:

        stmt = (
            select(Invoice)
            .options(selectinload(Invoice.patient))
            .where(
                Invoice.branch_id == branch_id,
                Invoice.status.in_(self.OPEN_STATUSES),
                Invoice.balance_due > 0,
            )
            .order_by(Invoice.invoice_date)
        )
        result = await session.execute(stmt)
        invoices = result.scalars().all()

        today = datetime.date.today()
        rows: list[dict[str, Any]] = []

        for inv in invoices:
            inv_date = self._parse_date(inv.invoice_date)
            if inv_date is None:
                # Skip malformed dates defensively rather than crash the report
                continue
            if inv_date < date_from or inv_date > date_to:
                continue

            days_overdue = (today - inv_date).days
            bucket = self._bucket(days_overdue)

            patient = inv.patient
            patient_name = (
                f"{patient.first_name} {patient.last_name}".strip()
                if patient else "—"
            )

            rows.append({
                "patient_name":   patient_name,
                "invoice_number": inv.invoice_number,
                "invoice_date":   inv.invoice_date,
                "total_amount":   inv.total_amount or Decimal("0"),
                "amount_paid":    inv.amount_paid  or Decimal("0"),
                "balance_due":    inv.balance_due  or Decimal("0"),
                "days_overdue":   days_overdue,
                "bucket":         bucket,
            })

        totals = {
            "total_amount": sum((r["total_amount"] for r in rows), Decimal("0")),
            "amount_paid":  sum((r["amount_paid"]  for r in rows), Decimal("0")),
            "balance_due":  sum((r["balance_due"]  for r in rows), Decimal("0")),
        }

        return ReportResult(
            title=self.title,
            columns=self.COLUMNS,
            rows=rows,
            totals=totals,
            filters={"date_from": str(date_from), "date_to": str(date_to)},
            notes="Buckets count days since invoice_date. Only unpaid invoices shown.",
        )

    @staticmethod
    def _bucket(days: int) -> str:
        if days <= 30:  return "0–30"
        if days <= 60:  return "31–60"
        if days <= 90:  return "61–90"
        return "90+"

    @staticmethod
    def _parse_date(raw: str | None) -> date | None:
        """Invoice.invoice_date is stored as String(20) in the current schema.
        Accept both ISO (YYYY-MM-DD) and common dd-MMM-YYYY forms."""
        if not raw:
            return None
        for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.datetime.strptime(raw, fmt).date()
            except ValueError:
                continue
        return None
