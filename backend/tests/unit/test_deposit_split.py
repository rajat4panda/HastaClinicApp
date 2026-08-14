"""Unit tests for ``split_deposit`` (P5-03).

Money math is where bugs hurt most. Every case below pins one
invariant accountants will immediately notice if it breaks:

1. The forfeited + refundable always sums to exactly the deposit.
2. Edge percentages (0, 100) produce all-or-nothing splits.
3. Banker-style rounding (ROUND_HALF_UP) is preserved.
4. Bad inputs raise immediately.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.services.no_show_fee_service import (
    BUILTIN_FORFEIT_PCT,
    split_deposit,
)


# ── 1. Sum invariant (the accountants' test) ───────────────────────────────

@pytest.mark.parametrize(
    "deposit,pct",
    [
        (Decimal("1000.00"), Decimal("50.00")),
        (Decimal("999.99"),  Decimal("33.33")),   # rounding pressure
        (Decimal("100.00"),  Decimal("66.67")),
        (Decimal("750.50"),  Decimal("75.00")),
        (Decimal("1.00"),    Decimal("50.00")),   # smallest split
        (Decimal("0.01"),    Decimal("50.00")),   # one paisa
        (Decimal("12345.67"), Decimal("17.50")),  # ugly real-world case
    ],
)
def test_forfeited_plus_refundable_equals_deposit(deposit, pct):
    forfeited, refundable = split_deposit(deposit, pct)
    assert forfeited + refundable == deposit, (
        f"Sum mismatch: {forfeited} + {refundable} = {forfeited + refundable}, "
        f"expected {deposit}"
    )


# ── 2. Edge percentages ────────────────────────────────────────────────────

def test_zero_pct_refunds_full_deposit():
    forfeited, refundable = split_deposit(Decimal("500.00"), Decimal("0"))
    assert forfeited  == Decimal("0.00")
    assert refundable == Decimal("500.00")


def test_hundred_pct_forfeits_full_deposit():
    forfeited, refundable = split_deposit(Decimal("500.00"), Decimal("100"))
    assert forfeited  == Decimal("500.00")
    assert refundable == Decimal("0.00")


def test_default_pct_is_fifty():
    """Sanity: BUILTIN_FORFEIT_PCT pinned at 50.00 (PRD specification)."""
    assert BUILTIN_FORFEIT_PCT == Decimal("50.00")


# ── 3. Rounding ────────────────────────────────────────────────────────────

def test_split_quantizes_to_two_decimals():
    """Result must be at-most-two-decimal — rupees + paise, no fractions."""
    forfeited, refundable = split_deposit(Decimal("1000.00"), Decimal("33.33"))
    assert forfeited.as_tuple().exponent  >= -2
    assert refundable.as_tuple().exponent >= -2


def test_split_rounds_half_up():
    """₹1000 × 12.345% = ₹123.45 (rounds up at the boundary)."""
    forfeited, _ = split_deposit(Decimal("1000.00"), Decimal("12.345"))
    assert forfeited == Decimal("123.45")


def test_zero_deposit_yields_zero_zero():
    """Zero deposit (no payment captured) → both sides zero, regardless of %."""
    forfeited, refundable = split_deposit(Decimal("0.00"), Decimal("75"))
    assert forfeited  == Decimal("0.00")
    assert refundable == Decimal("0.00")


# ── 4. Input validation ────────────────────────────────────────────────────

@pytest.mark.parametrize("bad_pct", [Decimal("-1"), Decimal("101"), Decimal("999")])
def test_pct_out_of_range_raises(bad_pct):
    with pytest.raises(ValueError) as exc:
        split_deposit(Decimal("100"), bad_pct)
    assert "forfeit_pct" in str(exc.value)


def test_negative_deposit_raises():
    with pytest.raises(ValueError) as exc:
        split_deposit(Decimal("-100"), Decimal("50"))
    assert "deposit_amount" in str(exc.value)
