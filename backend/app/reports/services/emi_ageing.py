"""
S9-04 — EMI Ageing Report.

For every CAPTURED PaymentIntent with is_emi=True, project the
remaining EMI cash flow to the merchant.

How "outstanding" works
-----------------------
This is a subtle point. The merchant has ALREADY received the full
principal — Razorpay disburses the principal on capture, and the bank
absorbs the EMI risk against the customer's card. So from the clinic's
P&L perspective, an EMI is settled the moment it's captured.

What we project here is **customer-side cash flow** — useful for:

  - Forecasting marketing-affordability data (how much customers
    have already committed to monthly outgoings to us, which informs
    cross-sell timing).
  - Tracking which months will see EMI completions (good moments to
    pitch renewals).
  - Optional: comparing to actual completion data Razorpay sends back
    via webhooks once we wire that up (S10).

Layout
------
One row per captured EMI intent. Buckets show how many of the
tenure_months installments have elapsed (rough estimate based on
captured_at) versus how many remain.

Columns:
  Customer | Quote # | Captured on | Tenure | Monthly | Elapsed | Remaining
  | Total Payable | Customer Paid-down (cust) | Customer Outstanding (cust)

The "customer paid-down" and "customer outstanding" are estimates
based on (today - captured_at) / tenure_months. Real payment data
arrives only via Razorpay's repayment webhook (S10).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.payment_intent import PaymentIntent, PaymentIntentStatus
from app.db.models.quote import Quote
from app.db.models.patient import Patient
from app.reports.base import BaseReport, ReportColumn, ReportResult


class EMIAgingReport(BaseReport):
    name  = "emi_ageing"
    title = "EMI Customer Cash-Flow Projection"

    COLUMNS = [
        ReportColumn("customer_name",  "Customer",         "text",     False, 24),
        ReportColumn("quote_number",   "Quote",            "text",     False, 18),
        ReportColumn("captured_on",    "Captured",         "text",     False, 12),
        ReportColumn("provider",       "Provider",         "text",     False, 16),
        ReportColumn("tenure_months",  "Tenure",           "number",   False, 8),
        ReportColumn("monthly_amount", "Monthly (₹)",      "currency", False, 13),
        ReportColumn("elapsed_months", "Elapsed",          "number",   False, 8),
        ReportColumn("remaining_months","Remaining",       "number",   False, 10),
        ReportColumn("total_payable",  "Total (₹)",        "currency", True,  14),
        ReportColumn("paid_down",      "Paid by cust (₹)", "currency", True,  14),
        ReportColumn("outstanding",    "Outstanding (₹)",  "currency", True,  14),
        ReportColumn("data_source",    "Source",           "text",     False, 10),    # S10-08
    ]

    async def run(
        self,
        *,
        session:   AsyncSession,
        branch_id: UUID,
        date_from: date,
        date_to:   date,
        **kwargs:  Any,
    ) -> ReportResult:
        """
        date_from / date_to filter on PaymentIntent.captured_at.
        Branch scoped via PaymentIntent.branch_id.
        """
        # ── Pull captured EMI intents in the window ──────────────────────
        stmt = (
            select(PaymentIntent)
            .where(PaymentIntent.branch_id == branch_id)
            .where(PaymentIntent.is_emi.is_(True))
            .where(PaymentIntent.status == PaymentIntentStatus.CAPTURED)
            .where(
                PaymentIntent.captured_at >= datetime.combine(
                    date_from, datetime.min.time(), tzinfo=timezone.utc,
                )
            )
            .where(
                PaymentIntent.captured_at <= datetime.combine(
                    date_to, datetime.max.time(), tzinfo=timezone.utc,
                )
            )
            .options(
                selectinload(PaymentIntent.quote),
                selectinload(PaymentIntent.patient),
            )
            .order_by(PaymentIntent.captured_at.desc())
        )
        intents = list((await session.execute(stmt)).scalars().all())

        # S10-08 — bulk-load actual repayment events for every intent.
        # This way we use real installment counts when available and
        # fall back to the elapsed-time projection otherwise.
        from app.db.models.emi_repayment import EmiRepaymentEvent
        intent_ids = [pi.id for pi in intents]
        repayments_by_intent: dict[UUID, list[EmiRepaymentEvent]] = {}
        if intent_ids:
            r_stmt = (
                select(EmiRepaymentEvent)
                .where(EmiRepaymentEvent.payment_intent_id.in_(intent_ids))
                .order_by(EmiRepaymentEvent.installment_number.asc())
            )
            for row in (await session.execute(r_stmt)).scalars().all():
                repayments_by_intent.setdefault(
                    row.payment_intent_id, [],
                ).append(row)

        rows: list[dict[str, Any]] = []
        total_payable_sum = Decimal("0")
        paid_down_sum     = Decimal("0")
        outstanding_sum   = Decimal("0")

        today = datetime.now(timezone.utc)

        for pi in intents:
            # Defensive nulls — captured_at and tenure should both be
            # set on a CAPTURED EMI intent, but the report shouldn't
            # crash if upstream data is partial.
            if not pi.captured_at or not pi.emi_tenure_months \
                    or pi.emi_tenure_months <= 0:
                continue
            tenure = int(pi.emi_tenure_months)
            monthly = pi.emi_monthly_amount or Decimal("0")
            total = (monthly * tenure).quantize(Decimal("0.01"))

            # S10-08 — use actual repayments if any have been recorded.
            # Otherwise fall back to the elapsed-time projection.
            actuals = repayments_by_intent.get(pi.id, [])
            if actuals:
                elapsed   = len(actuals)
                paid_down = sum(
                    (r.amount for r in actuals),
                    start=Decimal("0"),
                ).quantize(Decimal("0.01"))
                data_source = "actual"
            else:
                delta_days = (today - pi.captured_at).days
                elapsed = max(0, min(tenure, delta_days // 30))
                paid_down = (monthly * elapsed).quantize(Decimal("0.01"))
                data_source = "projected"

            remaining = tenure - elapsed
            outstanding = (total - paid_down).quantize(Decimal("0.01"))

            # ── Customer name resolution ─────────────────────────────
            customer_name = "—"
            if pi.patient is not None:
                first = (pi.patient.first_name or "").strip()
                last  = (pi.patient.last_name  or "").strip()
                customer_name = f"{first} {last}".strip() or "—"
            # Quote may be missing if intent was minted for an
            # appointment deposit; in that case quote_number is "—".
            quote_number = pi.quote.quote_number if pi.quote else "—"

            rows.append({
                "customer_name":  customer_name,
                "quote_number":   quote_number,
                "captured_on":    pi.captured_at.date().isoformat(),
                "provider":       pi.emi_provider_plan_id or "—",
                "tenure_months":  tenure,
                "monthly_amount": monthly,
                "elapsed_months": elapsed,
                "remaining_months": remaining,
                "total_payable":  total,
                "paid_down":      paid_down,
                "outstanding":    outstanding,
                "data_source":    data_source,    # S10-08 — 'actual' or 'projected'
            })
            total_payable_sum += total
            paid_down_sum     += paid_down
            outstanding_sum   += outstanding

        totals = {
            "total_payable":  total_payable_sum,
            "paid_down":      paid_down_sum,
            "outstanding":    outstanding_sum,
        }

        return ReportResult(
            title       = self.title,
            columns     = self.COLUMNS,
            rows        = rows,
            totals      = totals,
            filters     = {
                "date_from": date_from.isoformat(),
                "date_to":   date_to.isoformat(),
            },
            branch_name = "",
            notes = (
                "Projection model: assumes one installment elapses every "
                "30 days after capture. Real per-installment status arrives "
                "via Razorpay repayment webhooks (S10)."
            ),
        )
