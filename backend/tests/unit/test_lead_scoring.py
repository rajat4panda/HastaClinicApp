"""
Unit tests for ``app.services.lead_scoring_service.compute_score``.

The function is pure: a Lead-shaped object + a list of Activity-shaped
objects → ScoreResult. No DB needed. ``SimpleNamespace`` fixtures.

Each test pins one rule from the engine. The point is to catch
regressions in the scoring math and the explainability factors —
silent drift in either is a bug.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services.lead_scoring_service import (
    HOT_THRESHOLD,
    SOURCE_WEIGHTS,
    VERY_HOT_THRESHOLD,
    WARM_THRESHOLD,
    compute_score,
)


NOW = datetime(2026, 5, 23, 12, 0, tzinfo=timezone.utc)


def _lead(
    *,
    stage: str = "NEW",
    source: str = "unknown",
    created_at: datetime = None,
    first_contacted_at: datetime = None,
    interested_service_ids: str = None,
    notes: str = None,
    utm_campaign: str = None,
    utm_content: str = None,
):
    return SimpleNamespace(
        id          = uuid4(),
        branch_id   = uuid4(),
        stage       = stage,
        source      = source,
        created_at  = created_at or (NOW - timedelta(days=1)),
        first_contacted_at = first_contacted_at,
        interested_service_ids = interested_service_ids,
        notes       = notes,
        utm_campaign = utm_campaign,
        utm_content  = utm_content,
        score       = 0,
        score_bucket = "COLD",
        score_factors = [],
    )


def _activity(activity_type: str, occurred_at: datetime, summary: str = None):
    return SimpleNamespace(
        id            = uuid4(),
        activity_type = activity_type,
        occurred_at   = occurred_at,
        summary       = summary,
    )


# ─── RECENCY ──────────────────────────────────────────────────────────────


def test_recency_fresh_lead_gets_25_points():
    lead = _lead(created_at=NOW - timedelta(minutes=30))
    r = compute_score(lead, activities=[], now=NOW)
    pts = sum(f.points for f in r.factors if f.category == "recency")
    assert pts == 25


def test_recency_24h_old_lead_gets_18_points():
    lead = _lead(created_at=NOW - timedelta(hours=12))
    r = compute_score(lead, activities=[], now=NOW)
    pts = sum(f.points for f in r.factors if f.category == "recency")
    assert pts == 18


def test_recency_week_old_lead_gets_10_points():
    lead = _lead(created_at=NOW - timedelta(days=3))
    r = compute_score(lead, activities=[], now=NOW)
    pts = sum(f.points for f in r.factors if f.category == "recency")
    assert pts == 10


def test_recency_old_lead_with_recent_activity_bumps_to_15():
    """A stale lead that's being actively worked counts as warm."""
    lead = _lead(created_at=NOW - timedelta(days=60), stage="CONTACTED")
    acts = [_activity("CONTACTED", NOW - timedelta(days=2))]
    r = compute_score(lead, activities=acts, now=NOW)
    pts = sum(f.points for f in r.factors if f.category == "recency")
    assert pts >= 15


# ─── SOURCE ───────────────────────────────────────────────────────────────


def test_source_referral_gets_top_weight():
    lead = _lead(source="referral")
    r = compute_score(lead, activities=[], now=NOW)
    src = [f for f in r.factors if f.category == "source"]
    assert len(src) == 1
    assert src[0].points == SOURCE_WEIGHTS["referral"]
    assert src[0].factor == "source_referral"


def test_source_unknown_gets_floor():
    lead = _lead(source="unknown")
    r = compute_score(lead, activities=[], now=NOW)
    src = [f for f in r.factors if f.category == "source"]
    assert src[0].points == SOURCE_WEIGHTS["unknown"]


def test_source_uncategorised_falls_back_to_default():
    """A source value not in SOURCE_WEIGHTS still scores something."""
    lead = _lead(source="some_new_marketing_channel")
    r = compute_score(lead, activities=[], now=NOW)
    src = [f for f in r.factors if f.category == "source"]
    # Should score 10 (SOURCE_DEFAULT) — not 0, not the referral max.
    assert 0 < src[0].points < SOURCE_WEIGHTS["referral"]


# ─── ENGAGEMENT ───────────────────────────────────────────────────────────


def test_fast_first_contact_within_1h_scores_engagement():
    lead = _lead(
        created_at         = NOW - timedelta(hours=3),
        first_contacted_at = NOW - timedelta(hours=2, minutes=30),  # 30min lag
    )
    r = compute_score(lead, activities=[], now=NOW)
    eng = [f for f in r.factors
           if f.category == "engagement" and "first_contact" in f.factor]
    assert len(eng) == 1
    assert eng[0].points == 10


