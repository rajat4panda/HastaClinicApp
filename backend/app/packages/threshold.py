"""Package threshold detection (P5-06).

Pure helper that decides whether a session-redemption event has *just
crossed* the 80% threshold. The crossing semantics matter because:

- Publishing on every redemption past 80% would generate one event per
  redemption (5 of 6, then 6 of 6) — flooding the bus and producing
  N upsell messages instead of one.
- Publishing on absolute percentage ("is the package at >=80% used?")
  has the same problem.

The right rule: publish exactly when this redemption is the one that
*first* takes the package over the line. That's the natural one-shot
trigger.

This module is deliberately a pure function and its constants — no DB,
no models. The package service imports and calls it inline, and the
tests pin the boundary cases without touching anything else.
"""
from __future__ import annotations

from decimal import Decimal


# Single source of truth. Exposed so tests can import it instead of
# hardcoding 0.80 in two places.
UPSELL_THRESHOLD_PCT = Decimal("80.00")


def crosses_upsell_threshold(
    sessions_used_before: int,
    sessions_used_after:  int,
    sessions_total:       int,
    *,
    threshold_pct: Decimal = UPSELL_THRESHOLD_PCT,
) -> bool:
    """True if this redemption is the one that first reaches threshold_pct.

    Semantics:
      - Before this redemption the package was below threshold.
      - After this redemption the package is at or above threshold.

    Defensive on inputs:
      - sessions_total <= 0 returns False (degenerate package config —
        upselling a zero-session package makes no sense).
      - Negative session counts return False (data corruption guard).
      - sessions_used_after <= sessions_used_before returns False
        (a non-redemption can't cross the threshold).

    Why Decimal for the threshold
    -----------------------------
    The DB column ``percent_used_at_trigger`` is NUMERIC(5,2). Using
    Decimal everywhere keeps the comparison exact and matches the
    column type — no float-vs-Decimal silliness when an analyst pulls
    the report.
    """
    if sessions_total <= 0:
        return False
    if sessions_used_before < 0 or sessions_used_after < 0:
        return False
    if sessions_used_after <= sessions_used_before:
        return False

    pct_before = (Decimal(sessions_used_before) * Decimal(100)
                  / Decimal(sessions_total))
    pct_after  = (Decimal(sessions_used_after)  * Decimal(100)
                  / Decimal(sessions_total))

    return pct_before < threshold_pct and pct_after >= threshold_pct


def percent_used(
    sessions_used: int, sessions_total: int,
) -> Decimal:
    """Compute used-percent as a 2-decimal Decimal.

    Returns 0.00 when ``sessions_total`` is 0 (no division by zero).
    Used by the handler to populate ``percent_used_at_trigger``; pinned
    here so the publisher and the audit row see the same number.
    """
    if sessions_total <= 0:
        return Decimal("0.00")
    pct = Decimal(sessions_used) * Decimal(100) / Decimal(sessions_total)
    return pct.quantize(Decimal("0.01"))
