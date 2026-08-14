"""
Unit tests for the EMI Affordability adapter (S8).

Three concerns:
  - The EMI math (pure function, important — bank statements will be
    compared against these numbers).
  - The fixture catalogue eligibility filter (min/max amount bounds).
  - The mode resolver (env var driven).
"""
import os
from decimal import Decimal
from unittest.mock import patch

import pytest

from app.integrations.emi_affordability import (
    EmiOption,
    RazorpayAffordabilityAdapter,
    _emi_monthly,
    _resolve_mode,
)


# ─── EMI math ───────────────────────────────────────────────────────────────


class TestEmiMonthly:
    def test_zero_interest_is_simple_division(self):
        """No-cost EMI: principal / tenure exactly."""
        assert _emi_monthly(Decimal("12000"), Decimal("0"), 3) == Decimal("4000.00")
        assert _emi_monthly(Decimal("60000"), Decimal("0"), 6) == Decimal("10000.00")

    def test_standard_apr_matches_calculator(self):
        """
        ₹50,000 @ 12% APR over 12 months → ~₹4,442.44/mo.
        Verified against the SBI EMI calculator (Aug 2024 reference).
        """
        monthly = _emi_monthly(Decimal("50000"), Decimal("12"), 12)
        # Allow ±0.01 rupee for rounding discrepancies across calculators.
        assert abs(monthly - Decimal("4442.44")) <= Decimal("0.01"), (
            f"Expected ~4442.44, got {monthly}"
        )

    def test_short_tenure_high_rate(self):
        """₹10,000 @ 15.99% over 6 months — Bajaj cardless-EMI scenario."""
        monthly = _emi_monthly(Decimal("10000"), Decimal("15.99"), 6)
        # ~1740/mo
        assert Decimal("1700") <= monthly <= Decimal("1780"), (
            f"Out of bounds: {monthly}"
        )

    def test_quantize_to_two_dp(self):
        """Output always quantized to 2 dp."""
        m = _emi_monthly(Decimal("12345"), Decimal("13.5"), 9)
        assert -m.as_tuple().exponent == 2

    def test_invalid_tenure_raises(self):
        with pytest.raises(ValueError):
            _emi_monthly(Decimal("1000"), Decimal("12"), 0)
        with pytest.raises(ValueError):
            _emi_monthly(Decimal("1000"), Decimal("12"), -3)


# ─── Fixture eligibility ────────────────────────────────────────────────────


class TestFixtureEligibility:
    def test_50k_yields_multiple_options(self):
        """₹50K is above all minimums and below all maximums → many options."""
        adapter = RazorpayAffordabilityAdapter(mode="FIXTURE")
        opts = adapter.check_eligibility(Decimal("50000"))
        # 11 plans in the fixture catalogue, all eligible at 50K
        assert len(opts) == 11

    def test_options_sorted_by_lowest_monthly(self):
        adapter = RazorpayAffordabilityAdapter(mode="FIXTURE")
        opts = adapter.check_eligibility(Decimal("50000"))
        monthlies = [o.monthly_amount for o in opts]
        assert monthlies == sorted(monthlies), (
            "Options must be sorted by ascending monthly amount"
        )

    def test_2k_below_all_minimums_returns_empty(self):
        """₹2K is below every provider's minimum → empty list."""
        adapter = RazorpayAffordabilityAdapter(mode="FIXTURE")
        assert adapter.check_eligibility(Decimal("2000")) == []

    def test_above_all_maximums_returns_empty(self):
        """₹1cr exceeds every provider's ceiling → empty list."""
        adapter = RazorpayAffordabilityAdapter(mode="FIXTURE")
        assert adapter.check_eligibility(Decimal("10000000")) == []

    def test_find_plan_returns_specific_plan(self):
        adapter = RazorpayAffordabilityAdapter(mode="FIXTURE")
        plan = adapter.find_plan("HDFC_EMI_6", Decimal("50000"))
        assert plan is not None
        assert plan.provider_name == "HDFC Bank"
        assert plan.tenure_months == 6
        assert plan.provider_type == "card_emi"

    def test_find_plan_returns_none_for_unknown_id(self):
        adapter = RazorpayAffordabilityAdapter(mode="FIXTURE")
        assert adapter.find_plan("UNKNOWN_PLAN", Decimal("50000")) is None

    def test_find_plan_returns_none_when_amount_out_of_range(self):
        """A plan that exists in the catalogue but isn't eligible for the
        amount must NOT be returned — anti-tamper for /pay-intent."""
        adapter = RazorpayAffordabilityAdapter(mode="FIXTURE")
        # HDFC EMI requires >=3000 — at ₹500 we get nothing.
        plan = adapter.find_plan("HDFC_EMI_3", Decimal("500"))
        assert plan is None

    def test_no_cost_emi_has_zero_extra_cost(self):
        """ZestMoney BNPL is 0% — extra_cost must be 0."""
        adapter = RazorpayAffordabilityAdapter(mode="FIXTURE")
        opts = adapter.check_eligibility(Decimal("10000"))
        zest = [o for o in opts if o.provider_name == "ZestMoney"]
        assert len(zest) == 1
        assert zest[0].extra_cost == Decimal("0.00")
        # And total_payable equals principal
        assert zest[0].total_payable == Decimal("10000.00")


# ─── Mode resolver ──────────────────────────────────────────────────────────


class TestModeResolver:
    def test_emi_enabled_false_short_circuits_to_disabled(self):
        with patch.dict(os.environ,
                        {"EMI_ENABLED": "false", "EMI_PROVIDER_MODE": "LIVE"},
                        clear=False):
            assert _resolve_mode() == "DISABLED"

    def test_emi_enabled_true_with_no_mode_defaults_fixture(self):
        with patch.dict(os.environ,
                        {"EMI_ENABLED": "true"},
                        clear=False):
            os.environ.pop("EMI_PROVIDER_MODE", None)
            assert _resolve_mode() == "FIXTURE"

    def test_explicit_modes(self):
        for mode in ("FIXTURE", "SANDBOX", "LIVE", "DISABLED"):
            with patch.dict(os.environ,
                            {"EMI_ENABLED": "true", "EMI_PROVIDER_MODE": mode},
                            clear=False):
                assert _resolve_mode() == mode

    def test_unknown_mode_falls_back_to_fixture(self):
        with patch.dict(os.environ,
                        {"EMI_ENABLED": "true", "EMI_PROVIDER_MODE": "GARBAGE"},
                        clear=False):
            assert _resolve_mode() == "FIXTURE"

    def test_disabled_adapter_check_eligibility_returns_empty(self):
        adapter = RazorpayAffordabilityAdapter(mode="DISABLED")
        assert adapter.enabled is False
        assert adapter.check_eligibility(Decimal("50000")) == []


# ─── EmiOption.as_dict shape ───────────────────────────────────────────────


class TestEmiOptionSerialization:
    def test_as_dict_has_all_string_decimals(self):
        """All Decimal fields must serialise as strings so the API doesn't
        leak Decimal precision via FastAPI's default JSON encoder."""
        adapter = RazorpayAffordabilityAdapter(mode="FIXTURE")
        opts = adapter.check_eligibility(Decimal("50000"))
        d = opts[0].as_dict()
        for k in ("interest_pct", "monthly_amount", "total_payable",
                  "extra_cost", "min_amount", "max_amount"):
            assert isinstance(d[k], str), f"{k} is not a string: {type(d[k])}"
        # Non-decimal fields keep their native types.
        assert isinstance(d["tenure_months"], int)
        assert isinstance(d["plan_id"], str)
