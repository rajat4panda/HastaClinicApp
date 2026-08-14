"""Unit tests for invoice GST split — P1-10."""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.billing.service import _calc_item


def _line(quantity=1, unitPrice="100.00", discountPct="0", gstPct="18"):
    return SimpleNamespace(
        quantity=quantity, unitPrice=unitPrice,
        discountPct=discountPct, gstPct=gstPct,
    )


@pytest.mark.parametrize(
    "gst_pct,expected_gst,expected_cgst,expected_sgst",
    [
        ("5",  "5.00",  "2.50",  "2.50"),
        ("12", "12.00", "6.00",  "6.00"),
        ("18", "18.00", "9.00",  "9.00"),
        ("28", "28.00", "14.00", "14.00"),
    ],
)
def test_gst_split_on_100_rupee_line(gst_pct, expected_gst, expected_cgst, expected_sgst):
    result = _calc_item(_line(quantity=1, unitPrice="100.00", gstPct=gst_pct))
    assert result["cgst"]    == Decimal(expected_cgst)
    assert result["sgst"]    == Decimal(expected_sgst)
    assert result["cgst"] + result["sgst"] == Decimal(expected_gst)
    assert result["total"]   == Decimal("100.00") + Decimal(expected_gst)
    assert result["igst"]    == Decimal("0.00")


def test_zero_gst_rate_yields_zero_tax():
    result = _calc_item(_line(quantity=1, unitPrice="250.00", gstPct="0"))
    assert result["cgst"]  == Decimal("0.00")
    assert result["sgst"]  == Decimal("0.00")
    assert result["igst"]  == Decimal("0.00")
    assert result["total"] == Decimal("250.00")


def test_discount_applied_before_gst():
    """₹1000 @ 18% with 10% discount: taxable = 900, GST = 162, total = 1062."""
    result = _calc_item(_line(
        quantity=1, unitPrice="1000.00", discountPct="10", gstPct="18",
    ))
    assert result["gross"]        == Decimal("1000.00")
    assert result["discount_amt"] == Decimal("100.00")
    assert result["taxable"]      == Decimal("900.00")
    assert result["cgst"]         == Decimal("81.00")
    assert result["sgst"]         == Decimal("81.00")
    assert result["total"]        == Decimal("1062.00")


def test_odd_paisa_split_preserves_total():
    result = _calc_item(_line(quantity=1, unitPrice="333.00", gstPct="5"))
    gst_total = Decimal("333.00") * Decimal("5") / Decimal("100")
    assert result["cgst"] + result["sgst"] == gst_total.quantize(Decimal("0.01"))
    assert result["total"] == Decimal("333.00") + (result["cgst"] + result["sgst"])


def test_quantity_greater_than_one():
    result = _calc_item(_line(quantity=3, unitPrice="100.00", gstPct="18"))
    assert result["gross"]   == Decimal("300.00")
    assert result["taxable"] == Decimal("300.00")
    assert result["cgst"]    == Decimal("27.00")
    assert result["sgst"]    == Decimal("27.00")
    assert result["total"]   == Decimal("354.00")
