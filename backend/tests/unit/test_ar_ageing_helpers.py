"""
Tests for the AR-ageing report's pure helpers (P4-14).

``ARAgingReport._bucket`` assigns an overdue age to one of four string
buckets. ``ARAgingReport._parse_date`` handles the four date shapes the
current schema allows (``Invoice.invoice_date`` is stored as
``String(20)`` rather than a native ``date`` column).

Both are pure functions: no DB, no I/O, no fixtures. Pinning them here
means every future change to the bucket edges or date-format whitelist
has to update a test explicitly — so an accounting-team request to
move "late" to 45 days can't silently pass without the audit trail.
"""
from __future__ import annotations

import datetime
from datetime import date

import pytest

from app.reports.services.ar_ageing import ARAgingReport


class TestBucket:
    """Exact boundary semantics matter — every edge is a separate case."""

    @pytest.mark.parametrize("days,expected", [
        (0,   "0–30"),
        (1,   "0–30"),
        (30,  "0–30"),      # inclusive upper bound
        (31,  "31–60"),
        (60,  "31–60"),
        (61,  "61–90"),
        (90,  "61–90"),
        (91,  "90+"),
        (365, "90+"),
        (10_000, "90+"),
    ])
    def test_bucket_assigns_correct_bucket(self, days: int, expected: str):
        assert ARAgingReport._bucket(days) == expected

    def test_negative_days_still_land_in_zero_to_thirty(self):
        # Negative days shouldn't happen in production (invoice_date is
        # always in the past) but if a clock-skew bug produces one we
        # want "not yet due" behaviour rather than "90+".
        assert ARAgingReport._bucket(-5) == "0–30"


class TestParseDate:
    @pytest.mark.parametrize("raw,expected", [
        ("2026-04-20",     date(2026, 4, 20)),
        ("20-Apr-2026",    date(2026, 4, 20)),
        ("20/04/2026",     date(2026, 4, 20)),
        ("20-04-2026",     date(2026, 4, 20)),
    ])
    def test_each_supported_format_parses(self, raw: str, expected: date):
        assert ARAgingReport._parse_date(raw) == expected

    @pytest.mark.parametrize("raw", [
        None,
        "",
        "not a date",
        "2026/04/20",        # slash-with-year-first is NOT in the whitelist
        "April 20, 2026",
        "32-Apr-2026",       # invalid day
        # Intentionally NOT included: "2026-4-20". Python's strptime
        # accepts single-digit months/days with '%Y-%m-%d' — so this
        # form actually parses successfully. If we want to reject
        # loose zero-padding we'd need a pre-regex, which nobody has
        # asked for yet.
    ])
    def test_unrecognised_forms_return_none(self, raw):
        assert ARAgingReport._parse_date(raw) is None

    def test_parse_result_is_a_date_not_datetime(self):
        # The rest of the report math relies on date arithmetic; a stray
        # datetime with a time component has bitten us before.
        result = ARAgingReport._parse_date("2026-04-20")
        assert isinstance(result, date)
        assert not isinstance(result, datetime.datetime)