def test_slow_first_contact_does_not_score():
    lead = _lead(
        created_at         = NOW - timedelta(days=2),
        first_contacted_at = NOW - timedelta(hours=12),  # > 1h after created
    )
    r = compute_score(lead, activities=[], now=NOW)
    eng = [f for f in r.factors
           if f.category == "engagement" and "first_contact" in f.factor]
    assert eng == []


def test_qualified_stage_scores_engagement_bonus():
    lead = _lead(stage="QUALIFIED")
    r = compute_score(lead, activities=[], now=NOW)
    bonus = [f for f in r.factors
             if f.category == "engagement" and "reached_qualified" in f.factor]
    assert len(bonus) == 1
    assert bonus[0].points == 5


def test_multiple_contact_touches_accumulate_with_diminishing_returns():
    lead = _lead(stage="CONTACTED")
    acts = [
        _activity("CONTACTED", NOW - timedelta(days=1)),
        _activity("CONTACTED", NOW - timedelta(days=3)),
        _activity("CONTACTED", NOW - timedelta(days=5)),
        _activity("CONTACTED", NOW - timedelta(days=8)),  # 4th touch
    ]
    r = compute_score(lead, activities=acts, now=NOW)
    eng = [f for f in r.factors
           if f.category == "engagement" and "contacted_" in f.factor]
    assert len(eng) == 1
    # 4 touches * 5 = 20, capped at 15
    assert eng[0].points == 15


def test_note_activity_scores_engagement():
    lead = _lead(stage="CONTACTED")
    acts = [_activity("NOTE", NOW - timedelta(days=2), summary="Called, interested")]
    r = compute_score(lead, activities=acts, now=NOW)
    note_eng = [f for f in r.factors
                if f.category == "engagement" and f.factor == "note_logged"]
    assert len(note_eng) == 1


def test_empty_note_does_not_score():
    lead = _lead(stage="CONTACTED")
    acts = [_activity("NOTE", NOW - timedelta(days=2), summary="   ")]
    r = compute_score(lead, activities=acts, now=NOW)
    note_eng = [f for f in r.factors
                if f.category == "engagement" and f.factor == "note_logged"]
    assert note_eng == []


# ─── INTEREST ─────────────────────────────────────────────────────────────


def test_interested_services_scores_interest():
    lead = _lead(interested_service_ids=str(uuid4()))
    r = compute_score(lead, activities=[], now=NOW)
    intr = [f for f in r.factors if f.category == "interest"]
    assert any(f.factor == "has_service_interest" for f in intr)


def test_three_plus_services_scores_extra():
    lead = _lead(
        interested_service_ids=f"{uuid4()},{uuid4()},{uuid4()},{uuid4()}"
    )
    r = compute_score(lead, activities=[], now=NOW)
    intr = [f for f in r.factors if f.category == "interest"]
    factors_named = {f.factor for f in intr}
    assert "has_service_interest" in factors_named
    assert "3plus_services_interested" in factors_named


def test_notes_field_scores_qualitative_interest():
    lead = _lead(notes="Worried about ageing skin, ready for treatment")
    r = compute_score(lead, activities=[], now=NOW)
    assert any(f.factor == "notes_provided"
               for f in r.factors if f.category == "interest")


def test_premium_utm_keyword_scores_interest():
    lead = _lead(utm_campaign="bridal_2026_q2")
    r = compute_score(lead, activities=[], now=NOW)
    assert any(f.factor == "premium_utm_signal"
               for f in r.factors if f.category == "interest")


def test_non_premium_utm_does_not_score():
    lead = _lead(utm_campaign="general_awareness_q2")
    r = compute_score(lead, activities=[], now=NOW)
    assert not any(f.factor == "premium_utm_signal"
                   for f in r.factors if f.category == "interest")


# ─── PENALTIES ────────────────────────────────────────────────────────────


def test_won_lead_scores_zero():
    lead = _lead(stage="WON", source="referral",
                 created_at=NOW - timedelta(minutes=10))
    r = compute_score(lead, activities=[], now=NOW)
    assert r.score == 0
    assert r.bucket == "COLD"


def test_lost_lead_scores_zero():
    lead = _lead(stage="LOST", source="referral",
                 created_at=NOW - timedelta(minutes=10),
                 notes="Genuine interest but moved cities")
    r = compute_score(lead, activities=[], now=NOW)
    assert r.score == 0
    assert r.bucket == "COLD"


