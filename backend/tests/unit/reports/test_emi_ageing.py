"""
Tests for EMIAgingReport (S9-04).

Verifies:
  - Empty result (no captured EMI intents in window) → 0 rows, zero totals
  - Single intent → row populated with correct projections
  - Multiple intents → totals roll up
  - Defensive handling of partial intent data (no tenure / no captured_at)
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.reports.services.emi_ageing import EMIAgingReport


# ── Helpers ─────────────────────────────────────────────────────────────────

def _intent(
    *,
    captured_days_ago: int,
    tenure: int,
    monthly: str,
    customer_first: str = "Aarti",
    customer_last:  str = "Joshi",
    quote_number:   str | None = "QT-001",
    provider:       str = "HDFC_EMI_6",
):
    captured = datetime.now(timezone.utc) - timedelta(days=captured_days_ago)
    return SimpleNamespace(
        id                   = uuid4(),
        captured_at          = captured,
        emi_tenure_months    = tenure,
        emi_monthly_amount   = Decimal(monthly),
        emi_provider_plan_id = provider,
        quote = (
            SimpleNamespace(quote_number=quote_number) if quote_number else None
        ),
        patient = SimpleNamespace(
            first_name=customer_first, last_name=customer_last,
        ),
    )


def _session_returning(intents, repayments=None):
    """
    Async session whose .execute() returns:
      - first call: the intents list (PaymentIntent select)
      - subsequent calls: the repayments list (EmiRepaymentEvent select),
        defaults to empty so the report falls through to the projection.

    S10-08: the report now does a bulk-load of repayments after fetching
    intents, so the session must answer two .execute() calls. We can't
    just return the same scalars_result twice because the second call
    is a different result type (EmiRepaymentEvent rows, not intents).
    """
    session = MagicMock()

    intents_scalars = MagicMock()
    intents_scalars.all.return_value = intents
    intents_result = MagicMock()
    intents_result.scalars.return_value = intents_scalars

    repayments_scalars = MagicMock()
    repayments_scalars.all.return_value = repayments or []
    repayments_result = MagicMock()
    repayments_result.scalars.return_value = repayments_scalars

    call_count = {"n": 0}

    async def _execute(*args, **kwargs):
        call_count["n"] += 1
        # First call → intents. Second + → repayments.
        return intents_result if call_count["n"] == 1 else repayments_result

    session.execute = _execute
    return session


# ── Tests ───────────────────────────────────────────────────────────────────


class TestEMIAgingReport:

    @pytest.mark.asyncio
    async def test_empty_no_intents(self):
        report = EMIAgingReport()
        result = await report.run(
            session   = _session_returning([]),
            branch_id = uuid4(),
            date_from = date(2026, 1, 1),
            date_to   = date(2026, 12, 31),
        )
        assert result.rows == []
        assert result.totals["total_payable"]  == Decimal("0")
        assert result.totals["paid_down"]      == Decimal("0")
        assert result.totals["outstanding"]    == Decimal("0")
        assert "Projection model" in result.notes

    @pytest.mark.asyncio
    async def test_single_intent_mid_tenure(self):
        """6-month EMI captured 3 months ago: half elapsed, half remaining."""
        report = EMIAgingReport()
        result = await report.run(
            session   = _session_returning([
                _intent(captured_days_ago=90, tenure=6, monthly="2000"),
            ]),
            branch_id = uuid4(),
            date_from = date(2026, 1, 1),
            date_to   = date(2026, 12, 31),
        )
        assert len(result.rows) == 1
        row = result.rows[0]
        assert row["customer_name"]    == "Aarti Joshi"
        assert row["tenure_months"]    == 6
        assert row["elapsed_months"]   == 3      # 90 / 30
        assert row["remaining_months"] == 3
        # 2000 × 6 = 12,000 total; 3 × 2000 paid down; 3 × 2000 outstanding
        assert row["total_payable"]   == Decimal("12000.00")
        assert row["paid_down"]       == Decimal("6000.00")
        assert row["outstanding"]     == Decimal("6000.00")
        assert result.totals["outstanding"] == Decimal("6000.00")

    @pytest.mark.asyncio
    async def test_intent_past_tenure_clamps_to_full_paid(self):
        """12-month EMI captured 2 years ago: all elapsed, 0 remaining."""
        report = EMIAgingReport()
        result = await report.run(
            session   = _session_returning([
                _intent(captured_days_ago=730, tenure=12, monthly="1500"),
            ]),
            branch_id = uuid4(),
            date_from = date(2024, 1, 1),
            date_to   = date(2026, 12, 31),
        )
        row = result.rows[0]
        assert row["elapsed_months"]   == 12
        assert row["remaining_months"] == 0
        assert row["outstanding"]      == Decimal("0.00")
        assert row["paid_down"]        == Decimal("18000.00")

    @pytest.mark.asyncio
    async def test_intent_just_captured_zero_elapsed(self):
        """Captured today: 0 elapsed, full outstanding."""
        report = EMIAgingReport()
        result = await report.run(
            session   = _session_returning([
                _intent(captured_days_ago=0, tenure=9, monthly="3000"),
            ]),
            branch_id = uuid4(),
            date_from = date(2026, 1, 1),
            date_to   = date(2026, 12, 31),
        )
        row = result.rows[0]
        assert row["elapsed_months"]   == 0
        assert row["remaining_months"] == 9
        assert row["outstanding"]      == Decimal("27000.00")
        assert row["paid_down"]        == Decimal("0.00")

    @pytest.mark.asyncio
    async def test_multiple_intents_totals_roll_up(self):
        report = EMIAgingReport()
        result = await report.run(
            session   = _session_returning([
                _intent(captured_days_ago=30, tenure=6, monthly="2000"),   # 12k total
                _intent(captured_days_ago=60, tenure=12, monthly="1000"),  # 12k total
                _intent(captured_days_ago=0,  tenure=3,  monthly="5000"),  # 15k total
            ]),
            branch_id = uuid4(),
            date_from = date(2026, 1, 1),
            date_to   = date(2026, 12, 31),
        )
        assert len(result.rows) == 3
        assert result.totals["total_payable"] == Decimal("39000.00")
        # Each row's paid_down + outstanding == its total
        for row in result.rows:
            assert row["paid_down"] + row["outstanding"] == row["total_payable"]

    @pytest.mark.asyncio
    async def test_intent_without_tenure_is_skipped_silently(self):
        """Defensive: a CAPTURED EMI without tenure_months shouldn't crash."""
        report = EMIAgingReport()
        bad = _intent(captured_days_ago=30, tenure=6, monthly="2000")
        bad.emi_tenure_months = None
        good = _intent(captured_days_ago=30, tenure=6, monthly="2000")
        result = await report.run(
            session   = _session_returning([bad, good]),
            branch_id = uuid4(),
            date_from = date(2026, 1, 1),
            date_to   = date(2026, 12, 31),
        )
        # Only the good one rendered
        assert len(result.rows) == 1

    @pytest.mark.asyncio
    async def test_intent_without_quote_shows_dash(self):
        """Quote may be missing for non-quote-linked intents (e.g. appointment deposit)."""
        report = EMIAgingReport()
        result = await report.run(
            session   = _session_returning([
                _intent(captured_days_ago=30, tenure=6, monthly="2000",
                        quote_number=None),
            ]),
            branch_id = uuid4(),
            date_from = date(2026, 1, 1),
            date_to   = date(2026, 12, 31),
        )
        assert result.rows[0]["quote_number"] == "—"

    # ── S10-08: actual repayments override the projection ──────────────────

    @pytest.mark.asyncio
    async def test_actual_repayments_override_projection(self):
        """
        When emi_repayment_events rows exist for an intent, the report
        uses paid_count and paid_total from those rows — not the
        elapsed-time projection.

        Setup: a 12-month EMI captured 5 months ago. Projection would
        say 5 elapsed. But we record 3 actual repayments → report
        must show elapsed=3, not 5.
        """
        from types import SimpleNamespace
        from decimal import Decimal as D

        intent = _intent(captured_days_ago=150, tenure=12, monthly="2000")
        # Make three repayment rows pointing at this intent
        repayments = [
            SimpleNamespace(
                payment_intent_id  = intent.id,
                installment_number = n,
                amount             = D("2000"),
            )
            for n in (1, 2, 3)
        ]

        report = EMIAgingReport()
        result = await report.run(
            session   = _session_returning([intent], repayments=repayments),
            branch_id = uuid4(),
            date_from = date(2026, 1, 1),
            date_to   = date(2026, 12, 31),
        )

        row = result.rows[0]
        assert row["elapsed_months"]   == 3,    f"want 3 actual, got {row['elapsed_months']}"
        assert row["remaining_months"] == 9
        assert row["paid_down"]   == D("6000.00")    # 3 × 2000
        assert row["outstanding"] == D("18000.00")   # 12 × 2000 - 6000
        assert row["data_source"] == "actual"

    @pytest.mark.asyncio
    async def test_projection_used_when_no_repayments_recorded(self):
        """
        When emi_repayment_events table is empty for an intent, the
        report falls back to the original elapsed-days/30 projection
        and tags data_source='projected'.
        """
        intent = _intent(captured_days_ago=90, tenure=6, monthly="3000")
        report = EMIAgingReport()
        result = await report.run(
            session   = _session_returning([intent], repayments=[]),
            branch_id = uuid4(),
            date_from = date(2026, 1, 1),
            date_to   = date(2026, 12, 31),
        )
        row = result.rows[0]
        assert row["data_source"]    == "projected"
        assert row["elapsed_months"] == 3      # 90 / 30
