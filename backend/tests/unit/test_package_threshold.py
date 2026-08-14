"""Unit tests for ``crosses_upsell_threshold`` and ``percent_used`` (P5-06).

These are the smallest possible bits of code in this PR, but they
decide whether the publisher fires. A regression here either:
  - Floods the bus (firing on every redemption past 80%), or
  - Misses the trigger (silently never sends an upsell).

Each case below pins one boundary condition.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.packages.threshold import (
    UPSELL_THRESHOLD_PCT,
    crosses_upsell_threshold,
    percent_used,
)


# ── 1. Threshold pin ───────────────────────────────────────────────────────

def test_default_threshold_is_eighty_pct():
    """The PRD says 'package 80% used' — pin the constant explicitly."""
    assert UPSELL_THRESHOLD_PCT == Decimal("80.00")


# ── 2. Crossing semantics — exact 80% boundary ─────────────────────────────

def test_crosses_at_exactly_eighty_pct():
    """5/10 → 8/10 is a single redemption that lands exactly on 80%.

    Wait — that's two redemptions. Let me try a real single redemption:
    7/10 → 8/10. Pre = 70%, post = 80%. Crosses.
    """
    assert crosses_upsell_threshold(
        sessions_used_before = 7,
        sessions_used_after  = 8,
        sessions_total       = 10,
    ) is True


def test_lands_just_below_threshold_does_not_cross():
    """7/10 → 7/10 (impossible — no redemption — should be False anyway)."""
    assert crosses_upsell_threshold(
        sessions_used_before = 7,
        sessions_used_after  = 7,
        sessions_total       = 10,
    ) is False


def test_landing_above_eighty_from_below_crosses():
    """3/5 → 4/5: pre=60%, post=80%. Crosses."""
    assert crosses_upsell_threshold(
        sessions_used_before = 3,
        sessions_used_after  = 4,
        sessions_total       = 5,
    ) is True


def test_landing_above_eighty_via_skip_crosses():
    """6/10 → 9/10 via a +3 redemption (rare but possible if a future
    bulk-redeem operation lands). Still counts as one crossing event."""
    assert crosses_upsell_threshold(
        sessions_used_before = 6,
        sessions_used_after  = 9,
        sessions_total       = 10,
    ) is True


# ── 3. Already-past-threshold redemptions DO NOT re-fire ───────────────────

def test_already_past_threshold_does_not_fire():
    """8/10 → 9/10: both pre and post are >= 80%. No crossing."""
    assert crosses_upsell_threshold(
        sessions_used_before = 8,
        sessions_used_after  = 9,
        sessions_total       = 10,
    ) is False


def test_complete_package_does_not_fire():
    """9/10 → 10/10. Both >= 80%. No crossing."""
    assert crosses_upsell_threshold(
        sessions_used_before = 9,
        sessions_used_after  = 10,
        sessions_total       = 10,
    ) is False


def test_redemption_below_threshold_does_not_fire():
    """1/10 → 2/10. Below threshold both before and after."""
    assert crosses_upsell_threshold(
        sessions_used_before = 1,
        sessions_used_after  = 2,
        sessions_total       = 10,
    ) is False


# ── 4. Non-multiple-of-ten denominators ────────────────────────────────────

def test_six_session_package_crossing():
    """Common laser packages have 6 sessions. 4/6 = 66.6%, 5/6 = 83.3%.
    Crosses on 4 → 5."""
    assert crosses_upsell_threshold(
        sessions_used_before = 4,
        sessions_used_after  = 5,
        sessions_total       = 6,
    ) is True


def test_seven_session_package_crossing():
    """7-session package — 5/7 = 71%, 6/7 = 86%. Crosses on 5 → 6."""
    assert crosses_upsell_threshold(
        sessions_used_before = 5,
        sessions_used_after  = 6,
        sessions_total       = 7,
    ) is True


# ── 5. Defensive guards ────────────────────────────────────────────────────

def test_zero_total_returns_false():
    """Degenerate package with no sessions — never fire."""
    assert crosses_upsell_threshold(
        sessions_used_before = 0,
        sessions_used_after  = 0,
        sessions_total       = 0,
    ) is False


def test_negative_total_returns_false():
    """Data corruption — fail closed."""
    assert crosses_upsell_threshold(
        sessions_used_before = 0,
        sessions_used_after  = 1,
        sessions_total       = -5,
    ) is False


def test_negative_used_before_returns_false():
    assert crosses_upsell_threshold(
        sessions_used_before = -1,
        sessions_used_after  = 8,
        sessions_total       = 10,
    ) is False


def test_used_after_equals_used_before_returns_false():
    """A non-redemption (status check, refresh) shouldn't fire."""
    assert crosses_upsell_threshold(
        sessions_used_before = 5,
        sessions_used_after  = 5,
        sessions_total       = 10,
    ) is False


def test_used_after_less_than_used_before_returns_false():
    """Decrement (impossible in current code, but pin defensive behaviour)."""
    assert crosses_upsell_threshold(
        sessions_used_before = 8,
        sessions_used_after  = 7,
        sessions_total       = 10,
    ) is False


# ── 6. Custom threshold ────────────────────────────────────────────────────

def test_custom_threshold_seventy_five_pct():
    """3/4 = 75%. Crosses 75%, not 80%."""
    # At 80% threshold: 2/4 → 3/4 is below to 75% (75 < 80) — no cross.
    assert crosses_upsell_threshold(
        sessions_used_before = 2,
        sessions_used_after  = 3,
        sessions_total       = 4,
        threshold_pct        = Decimal("80"),
    ) is False
    # At 75% threshold: 2/4 (50%) → 3/4 (75%) — crosses.
    assert crosses_upsell_threshold(
        sessions_used_before = 2,
        sessions_used_after  = 3,
        sessions_total       = 4,
        threshold_pct        = Decimal("75"),
    ) is True


# ── 7. percent_used ────────────────────────────────────────────────────────

def test_percent_used_basic():
    assert percent_used(8, 10)  == Decimal("80.00")
    assert percent_used(5, 10)  == Decimal("50.00")
    assert percent_used(0, 10)  == Decimal("0.00")
    assert percent_used(10, 10) == Decimal("100.00")


def test_percent_used_quantizes_to_two_decimals():
    """1/3 = 33.333…% — should render as 33.33% (NUMERIC(5,2))."""
    assert percent_used(1, 3) == Decimal("33.33")


def test_percent_used_zero_total_returns_zero():
    """Don't divide by zero. 0% is the safe display."""
    assert percent_used(0, 0) == Decimal("0.00")
    assert percent_used(5, 0) == Decimal("0.00")
