"""Unit tests for P2-04 deposit amount computation.

These tests cover _compute_deposit_amount and _requires_deposit in
app/api/v1/customer/booking.py. They are pure-Python, no DB needed.

Cases:
  - NONE → 0, no deposit required
  - FIXED → exact rupee value
  - PERCENT → price × pct/100, rounded to paise with HALF_UP
  - PERCENT edge cases: 0%, 100%, sub-paise rounding
"""
from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from app.api.v1.customer.booking import (
    _compute_deposit_amount,
    _requires_deposit,
)
from app.db.models.service import DepositType


def make_service(
    price: str,
    deposit_type: str,
    deposit_value: str,
) -> MagicMock:
    svc = MagicMock()
    svc.price          = Decimal(price)
    svc.deposit_type   = deposit_type
    svc.deposit_value  = Decimal(deposit_value)
    return svc


# ─── _requires_deposit ────────────────────────────────────────────────────────

class TestRequiresDeposit:
    def test_none_type_no_deposit(self):
        svc = make_service("1000", "NONE", "0")
        assert _requires_deposit(svc) is False

    def test_fixed_type_requires_deposit(self):
        svc = make_service("1000", "FIXED", "500")
        assert _requires_deposit(svc) is True

    def test_percent_type_requires_deposit(self):
        svc = make_service("1000", "PERCENT", "25")
        assert _requires_deposit(svc) is True

    def test_null_deposit_type_treated_as_none(self):
        svc = make_service("1000", None, "0")
        assert _requires_deposit(svc) is False


# ─── _compute_deposit_amount — NONE ──────────────────────────────────────────

class TestDepositNone:
    def test_returns_zero(self):
        svc = make_service("2000", "NONE", "0")
        assert _compute_deposit_amount(svc) == Decimal("0")

    def test_null_type_returns_zero(self):
        svc = make_service("2000", None, "0")
        assert _compute_deposit_amount(svc) == Decimal("0")


# ─── _compute_deposit_amount — FIXED ─────────────────────────────────────────

class TestDepositFixed:
    def test_exact_rupees(self):
        svc = make_service("5000", "FIXED", "500")
        assert _compute_deposit_amount(svc) == Decimal("500")

    def test_fixed_with_paise(self):
        svc = make_service("5000", "FIXED", "299.50")
        assert _compute_deposit_amount(svc) == Decimal("299.50")

    def test_fixed_ignores_service_price(self):
        """Fixed deposit is always the configured value regardless of price."""
        svc_cheap = make_service("100", "FIXED", "500")
        svc_expensive = make_service("100000", "FIXED", "500")
        assert _compute_deposit_amount(svc_cheap) == _compute_deposit_amount(svc_expensive)


# ─── _compute_deposit_amount — PERCENT ───────────────────────────────────────

class TestDepositPercent:
    def test_25_percent_of_1000(self):
        svc = make_service("1000.00", "PERCENT", "25")
        assert _compute_deposit_amount(svc) == Decimal("250.00")

    def test_50_percent_of_1500(self):
        svc = make_service("1500.00", "PERCENT", "50")
        assert _compute_deposit_amount(svc) == Decimal("750.00")

    def test_10_percent_of_999(self):
        # ₹999 × 10% = ₹99.90 exactly
        svc = make_service("999.00", "PERCENT", "10")
        assert _compute_deposit_amount(svc) == Decimal("99.90")

    def test_rounds_half_up(self):
        # ₹1000 × 33.333% = ₹333.33 (HALF_UP)
        svc = make_service("1000.00", "PERCENT", "33.333")
        result = _compute_deposit_amount(svc)
        # 1000 × 0.33333 = 333.33, which rounds to 333.33
        assert result == Decimal("333.33")

    def test_sub_paise_rounds_up_at_half(self):
        # ₹1 × 50.005% = ₹0.5000... paise = 50.005 → 50.01 paise (HALF_UP)
        # Actually 1 * 0.50005 = 0.50005 → rounds to 0.50 at 2dp with HALF_UP
        # Let's use a cleaner case: ₹100 × 15.015% = ₹15.015 → ₹15.02 (HALF_UP)
        svc = make_service("100.00", "PERCENT", "15.015")
        result = _compute_deposit_amount(svc)
        assert result == Decimal("15.02")

    def test_zero_percent_returns_zero(self):
        svc = make_service("5000.00", "PERCENT", "0")
        assert _compute_deposit_amount(svc) == Decimal("0.00")

    def test_100_percent_equals_price(self):
        svc = make_service("3000.00", "PERCENT", "100")
        assert _compute_deposit_amount(svc) == Decimal("3000.00")

    def test_no_float_precision_loss(self):
        """
        Decimal arithmetic must not produce floating-point artefacts.
        ₹333.33 × 30% should equal ₹100.00, not ₹99.999...
        """
        svc = make_service("333.33", "PERCENT", "30")
        result = _compute_deposit_amount(svc)
        # 333.33 × 0.30 = 99.999 → rounds to 100.00
        assert result == Decimal("100.00")
        # Make absolutely sure it's not 99.99
        assert result != Decimal("99.99")


# ─── Schema-level deposit validation ─────────────────────────────────────────

from app.schemas.service_catalog import ServiceCreate


class TestServiceCreateDepositValidation:
    def test_none_type_with_zero_value_is_valid(self):
        svc = ServiceCreate(
            name="Consultation", price=Decimal("500"),
            deposit_type="NONE", deposit_value=Decimal("0"),
        )
        assert svc.deposit_type == "NONE"

    def test_fixed_type_with_value_is_valid(self):
        svc = ServiceCreate(
            name="Laser", price=Decimal("2000"),
            deposit_type="FIXED", deposit_value=Decimal("500"),
        )
        assert svc.deposit_value == Decimal("500")

    def test_percent_type_with_valid_pct_is_valid(self):
        svc = ServiceCreate(
            name="Laser", price=Decimal("2000"),
            deposit_type="PERCENT", deposit_value=Decimal("25"),
        )
        assert svc.deposit_value == Decimal("25")

    def test_none_type_with_nonzero_value_is_invalid(self):
        with pytest.raises(Exception):
            ServiceCreate(
                name="Consultation", price=Decimal("500"),
                deposit_type="NONE", deposit_value=Decimal("100"),
            )

    def test_percent_over_100_is_invalid(self):
        with pytest.raises(Exception):
            ServiceCreate(
                name="Laser", price=Decimal("2000"),
                deposit_type="PERCENT", deposit_value=Decimal("110"),
            )

    def test_negative_deposit_value_is_invalid(self):
        with pytest.raises(Exception):
            ServiceCreate(
                name="Laser", price=Decimal("2000"),
                deposit_type="FIXED", deposit_value=Decimal("-100"),
            )
