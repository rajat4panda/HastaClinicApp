"""
Tests for the report export-adapter helpers (P4-14).

The existing ``tests/unit/reports/test_p4_reports.py`` covers CSV and
XLSX at the render-a-whole-report level. This file drills down to the
small utility methods that the adapters reuse — ``_coerce``, ``_val``,
and the format/extension/mime-type lookup tables. These are the
functions most likely to silently corrupt an export on a Python or
openpyxl version bump.
"""
from __future__ import annotations

import datetime
from datetime import date, datetime as dt
from decimal import Decimal

import pytest

from app.reports.base import (
    CSVAdapter,
    ExportFormat,
    XLSXAdapter,
    file_extension,
    get_adapter,
    mime_type,
)


class TestCSVCoerce:
    """``CSVAdapter._coerce`` normalises each value to a CSV-safe string.

    The DictWriter that wraps it doesn't tolerate None / Decimal /
    date without serialising surprises, so every type that reaches a
    report row needs explicit handling.
    """

    def test_none_becomes_empty_string(self):
        assert CSVAdapter._coerce({"x": None}) == {"x": ""}

    def test_decimal_becomes_string(self):
        out = CSVAdapter._coerce({"amt": Decimal("1234.56")})
        assert out == {"amt": "1234.56"}
        # Critical: not the float, not scientific notation.
        assert isinstance(out["amt"], str)

    def test_decimal_preserves_trailing_zeros(self):
        # Accountants care about "100.00" vs "100" — pin that str(Decimal)
        # doesn't strip them.
        assert CSVAdapter._coerce({"x": Decimal("100.00")}) == {"x": "100.00"}

    def test_date_becomes_iso_string(self):
        assert CSVAdapter._coerce(
            {"d": date(2026, 4, 20)}
        ) == {"d": "2026-04-20"}

    def test_datetime_becomes_iso_string(self):
        result = CSVAdapter._coerce({"d": dt(2026, 4, 20, 9, 30, 0)})
        assert result["d"].startswith("2026-04-20T09:30")

    def test_strings_pass_through(self):
        assert CSVAdapter._coerce({"x": "hello"}) == {"x": "hello"}

    def test_numbers_pass_through(self):
        assert CSVAdapter._coerce({"n": 42, "f": 3.14}) == {"n": 42, "f": 3.14}

    def test_multiple_keys_coerced_independently(self):
        out = CSVAdapter._coerce({
            "mode":    "CASH",
            "amount":  Decimal("100.00"),
            "date":    date(2026, 4, 20),
            "missing": None,
        })
        assert out == {
            "mode":    "CASH",
            "amount":  "100.00",
            "date":    "2026-04-20",
            "missing": "",
        }


class TestXLSXVal:
    """``XLSXAdapter._val`` prepares a raw value for openpyxl Cell.value."""

    def test_none_becomes_empty_string(self):
        assert XLSXAdapter._val(None, "text") == ""

    def test_decimal_becomes_float(self):
        # openpyxl stores numbers as float; Decimal would come out as a
        # string cell. Pin the conversion so a future refactor can't
        # slip back to storing Decimal.
        out = XLSXAdapter._val(Decimal("1234.56"), "currency")
        assert out == 1234.56
        assert isinstance(out, float)

    def test_percent_divides_by_100(self):
        # Excel's percent format expects 0.15, not 15. Our data layer
        # passes 15 (a percent-as-number); the adapter compensates.
        assert XLSXAdapter._val(15,   "percent") == 0.15
        assert XLSXAdapter._val(15.5, "percent") == 0.155

    def test_percent_on_non_numeric_passes_through(self):
        # Report data can contain "N/A" in a percent column. Leave it alone.
        assert XLSXAdapter._val("N/A", "percent") == "N/A"

    def test_text_values_pass_through(self):
        assert XLSXAdapter._val("CASH", "text") == "CASH"

    @pytest.mark.parametrize("val", [0, 1, 100, -5])
    def test_ints_pass_through_for_number_format(self, val: int):
        assert XLSXAdapter._val(val, "number") == val


class TestAdapterFactory:
    """Three adapters, three mime types, three extensions — kept in sync."""

    def test_get_adapter_returns_csv_for_csv(self):
        from app.reports.base import CSVAdapter as C
        assert isinstance(get_adapter(ExportFormat.CSV), C)

    def test_get_adapter_returns_xlsx_for_xlsx(self):
        from app.reports.base import XLSXAdapter as X
        assert isinstance(get_adapter(ExportFormat.XLSX), X)

    def test_get_adapter_returns_pdf_for_pdf(self):
        from app.reports.base import PDFAdapter as P
        assert isinstance(get_adapter(ExportFormat.PDF), P)

    @pytest.mark.parametrize("fmt,expected", [
        (ExportFormat.CSV,  "text/csv; charset=utf-8"),
        (ExportFormat.XLSX, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        (ExportFormat.PDF,  "application/pdf"),
    ])
    def test_mime_types_are_correct(self, fmt: ExportFormat, expected: str):
        assert mime_type(fmt) == expected

    @pytest.mark.parametrize("fmt,expected", [
        (ExportFormat.CSV,  "csv"),
        (ExportFormat.XLSX, "xlsx"),
        (ExportFormat.PDF,  "pdf"),
    ])
    def test_file_extensions_match_formats(self, fmt: ExportFormat, expected: str):
        assert file_extension(fmt) == expected

    def test_export_format_values_match_uppercase_convention(self):
        # The enum uses uppercase values ("PDF", "CSV", "XLSX") and the
        # factory lowercases them on the way out via
        # ``file_extension(fmt) == fmt.value.lower()``. If this test
        # fails, either the enum changed case or ``file_extension`` is
        # no longer routing through ``.lower()`` — either needs a
        # deliberate decision, not a silent flip.
        for fmt in ExportFormat:
            assert fmt.value == fmt.value.upper()
            assert file_extension(fmt) == fmt.value.lower()
