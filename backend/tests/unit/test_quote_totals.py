"""
Unit tests for QuoteService totals math (S7).

These tests cover the pure-function totals computation — no DB needed.
The math must agree exactly with the frontend QuoteCreateDrawer's
live-preview math (same formula, same Decimal rounding).
"""
from decimal import Decimal

import pytest

from app.services.quote_service import QuoteService


# ─── Single-line math ──────────────────────────────────────────────────────


class TestComputeLineTotal:
    def test_simple_single_unit(self):
        """1 × ₹1000, 0% disc, 18% tax → subtotal 1000, tax 180, total 1180."""
        sub, disc, tax, total = QuoteService._compute_line_total(
            Decimal("1"), Decimal("1000"), Decimal("0"), Decimal("18"),
        )
        assert sub   == Decimal("1000.00")
        assert disc  == Decimal("0.00")
        assert tax   == Decimal("180.00")
        assert total == Decimal("1180.00")

    def test_with_discount(self):
        """2 × ₹1000, 10% disc, 18% tax → 2000 - 200 = 1800; 1800 × 1.18 = 2124."""
        sub, disc, tax, total = QuoteService._compute_line_total(
            Decimal("2"), Decimal("1000"), Decimal("10"), Decimal("18"),
        )
        assert sub   == Decimal("2000.00")
        assert disc  == Decimal("200.00")
        assert tax   == Decimal("324.00")
        assert total == Decimal("2124.00")

    def test_zero_quantity_zeroes_everything(self):
        sub, disc, tax, total = QuoteService._compute_line_total(
            Decimal("0"), Decimal("5000"), Decimal("10"), Decimal("18"),
        )
        assert sub == disc == tax == total == Decimal("0.00")

    def test_zero_tax(self):
        """Tax-exempt items (e.g. some medications) — discount still applies."""
        sub, disc, tax, total = QuoteService._compute_line_total(
            Decimal("1"), Decimal("500"), Decimal("20"), Decimal("0"),
        )
        assert sub   == Decimal("500.00")
        assert disc  == Decimal("100.00")
        assert tax   == Decimal("0.00")
        assert total == Decimal("400.00")

    def test_fractional_quantity(self):
        """1.5 hours × ₹2000 = 3000; 18% tax = 540; total 3540."""
        sub, disc, tax, total = QuoteService._compute_line_total(
            Decimal("1.5"), Decimal("2000"), Decimal("0"), Decimal("18"),
        )
        assert sub   == Decimal("3000.00")
        assert tax   == Decimal("540.00")
        assert total == Decimal("3540.00")

    def test_half_up_rounding_threshold(self):
        """0.005 rounds UP under HALF_UP — Indian financial convention."""
        # 7 × 0.715 = 5.005 → should round to 5.01, not 5.00 (HALF_EVEN)
        sub, _, _, _ = QuoteService._compute_line_total(
            Decimal("7"), Decimal("0.715"), Decimal("0"), Decimal("0"),
        )
        assert sub == Decimal("5.01"), f"expected HALF_UP rounding, got {sub}"

    def test_quantize_to_two_dp(self):
        """No matter what comes in, output is always quantized to 2 dp."""
        sub, disc, tax, total = QuoteService._compute_line_total(
            Decimal("1"), Decimal("100"), Decimal("33.333"), Decimal("17.997"),
        )
        # All values must be quantized to 0.01
        for v in (sub, disc, tax, total):
            # The Decimal exponent tells us the precision
            assert -v.as_tuple().exponent == 2, f"{v} not quantized to 2dp"


# ─── Aggregate totals (recalculate) ────────────────────────────────────────


class TestRecalculate:
    """Test the full recompute against a fake Quote with line items."""

    @staticmethod
    def _quote_with(items):
        """Build a minimal Quote-like object with .items and the writable
        total fields. We don't need a real ORM row for this — only the
        attributes _recalculate reads and writes."""
        class _Item:
            def __init__(self, qty, price, disc, tax):
                self.quantity = Decimal(str(qty))
                self.unit_price = Decimal(str(price))
                self.discount_pct = Decimal(str(disc))
                self.tax_pct = Decimal(str(tax))
                self.line_total = Decimal("0")
        class _Quote:
            def __init__(self, items):
                self.items = items
                self.subtotal = Decimal("0")
                self.discount_amount = Decimal("0")
                self.tax_amount = Decimal("0")
                self.total = Decimal("0")
        return _Quote([_Item(*it) for it in items])

    def test_single_line_aggregates_to_line_total(self):
        # qty=2, price=1000, disc=10, tax=18 → 2124
        q = self._quote_with([(2, 1000, 10, 18)])
        svc = QuoteService.__new__(QuoteService)  # no DB needed
        svc._recalculate(q)
        assert q.subtotal == Decimal("2000.00")
        assert q.discount_amount == Decimal("200.00")
        assert q.tax_amount == Decimal("324.00")
        assert q.total == Decimal("2124.00")
        assert q.items[0].line_total == Decimal("2124.00")

    def test_multi_line_sums_correctly(self):
        # Line 1: 1 × 1000, no disc, 18% tax = 1180
        # Line 2: 1 × 2000, 50% disc, 18% tax = 1180
        # Total: 2360, subtotal 3000, discount 1000, tax 360
        q = self._quote_with([
            (1, 1000, 0,  18),
            (1, 2000, 50, 18),
        ])
        svc = QuoteService.__new__(QuoteService)
        svc._recalculate(q)
        assert q.subtotal == Decimal("3000.00")
        assert q.discount_amount == Decimal("1000.00")
        assert q.tax_amount == Decimal("360.00")
        assert q.total == Decimal("2360.00")

    def test_empty_quote_is_all_zeros(self):
        q = self._quote_with([])
        svc = QuoteService.__new__(QuoteService)
        svc._recalculate(q)
        assert q.subtotal == q.discount_amount == q.tax_amount == q.total == Decimal("0.00")

    def test_each_line_total_persisted(self):
        q = self._quote_with([
            (1, 100, 0, 18),   # 118
            (1, 200, 0, 18),   # 236
        ])
        svc = QuoteService.__new__(QuoteService)
        svc._recalculate(q)
        assert q.items[0].line_total == Decimal("118.00")
        assert q.items[1].line_total == Decimal("236.00")


# ─── Quantize sanity ───────────────────────────────────────────────────────


class TestQuantize:
    def test_quantize_static(self):
        assert QuoteService._quantize(Decimal("1.235")) == Decimal("1.24")
        assert QuoteService._quantize(Decimal("1.234")) == Decimal("1.23")
        assert QuoteService._quantize(Decimal("0")) == Decimal("0.00")
        # HALF_UP: 0.005 → 0.01 (not 0.00 as HALF_EVEN would give)
        assert QuoteService._quantize(Decimal("0.005")) == Decimal("0.01")