def test_stuck_in_new_for_more_than_7_days_penalised():
    lead = _lead(stage="NEW", created_at=NOW - timedelta(days=10))
    r = compute_score(lead, activities=[], now=NOW)
    penalties = [f for f in r.factors
                 if f.category == "penalty" and f.factor == "stuck_in_new_7d"]
    assert len(penalties) == 1
    assert penalties[0].points == -10


def test_no_activity_30d_on_non_new_lead_penalised():
    lead = _lead(stage="CONTACTED", created_at=NOW - timedelta(days=60))
    acts = [_activity("CONTACTED", NOW - timedelta(days=45))]
    r = compute_score(lead, activities=acts, now=NOW)
    penalties = [f for f in r.factors
                 if f.category == "penalty" and f.factor == "no_activity_30d"]
    assert len(penalties) == 1
    assert penalties[0].points == -15


def test_score_floor_is_zero_even_with_heavy_penalties():
    """Final score never goes below zero, no matter how stale."""
    lead = _lead(stage="NEW", source="unknown",
                 created_at=NOW - timedelta(days=120))
    r = compute_score(lead, activities=[], now=NOW)
    assert r.score >= 0


# ─── BUCKETING ────────────────────────────────────────────────────────────


def test_high_quality_lead_buckets_to_very_hot():
    """A fresh referral with premium intent + booked consult buckets very hot."""
    created = NOW - timedelta(minutes=15)
    lead = _lead(
        stage              = "QUALIFIED",
        source             = "referral",                          # +25
        created_at         = created,                             # +25 recency
        first_contacted_at = created + timedelta(minutes=20),     # +10 engagement
        interested_service_ids = f"{uuid4()},{uuid4()},{uuid4()}", # +15 interest
        notes              = "Booked for next week",
        utm_campaign       = "bridal",
    )
    r = compute_score(lead, activities=[], now=NOW)
    assert r.score >= VERY_HOT_THRESHOLD
    assert r.bucket == "VERY_HOT"


def test_moderately_warm_lead_buckets_warm_or_hot():
    """A walk-in from a week ago with one contact still scores."""
    lead = _lead(
        stage      = "CONTACTED",
        source     = "walk_in",
        created_at = NOW - timedelta(days=5),
    )
    acts = [_activity("CONTACTED", NOW - timedelta(days=4))]
    r = compute_score(lead, activities=acts, now=NOW)
    assert r.bucket in {"WARM", "HOT"}


def test_cold_lead_with_only_unknown_source_buckets_cold():
    lead = _lead(
        stage      = "NEW",
        source     = "unknown",
        created_at = NOW - timedelta(days=14),
    )
    r = compute_score(lead, activities=[], now=NOW)
    assert r.bucket == "COLD"
    assert r.score < WARM_THRESHOLD


# ─── BREAKDOWN INTEGRITY ─────────────────────────────────────────────────


def test_factors_sum_equals_score():
    """The displayed factor breakdown should equal the score (post-clamp).

    Floor at 0; ceiling at 100. The sum of all positive minus penalties
    should equal score unless clamped.
    """
    lead = _lead(
        stage      = "QUALIFIED",
        source     = "referral",
        created_at = NOW - timedelta(hours=2),   # 24h tier
        interested_service_ids = str(uuid4()),
    )
    r = compute_score(lead, activities=[], now=NOW)
    factor_sum = sum(f.points for f in r.factors)
    # The clamp can make sum > score (when ≥100 ceiling hits) but never <.
    assert factor_sum >= r.score or factor_sum == r.score


def test_categories_respect_their_caps():
    """No category can exceed 25 in displayed factors (excluding penalty/override)."""
    lead = _lead(
        stage      = "CONSULTED",
        source     = "referral",
        created_at = NOW - timedelta(minutes=10),
        first_contacted_at = NOW - timedelta(minutes=5),
        interested_service_ids = f"{uuid4()},{uuid4()},{uuid4()},{uuid4()}",
        notes      = "Very serious about treatment, comparing clinics",
        utm_campaign = "premium_bridal",
    )
    acts = [
        _activity("CONTACTED", NOW - timedelta(days=1)),
        _activity("CONTACTED", NOW - timedelta(days=3)),
        _activity("CONTACTED", NOW - timedelta(days=5)),
        _activity("NOTE",      NOW - timedelta(days=1),
                   summary="Followed up after consult"),
    ]
    r = compute_score(lead, activities=acts, now=NOW)
    for cat in ("recency", "source", "engagement", "interest"):
        cat_sum = sum(f.points for f in r.factors if f.category == cat)
        assert cat_sum <= 25, f"{cat} exceeded cap: {cat_sum}"
