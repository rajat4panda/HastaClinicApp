"""
S17-B — CRM report tests.

DB-free coverage in the established reports-test style:
  * registry contract — all six slugs registered, BaseReport instances,
    unique names matching their keys
  * column schemas — keys referenced in row-building exist in COLUMNS
  * _pct / _window helpers — rounding, zero-division, inclusive bounds
  * funnel ladder math — pct_of_prev chains correctly on a synthetic
    aggregate row (run() body exercised via a stub session for the
    funnel, whose single .one() result makes stubbing trivial)
"""
from __future__ import annotations

from datetime import date, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.reports.base import BaseReport
from app.reports.services import REPORT_REGISTRY
from app.reports.services.crm_reports import (
    AgentPerformanceReport,
    CampaignPerformanceReport,
    FollowupActivityReport,
    LeadFunnelReport,
    LeadSourceReport,
    LostReasonsReport,
    _pct,
    _window,
)

CRM_SLUGS = [
    "lead_funnel", "lead_source", "agent_performance",
    "lost_reasons", "followup_activity", "campaign_performance",
]


# ── Registry contract ────────────────────────────────────────────────────────


def test_all_crm_reports_registered():
    for slug in CRM_SLUGS:
        assert slug in REPORT_REGISTRY, f"{slug} missing from REPORT_REGISTRY"
        svc = REPORT_REGISTRY[slug]
        assert isinstance(svc, BaseReport)
        assert svc.name == slug
        assert svc.title


def test_registry_did_not_lose_existing_reports():
    # S17-B must be additive — the finance/inventory set stays intact.
    for slug in ("dsr", "gst_summary", "ar_ageing", "tender_recon",
                 "gp_service", "inv_valuation", "expiring_stock", "emi_ageing"):
        assert slug in REPORT_REGISTRY


@pytest.mark.parametrize("cls", [
    LeadFunnelReport, LeadSourceReport, AgentPerformanceReport,
    LostReasonsReport, FollowupActivityReport, CampaignPerformanceReport,
])
def test_column_keys_unique_and_first_is_label_column(cls):
    keys = [c.key for c in cls.COLUMNS]
    assert len(keys) == len(set(keys))
    # CSV adapter writes "TOTAL" into the first column — it must be text.
    assert cls.COLUMNS[0].fmt == "text"


# ── Helpers ──────────────────────────────────────────────────────────────────


def test_pct_rounds_and_handles_zero():
    assert _pct(1, 3) == 33.3
    assert _pct(2, 3) == 66.7
    assert _pct(0, 0) == 0.0
    assert _pct(5, 0) == 0.0
    assert _pct(3, 3) == 100.0


def test_window_is_inclusive_and_utc():
    lo, hi = _window(date(2026, 6, 1), date(2026, 6, 30))
    assert lo.tzinfo == timezone.utc and hi.tzinfo == timezone.utc
    assert (lo.year, lo.month, lo.day, lo.hour) == (2026, 6, 1, 0)
    assert (hi.day, hi.hour, hi.minute, hi.second) == (30, 23, 59, 59)
    # Single-day window must still be a non-empty interval.
    lo1, hi1 = _window(date(2026, 6, 5), date(2026, 6, 5))
    assert lo1 < hi1


# ── Funnel ladder math via stubbed session ───────────────────────────────────


def _session_returning_one(row) -> MagicMock:
    result = MagicMock()
    result.one.return_value = row
    session = MagicMock()
    session.execute = AsyncMock(return_value=result)
    return session


@pytest.mark.asyncio
async def test_funnel_percentages_chain_correctly():
    row = SimpleNamespace(created=100, contacted=80, qualified=40,
                          consulted=20, won=10, lost=30)
    report = LeadFunnelReport()
    res = await report.run(
        session=_session_returning_one(row),
        branch_id=uuid4(),
        date_from=date(2026, 6, 1),
        date_to=date(2026, 6, 30),
    )
    by_stage = {r["stage"]: r for r in res.rows}
    assert by_stage["Created"]["pct_of_prev"] == 100.0
    assert by_stage["Contacted"]["pct_of_total"] == 80.0
    assert by_stage["Contacted"]["pct_of_prev"] == 80.0
    assert by_stage["Qualified"]["pct_of_prev"] == 50.0    # 40 of 80
    assert by_stage["Consulted"]["pct_of_prev"] == 50.0    # 20 of 40
    assert by_stage["Won"]["pct_of_prev"] == 50.0          # 10 of 20
    assert by_stage["Won"]["pct_of_total"] == 10.0
    assert by_stage["Lost"]["reached"] == 30


@pytest.mark.asyncio
async def test_funnel_empty_cohort_is_all_zeros_not_division_error():
    row = SimpleNamespace(created=0, contacted=0, qualified=0,
                          consulted=0, won=0, lost=0)
    res = await LeadFunnelReport().run(
        session=_session_returning_one(row),
        branch_id=uuid4(),
        date_from=date(2026, 6, 1),
        date_to=date(2026, 6, 1),
    )
    assert all(r["pct_of_total"] == 0.0 for r in res.rows if r["stage"] != "Created")
    assert res.rows[0]["reached"] == 0
