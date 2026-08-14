"""Unit tests for ``group_by_supplier`` (P5-05).

The grouping decides how many DRAFT POs are created. A regression here
either creates one mega-PO with mixed suppliers (impossible to send)
or fragments items that should be one PO into several. Both are
visible operational bugs.
"""
from __future__ import annotations

from types import SimpleNamespace

from app.services.po_draft_service import (
    UNASSIGNED_SUPPLIER,
    group_by_supplier,
)


def _item(name: str, supplier: str | None) -> SimpleNamespace:
    return SimpleNamespace(name=name, supplier_contact=supplier)


# ── 1. Happy path — three suppliers ────────────────────────────────────────

def test_groups_by_supplier_contact():
    items = [
        _item("Botox 100u", "Allergan India"),
        _item("Filler X",   "Galderma"),
        _item("Filler Y",   "Galderma"),       # same supplier
        _item("Cleanser",   "Allergan India"), # back to first
        _item("Sunscreen",  "Cetaphil"),
    ]
    groups = group_by_supplier(items)

    assert set(groups.keys()) == {
        "Allergan India", "Galderma", "Cetaphil",
    }
    assert len(groups["Allergan India"]) == 2
    assert len(groups["Galderma"])       == 2
    assert len(groups["Cetaphil"])       == 1


def test_grouping_preserves_order_within_supplier():
    """Order within each group matters for the manager's review — the
    items appear in the PO line list in this order. Pinned so a future
    refactor that uses a set somewhere doesn't shuffle them."""
    items = [
        _item("Item A", "Galderma"),
        _item("Item B", "Galderma"),
        _item("Item C", "Galderma"),
    ]
    groups = group_by_supplier(items)
    assert [i.name for i in groups["Galderma"]] == ["Item A", "Item B", "Item C"]


# ── 2. Unassigned bucket ───────────────────────────────────────────────────

def test_null_supplier_goes_to_unassigned():
    items = [_item("Mystery item", None)]
    groups = group_by_supplier(items)
    assert UNASSIGNED_SUPPLIER in groups
    assert len(groups[UNASSIGNED_SUPPLIER]) == 1


def test_empty_string_supplier_goes_to_unassigned():
    """Empty string is operator data-quality, not a real supplier."""
    items = [_item("Mystery item", "")]
    groups = group_by_supplier(items)
    assert UNASSIGNED_SUPPLIER in groups
    assert "" not in groups
    assert len(groups[UNASSIGNED_SUPPLIER]) == 1


def test_whitespace_supplier_goes_to_unassigned():
    """A supplier of '   ' is the same data-quality story as empty."""
    items = [_item("Mystery item", "   ")]
    groups = group_by_supplier(items)
    assert UNASSIGNED_SUPPLIER in groups
    assert "   " not in groups


def test_unassigned_bucket_aggregates_all_null_suppliers():
    """Multiple items with NULL supplier all end up in one group, not
    in N separate groups keyed on the empty string."""
    items = [
        _item("Item 1", None),
        _item("Item 2", ""),
        _item("Item 3", "   "),
    ]
    groups = group_by_supplier(items)
    assert list(groups.keys()) == [UNASSIGNED_SUPPLIER]
    assert len(groups[UNASSIGNED_SUPPLIER]) == 3


# ── 3. Mixed assigned + unassigned ─────────────────────────────────────────

def test_mixed_groups_keep_real_suppliers_separate_from_unassigned():
    items = [
        _item("Botox",     "Allergan India"),
        _item("Mystery",   None),
        _item("Filler",    "Galderma"),
    ]
    groups = group_by_supplier(items)
    assert set(groups.keys()) == {
        "Allergan India", "Galderma", UNASSIGNED_SUPPLIER,
    }
    assert len(groups[UNASSIGNED_SUPPLIER]) == 1


# ── 4. Edge cases ──────────────────────────────────────────────────────────

def test_empty_input_returns_empty_dict():
    assert group_by_supplier([]) == {}


def test_supplier_with_leading_trailing_whitespace_is_normalised():
    """' Allergan ' should match 'Allergan' — manager data-entry
    typos shouldn't fragment a single supplier into two groups."""
    items = [
        _item("A", "Allergan India"),
        _item("B", "  Allergan India  "),  # extra spaces
    ]
    groups = group_by_supplier(items)
    assert "Allergan India" in groups
    assert len(groups["Allergan India"]) == 2


def test_case_sensitivity_is_preserved():
    """'allergan' and 'Allergan' are kept separate — case-folding is a
    separate normalisation choice that operators may not want.
    Pinning the current behaviour explicitly.
    """
    items = [
        _item("A", "allergan india"),
        _item("B", "Allergan India"),
    ]
    groups = group_by_supplier(items)
    # Two distinct keys, not one.
    assert len(groups) == 2
