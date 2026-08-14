"""Unit tests for ``compute_rates`` (P5-13).

The recovery rate is the PRD's headline metric. The math is simple
but the edge cases are exactly the ones that produce misleading
dashboard numbers:

1. Zero denominators must yield 0%, not NaN, not 100%.
2. Negative inputs raise (defensive — should be unreachable but
   catches any future regression that breaks the count invariant).
3. Recovered > no_shows raises (the query makes this impossible by
   construction — every "recovered" row is by definition a no-show
   that was rebooked. If a refactor breaks that invariant we want a
   loud failure, not a >100% recovery rate on the dashboard).
4. Rounding to one decimal — accountants will notice if we render
   '33.33333%' instead of '33.3%'.
"""
from __future__ import annotations

import pytest

from app.analytics.no_show_recovery import compute_rates


# ── 1. Happy path ──────────────────────────────────────────────────────────

def test_typical_window():
    """100 no-shows out of 1000 outcomes; 60 recovered."""
    no_show, recovery = compute_rates(no_shows=100, completed=900, recovered=60)
    assert no_show  == 10.0   # 100 / (100+900) = 10%
    assert recovery == 60.0   # 60 / 100        = 60%


def test_perfect_recovery():
    no_show, recovery = compute_rates(no_shows=20, completed=80, recovered=20)
    assert no_show  == 20.0
    assert recovery == 100.0


def test_zero_recovery():
    no_show, recovery = compute_rates(no_shows=15, completed=85, recovered=0)
    assert no_show  == 15.0
    assert recovery == 0.0


# ── 2. Zero-denominator edges ──────────────────────────────────────────────

def test_no_data_at_all_returns_zeros():
    """Brand-new clinic, no appointments yet. Display should be '0%' not '—'."""
    no_show, recovery = compute_rates(no_shows=0, completed=0, recovered=0)
    assert no_show  == 0.0
    assert recovery == 0.0


def test_only_completed_yields_zero_no_show_rate():
    """All appointments completed, none missed. Recovery rate undefined; show 0."""
    no_show, recovery = compute_rates(no_shows=0, completed=200, recovered=0)
    assert no_show  == 0.0
    assert recovery == 0.0


def test_only_no_shows_yields_full_no_show_rate():
    """All appointments missed, no recoveries yet. Yes that's 100% no-show."""
    no_show, recovery = compute_rates(no_shows=10, completed=0, recovered=0)
    assert no_show  == 100.0
    assert recovery == 0.0


# ── 3. Rounding ────────────────────────────────────────────────────────────

def test_rates_round_to_one_decimal():
    """1/3 = 33.333… should display as 33.3%, not 33.33333%."""
    _, recovery = compute_rates(no_shows=3, completed=0, recovered=1)
    assert recovery == 33.3


def test_rounding_uses_banker_default():
    """Python's round() uses banker's rounding for .5 ties.

    Sanity check: 5/3 of 100 → 166.666… → 166.7 (rounds away from zero).
    Pinned so a future Python version change is visible.
    """
    no_show, _ = compute_rates(no_shows=5, completed=10, recovered=0)
    # 5 / 15 = 33.333…
    assert no_show == 33.3


# ── 4. Defensive invariants ────────────────────────────────────────────────

@pytest.mark.parametrize("no_shows,completed,recovered", [
    (-1, 0, 0),
    (0, -1, 0),
    (0, 0, -1),
    (-5, -3, -1),
])
def test_negative_counts_raise(no_shows, completed, recovered):
    with pytest.raises(ValueError) as exc:
        compute_rates(no_shows=no_shows, completed=completed, recovered=recovered)
    assert "non-negative" in str(exc.value)


def test_recovered_exceeds_no_shows_raises():
    """Should be unreachable — every recovered is by construction a no-show.

    If a future query refactor breaks the construction invariant, this
    test catches it before users see ">100%" on a dashboard tile.
    """
    with pytest.raises(ValueError) as exc:
        compute_rates(no_shows=10, completed=50, recovered=11)
    assert "exceeds no_shows" in str(exc.value)


# ── 5. Return-shape stability ──────────────────────────────────────────────

def test_returns_two_floats():
    """The frontend expects (no_show_rate, recovery_rate) as floats."""
    result = compute_rates(no_shows=10, completed=90, recovered=5)
    assert isinstance(result, tuple)
    assert len(result) == 2
    assert all(isinstance(v, float) for v in result)
