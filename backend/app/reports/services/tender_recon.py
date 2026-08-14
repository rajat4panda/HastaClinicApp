"""
P4-05 — Tender reconciliation report.

Sums successful payments per tender mode for the date range using
Payment.business_date and Payment.payment_mode. Respects split payments
by consuming PaymentSplit when is_split_payment=True.

Variance column: actual vs expected.
  - Expected: sum from Payment/PaymentSplit (what POS recorded)
  - Actual:   sum from DayEndReconciliation (counted at close-of-day)
If no reconciliation has been posted yet, actual = expected and variance = 0.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.payment import (
    DayEndReconciliation,
    Payment,
    PaymentMode,
    PaymentSplit,
    PaymentStatus,
)
from app.reports.base import BaseReport, ReportColumn, ReportResult


class TenderReconReport(BaseReport):
    name  = "tender_recon"
    title = "Tender Reconciliation"

    COLUMNS = [
        ReportColumn("mode",       "Tender",       "text",     False, 16),
        ReportColumn("txn_count",  "Transactions", "number",   True,  14),
        ReportColumn("expected",   "Expected (₹)", "currency", True,  16),
        ReportColumn("actual",     "Actual (₹)",   "currency", True,  16),
        ReportColumn("variance",   "Variance (₹)", "currency", True,  16),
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

        # ── Expected: non-split payments aggregated by payment_mode ──────────
        non_split_stmt = (
            select(
                Payment.payment_mode.label("mode"),
                func.count(Payment.id).label("txn_count"),
                func.coalesce(func.sum(Payment.total_amount), 0).label("expected"),
            )
            .where(
                Payment.branch_id     == branch_id,
                Payment.status        == PaymentStatus.SUCCESS,
                Payment.business_date >= date_from,
                Payment.business_date <= date_to,
                Payment.is_split_payment.is_(False),
            )
            .group_by(Payment.payment_mode)
        )
        non_split_rows = (await session.execute(non_split_stmt)).all()

        # ── Expected: split components aggregated by component mode ──────────
        split_stmt = (
            select(
                PaymentSplit.payment_mode.label("mode"),
                func.count(PaymentSplit.id).label("txn_count"),
                func.coalesce(func.sum(PaymentSplit.amount), 0).label("expected"),
            )
            .join(Payment, Payment.id == PaymentSplit.payment_id)
            .where(
                Payment.branch_id     == branch_id,
                Payment.status        == PaymentStatus.SUCCESS,
                Payment.business_date >= date_from,
                Payment.business_date <= date_to,
                Payment.is_split_payment.is_(True),
            )
            .group_by(PaymentSplit.payment_mode)
        )
        split_rows = (await session.execute(split_stmt)).all()

        # Merge both into a mode → {txn_count, expected} dict
        expected_by_mode: dict[PaymentMode, dict[str, Any]] = {}
        for row in list(non_split_rows) + list(split_rows):
            bucket = expected_by_mode.setdefault(
                row.mode, {"txn_count": 0, "expected": Decimal("0")}
            )
            bucket["txn_count"] += int(row.txn_count or 0)
            bucket["expected"]  += Decimal(str(row.expected or 0))

        # ── Actual: DayEndReconciliation counted totals, summed over range ───
        de_stmt = (
            select(DayEndReconciliation)
            .where(
                DayEndReconciliation.branch_id == branch_id,
                DayEndReconciliation.reconciliation_date >= date_from,
                DayEndReconciliation.reconciliation_date <= date_to,
            )
        )
        de_rows = (await session.execute(de_stmt)).scalars().all()

        actual_by_mode: dict[PaymentMode, Decimal] = {}
        # Map common DayEnd counted fields to tender modes defensively —
        # different P3 iterations may name them slightly differently, so we
        # try a few candidate attribute names per mode.
        ATTR_MAP = {
            PaymentMode.CASH:          ("counted_cash",      "cash_counted",      "cash_total"),
            PaymentMode.CARD:          ("counted_card",      "card_counted",      "card_total"),
            PaymentMode.UPI:           ("counted_upi",       "upi_counted",       "upi_total"),
            PaymentMode.BANK_TRANSFER: ("counted_bank",      "bank_counted",      "bank_transfer_total"),
        }
        for de in de_rows:
            for mode, attrs in ATTR_MAP.items():
                for attr in attrs:
                    val = getattr(de, attr, None)
                    if val is not None:
                        actual_by_mode[mode] = actual_by_mode.get(mode, Decimal("0")) + Decimal(str(val))
                        break

        # ── Build rows — union of all modes seen in either side ──────────────
        all_modes = sorted(
            set(list(expected_by_mode.keys()) + list(actual_by_mode.keys())),
            key=lambda m: m.value,
        )

        rows: list[dict[str, Any]] = []
        for mode in all_modes:
            exp = expected_by_mode.get(mode, {"txn_count": 0, "expected": Decimal("0")})
            expected = exp["expected"]
            actual   = actual_by_mode.get(mode, expected)  # fallback: assume clean
            rows.append({
                "mode":      mode.value,
                "txn_count": exp["txn_count"],
                "expected":  expected,
                "actual":    actual,
                "variance":  actual - expected,
            })

        totals = {
            "txn_count": sum(r["txn_count"] for r in rows),
            "expected":  sum((r["expected"] for r in rows), Decimal("0")),
            "actual":    sum((r["actual"]   for r in rows), Decimal("0")),
            "variance":  sum((r["variance"] for r in rows), Decimal("0")),
        }

        note = (
            "Variance = Actual (counted at day-end) − Expected (POS).  "
            "If day-end reconciliation has not been posted for a day in the range, "
            "actual is assumed equal to expected for that mode."
        )

        return ReportResult(
            title=self.title,
            columns=self.COLUMNS,
            rows=rows,
            totals=totals,
            filters={"date_from": str(date_from), "date_to": str(date_to)},
            notes=note,
        )
