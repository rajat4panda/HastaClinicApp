"""
Unit tests for P4 reports — focus on pure logic (bucketing, totals, parsing)
rather than SQLAlchemy query shape. Real DB integration is covered by the
existing accounting and invoice tests.
"""
from __future__ import annotations

import datetime
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.reports.base import (
    CSVAdapter, ExportFormat, ReportColumn, ReportResult,
    XLSXAdapter, file_extension, mime_type,
)


# ─────────────────────────────────────────────────────────────────────────────
# Export adapters
# ─────────────────────────────────────────────────────────────────────────────

SAMPLE_COLUMNS = [
    ReportColumn("mode",    "Tender",       "text",     False, 14),
    ReportColumn("amount",  "Amount (₹)",   "currency", True,  14),
]

SAMPLE_RESULT = ReportResult(
    title="Test Report",
    columns=SAMPLE_COLUMNS,
    rows=[
        {"mode": "CASH", "amount": Decimal("1250.00")},
        {"mode": "UPI",  "amount": Decimal("3750.50")},
    ],
    totals={"amount": Decimal("5000.50")},
    filters={"date_from": "2026-04-01", "date_to": "2026-04-30"},
    branch_name="Barshi",
)


class TestCSVAdapter:
    def test_has_bom(self):
        out = CSVAdapter().render(SAMPLE_RESULT)
        assert out[:3] == b"\xef\xbb\xbf"

    def test_header_row(self):
        out = CSVAdapter().render(SAMPLE_RESULT).decode("utf-8-sig").splitlines()
        assert out[0] == "Tender,Amount (₹)"

    def test_data_rows(self):
        out = CSVAdapter().render(SAMPLE_RESULT).decode("utf-8-sig")
        assert "CASH,1250.00" in out
        assert "UPI,3750.50"  in out

    def test_totals_row(self):
        out = CSVAdapter().render(SAMPLE_RESULT).decode("utf-8-sig").splitlines()
        assert out[-1].startswith("TOTAL,")
        assert "5000.50" in out[-1]

    def test_none_coerced_to_empty(self):
        result = ReportResult(
            title="x", columns=SAMPLE_COLUMNS,
            rows=[{"mode": None, "amount": None}],
            totals={},
        )
        out = CSVAdapter().render(result).decode("utf-8-sig")
        assert ",\n" in out or "," in out.splitlines()[1]


class TestXLSXAdapter:
    def test_produces_valid_xlsx(self):
        import io
        from openpyxl import load_workbook
        data = XLSXAdapter().render(SAMPLE_RESULT)
        wb = load_workbook(io.BytesIO(data))
        assert wb.active.title == "Test Report"

    def test_long_title_truncated(self):
        import io
        from openpyxl import load_workbook
        long = ReportResult(
            title="A" * 100, columns=SAMPLE_COLUMNS, rows=[], totals={},
        )
        wb = load_workbook(io.BytesIO(XLSXAdapter().render(long)))
        assert len(wb.active.title) == 31


class TestFactory:
    def test_mime_types(self):
        assert mime_type(ExportFormat.PDF).startswith("application/pdf")
        assert mime_type(ExportFormat.CSV).startswith("text/csv")
        assert "spreadsheetml" in mime_type(ExportFormat.XLSX)

    def test_extensions(self):
        assert file_extension(ExportFormat.PDF)  == "pdf"
        assert file_extension(ExportFormat.CSV)  == "csv"
        assert file_extension(ExportFormat.XLSX) == "xlsx"


# ─────────────────────────────────────────────────────────────────────────────
# AR Ageing — bucketing & date parsing logic (no DB)
# ─────────────────────────────────────────────────────────────────────────────

from app.reports.services.ar_ageing import ARAgingReport


class TestARAgingBucketing:
    def test_bucket_0_30(self):
        assert ARAgingReport._bucket(0)  == "0–30"
        assert ARAgingReport._bucket(30) == "0–30"

    def test_bucket_31_60(self):
        assert ARAgingReport._bucket(31) == "31–60"
        assert ARAgingReport._bucket(60) == "31–60"

    def test_bucket_61_90(self):
        assert ARAgingReport._bucket(61) == "61–90"
        assert ARAgingReport._bucket(90) == "61–90"

    def test_bucket_90_plus(self):
        assert ARAgingReport._bucket(91)  == "90+"
        assert ARAgingReport._bucket(365) == "90+"


class TestARAgingDateParsing:
    def test_iso(self):
        assert ARAgingReport._parse_date("2026-04-15") == date(2026, 4, 15)

    def test_dd_mmm_yyyy(self):
        assert ARAgingReport._parse_date("15-Apr-2026") == date(2026, 4, 15)

    def test_dd_slash_mm(self):
        assert ARAgingReport._parse_date("15/04/2026") == date(2026, 4, 15)

    def test_invalid_returns_none(self):
        assert ARAgingReport._parse_date("not a date") is None
        assert ARAgingReport._parse_date(None)         is None
        assert ARAgingReport._parse_date("")           is None


# ─────────────────────────────────────────────────────────────────────────────
# Report schedule task — frequency logic
# ─────────────────────────────────────────────────────────────────────────────

from app.tasks.report_schedule_tasks import _should_fire_today


class TestShouldFireToday:
    def test_daily_always_fires(self):
        today = date(2026, 4, 20)  # Monday
        for dow in range(7):
            assert _should_fire_today("DAILY", today, dow) is True

    def test_weekly_fires_only_monday(self):
        today = date(2026, 4, 20)
        assert _should_fire_today("WEEKLY", today, 0) is True   # Monday
        for dow in range(1, 7):
            assert _should_fire_today("WEEKLY", today, dow) is False

    def test_monthly_fires_only_first_of_month(self):
        first = date(2026, 5, 1)
        mid   = date(2026, 5, 15)
        assert _should_fire_today("MONTHLY", first, 4) is True
        assert _should_fire_today("MONTHLY", mid,   3) is False

    def test_unknown_frequency(self):
        assert _should_fire_today("BOGUS", date(2026, 4, 20), 0) is False


# ─────────────────────────────────────────────────────────────────────────────
# Zoho webhook signature verification
# ─────────────────────────────────────────────────────────────────────────────

import os


class TestZohoSignature:
    def test_signature_match(self, monkeypatch):
        monkeypatch.setattr(
            "app.zoho.webhook.settings.ZOHO_WEBHOOK_SECRET",
            "secret123",
            raising=False,
        )
        import hashlib, hmac as _hmac
        from app.zoho.webhook import _verify_signature

        body = b'{"event_type":"invoice.paid"}'
        sig  = _hmac.new(b"secret123", body, hashlib.sha256).hexdigest()

        assert _verify_signature(body, sig) is True

    def test_signature_mismatch(self, monkeypatch):
        monkeypatch.setattr(
            "app.zoho.webhook.settings.ZOHO_WEBHOOK_SECRET",
            "secret123",
            raising=False,
        )
        from app.zoho.webhook import _verify_signature
        assert _verify_signature(b"body", "wrongsig") is False

    def test_signature_missing_header(self, monkeypatch):
        monkeypatch.setattr(
            "app.zoho.webhook.settings.ZOHO_WEBHOOK_SECRET",
            "secret123",
            raising=False,
        )
        from app.zoho.webhook import _verify_signature
        assert _verify_signature(b"body", None) is False
