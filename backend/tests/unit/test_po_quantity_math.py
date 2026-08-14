"""Unit tests for ``compute_suggested_quantity`` (P5-05).

The pure helper that decides how much to order. Every regression
here lands as a wrong number on a real PO going to a real supplier
— so the rules are pinned explicitly with the formula reasoning
written into the case names.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.services.po_draft_service import compute_suggested_quantity


# ── 1. Refill-to-2x-reorder formula (no max_stock) ─────────────────────────

def test_refills_to_double_reorder_when_no_max():
    """current=10, reorder=50 → target = 2 × 50 = 100 → order 90."""
    qty = compute_suggested_quantity(
        current_stock = Decimal("10"),
        reorder_level = Decimal("50"),
        max_stock     = None,
    )
    assert qty == Decimal("90.00")


def test_at_par_orders_one_full_par_level():
    """current=50, reorder=50 → target=100 → order 50.

    Edge case: stock is exactly at the reorder level. The sweep should
    refill rather than wait for the next dip.
    """
    qty = compute_suggested_quantity(
        current_stock = Decimal("50"),
        reorder_level = Decimal("50"),
        max_stock     = None,
    )
    assert qty == Decimal("50.00")


def test_zero_stock_orders_full_target():
    """current=0, reorder=20 → target=40 → order 40."""
    qty = compute_suggested_quantity(
        current_stock = Decimal("0"),
        reorder_level = Decimal("20"),
        max_stock     = None,
    )
    assert qty == Decimal("40.00")


# ── 2. Refill-to-max formula (max_stock present) ───────────────────────────

def test_refills_to_max_when_set():
    """max_stock takes priority — refill to capacity, not to 2× reorder."""
    qty = compute_suggested_quantity(
        current_stock = Decimal("15"),
        reorder_level = Decimal("50"),
        max_stock     = Decimal("200"),    # higher than 2×reorder
    )
    assert qty == Decimal("185.00")


def test_max_below_2x_reorder_is_respected():
    """Operator policy: max=80 even though 2×reorder=100. Honour max.

    A storage capacity may genuinely be below twice the reorder level
    (cold-chain limits, shelf space). The operator's max wins.
    """
    qty = compute_suggested_quantity(
        current_stock = Decimal("10"),
        reorder_level = Decimal("50"),
        max_stock     = Decimal("80"),
    )
    assert qty == Decimal("70.00")


# ── 3. Defensive clipping ──────────────────────────────────────────────────

def test_negative_result_clips_to_zero():
    """Stock somehow above max (data fix, transfer in). Don't suggest a
    negative order."""
    qty = compute_suggested_quantity(
        current_stock = Decimal("250"),
        reorder_level = Decimal("50"),
        max_stock     = Decimal("200"),
    )
    assert qty == Decimal("0")


def test_above_2x_reorder_with_no_max_clips_to_zero():
    qty = compute_suggested_quantity(
        current_stock = Decimal("150"),
        reorder_level = Decimal("50"),
        max_stock     = None,
    )
    assert qty == Decimal("0")


def test_zero_reorder_returns_zero():
    """Item with no reorder policy (reorder_level=0) — caller filters
    these out, but a defensive zero beats a misleading large number."""
    qty = compute_suggested_quantity(
        current_stock = Decimal("5"),
        reorder_level = Decimal("0"),
        max_stock     = None,
    )
    assert qty == Decimal("0")


# ── 4. Quantization ────────────────────────────────────────────────────────

def test_result_is_quantized_to_two_decimals():
    """All inventory math in the codebase uses 2-decimal rupees /
    units. Pin that here."""
    qty = compute_suggested_quantity(
        current_stock = Decimal("3.333"),
        reorder_level = Decimal("10"),
        max_stock     = None,
    )
    # 2×10 - 3.333 = 16.667 → quantized to 16.67 (HALF_UP)
    assert qty == Decimal("16.67")


def test_rounds_half_up():
    """0.5 boundary: 2×100 - 99.875 = 100.125 → 100.13 (HALF_UP)."""
    qty = compute_suggested_quantity(
        current_stock = Decimal("99.875"),
        reorder_level = Decimal("100"),
        max_stock     = None,
    )
    assert qty == Decimal("100.13")


# ── 5. Decimal-vs-float discipline ─────────────────────────────────────────

def test_returns_decimal_not_float():
    """The DB column is NUMERIC; passing a float through SQLAlchemy
    causes precision drift on round-trip. Caller should always get a
    Decimal back."""
    qty = compute_suggested_quantity(
        current_stock = Decimal("10"),
        reorder_level = Decimal("50"),
        max_stock     = None,
    )
    assert isinstance(qty, Decimal)
