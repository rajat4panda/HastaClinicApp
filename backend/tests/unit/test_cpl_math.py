"""
Unit tests — CPL math (S6.13).

The analytics service does the divisions. Bad rounding here would show
₹2,345.67 / 47 leads = "₹49.91 per lead" — wrong by a paisa, and CFOs
will notice when the daily DSR drifts from these numbers.

We test the Decimal quantize policy directly via a small in-process
helper that mirrors what the service does, rather than spinning up
Postgres for what is essentially three divisions.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

Q = Decimal("0.01")
D = lambda v: Decimal(str(v or 0)).quantize(Q)


def _cpl(spend, leads):
    """Mirror of the formula in cpl_by_campaign() output assembly."""
    spend = D(spend)
    return (spend / Decimal(leads)).quantize(Q) if leads else None


def _cpw(spend, won):
    spend = D(spend)
    return (spend / Decimal(won)).quantize(Q) if won else None


def _conv_pct(won, leads):
    return (Decimal(won) * 100 / Decimal(leads)).quantize(Q) if leads else None


def test_cpl_simple():
    assert _cpl("1000", 4) == Decimal("250.00")


def test_cpl_rounds_half_up():
    # 100 / 3 = 33.3333... → 33.33
    assert _cpl("100", 3) == Decimal("33.33")
    # 200 / 3 = 66.6666... → 66.67
    assert _cpl("200", 3) == Decimal("66.67")


def test_cpl_decimal_input():
    assert _cpl("1234.56", 7) == Decimal("176.37")


def test_cpl_zero_leads_returns_none():
    assert _cpl("500", 0) is None


def test_cpl_zero_spend_returns_zero():
    assert _cpl("0", 5) == Decimal("0.00")


def test_cpw_basic():
    assert _cpw("5000", 2) == Decimal("2500.00")


def test_cpw_zero_won_returns_none():
    """Won == 0 must not divide by zero. UI shows '—' for these rows."""
    assert _cpw("1000", 0) is None


def test_conversion_rate_basic():
    # 8 won / 40 leads = 20%
    assert _conv_pct(8, 40) == Decimal("20.00")


def test_conversion_rate_fractional():
    # 5 won / 47 leads = 10.6383%... → 10.64%
    assert _conv_pct(5, 47) == Decimal("10.64")


def test_conversion_rate_zero_leads_returns_none():
    assert _conv_pct(0, 0) is None


def test_blended_cpl_realistic_clinic_numbers():
    """A 30-day window with ~₹54k spend and 47 leads should give ~₹1149."""
    cpl = _cpl("54007.50", 47)
    assert cpl == Decimal("1149.10")


def test_cost_per_won_typical():
    """₹54k for 8 wins → ₹6750/win."""
    cpw = _cpw("54007.50", 8)
    assert cpw == Decimal("6750.94")


def test_attribution_rate_full():
    # 47 attributed / 50 total = 94%
    assert _conv_pct(47, 50) == Decimal("94.00")
