"""
Unit tests — FixtureAdapter (S6).

The fixture adapter is the demo + test foundation. These tests prove:

  - list_campaigns returns the three canonical fixture campaigns
  - fetch_spend produces (n_days × n_campaigns) rows
  - Determinism — same account ID always produces the same numbers
  - Numbers are sensible (positive spend, plausible CTRs)
  - fetch_spend rejects a backwards date range
"""
from __future__ import annotations

import datetime
from decimal import Decimal

import pytest

from app.integrations.ad_platforms.fixture import FixtureAdapter


def test_list_campaigns_returns_three_canonical():
    a = FixtureAdapter("test-account")
    rows = a.list_campaigns()
    assert len(rows) == 3
    names = sorted(r.name for r in rows)
    assert names == [
        "brand_awareness_2025",
        "laser_promo_summer_2025",
        "weight_loss_lookalike",
    ]


def test_fetch_spend_row_count_matches_window():
    a = FixtureAdapter("test-account")
    since = datetime.date(2026, 5, 1)
    until = datetime.date(2026, 5, 7)   # 7 days × 3 campaigns = 21 rows
    rows = a.fetch_spend(since=since, until=until)
    assert len(rows) == 21


def test_fetch_spend_one_day():
    a = FixtureAdapter("test-account")
    same_day = datetime.date(2026, 5, 1)
    rows = a.fetch_spend(since=same_day, until=same_day)
    assert len(rows) == 3   # 1 day × 3 campaigns
    assert all(r.spend_date == same_day for r in rows)


def test_determinism_same_account_same_numbers():
    """Same external_account_id => identical spend numbers across instances.
    Demo continuity + test stability depend on this."""
    a1 = FixtureAdapter("clinic-demo-1")
    a2 = FixtureAdapter("clinic-demo-1")
    since = datetime.date(2026, 5, 1)
    until = datetime.date(2026, 5, 3)
    rows1 = a1.fetch_spend(since=since, until=until)
    rows2 = a2.fetch_spend(since=since, until=until)
    assert [r.spend for r in rows1] == [r.spend for r in rows2]
    assert [r.impressions for r in rows1] == [r.impressions for r in rows2]


def test_determinism_different_account_different_numbers():
    """Different account IDs should give different RNG seeds.
    Without this, two accounts in the same DB would show identical
    fixture spend, which makes the demo look fake."""
    a1 = FixtureAdapter("clinic-A")
    a2 = FixtureAdapter("clinic-B")
    same_day = datetime.date(2026, 5, 1)
    s1 = a1.fetch_spend(since=same_day, until=same_day)
    s2 = a2.fetch_spend(since=same_day, until=same_day)
    # Not all 3 campaigns can collide; we expect at least one mismatch.
    assert [r.spend for r in s1] != [r.spend for r in s2]


def test_numbers_are_sensible():
    """Spend > 0, clicks ≤ impressions, plausible CTR (< 20%)."""
    a = FixtureAdapter("smoke")
    rows = a.fetch_spend(
        since=datetime.date(2026, 5, 1),
        until=datetime.date(2026, 5, 1),
    )
    for r in rows:
        assert r.spend > Decimal(0)
        assert r.clicks >= 0
        assert r.impressions >= r.clicks
        # CTR sanity: real ad campaigns are 0.5% – 5%, fixtures shouldn't
        # be wildly outside that.
        if r.impressions > 0:
            ctr = r.clicks / r.impressions
            assert 0 <= ctr < 0.20, f"unrealistic CTR {ctr:.3f}"


def test_backwards_range_raises():
    a = FixtureAdapter("smoke")
    with pytest.raises(ValueError):
        a.fetch_spend(
            since=datetime.date(2026, 5, 10),
            until=datetime.date(2026, 5, 1),
        )


def test_external_campaign_ids_stable():
    """The unique constraint on (account, external_campaign_id) depends
    on fixture campaigns having stable IDs across sync runs."""
    a1 = FixtureAdapter("acct")
    a2 = FixtureAdapter("acct")
    ids1 = sorted(c.external_id for c in a1.list_campaigns())
    ids2 = sorted(c.external_id for c in a2.list_campaigns())
    assert ids1 == ids2
    assert ids1 == ["fixture-1001", "fixture-1002", "fixture-1003"]
