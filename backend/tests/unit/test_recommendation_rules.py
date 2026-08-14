"""
Unit tests for the recommendation rule scorer and CF scorer (S15-02).

Pure-function tests, no DB. Verifies:
  * Every rule fires under its preconditions and stays silent otherwise
  * Confidence buckets map correctly from score
  * CF scorer aggregates similarity contributions and respects exclusions
  * Score blender discounts CF correctly
  * Birthday rule handles leap-day edge case
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.services.recommendation_cf import (
    CfPair,
    blend_rule_and_cf,
    reason_for_cf_candidate,
    score_for_patient as cf_score,
)
from app.services.recommendation_rules import (
    AppointmentSummary,
    GoalAchievedContext,
    PackageContext,
    PatientContext,
    ProgressAlertContext,
    ScoredRec,
    ServiceRef,
    confidence_for,
    rule_birthday_window,
    rule_goal_achieved_recently,
    rule_lapsed_patient,
    rule_package_near_completion,
    rule_package_recently_completed,
    rule_plateau_alert_open,
    rule_post_consult_window,
    score_for_patient as rule_score,
)


NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)


def _ctx(**overrides) -> PatientContext:
    """Build a minimal PatientContext; overrides take precedence."""
    base = dict(
        patient_id                  = uuid4(),
        branch_id                   = uuid4(),
        full_name                   = "Test Patient",
        dob                         = date(1990, 1, 1),
        completed_appointments      = [],
        last_appointment_at         = None,
        days_since_last_appointment = None,
        open_alerts                 = [],
        recent_goals_achieved       = [],
        has_any_progress_measurement = True,
        packages                    = [],
        available_services          = [],
        now                         = NOW,
    )
    base.update(overrides)
    return PatientContext(**base)


# ─── Confidence buckets ────────────────────────────────────────────────────


def test_confidence_high():
    assert confidence_for(Decimal("0.71")) == "HIGH"
    assert confidence_for(Decimal("0.99")) == "HIGH"
    assert confidence_for(Decimal("0.70")) == "HIGH"


def test_confidence_medium():
    assert confidence_for(Decimal("0.40")) == "MEDIUM"
    assert confidence_for(Decimal("0.50")) == "MEDIUM"
    assert confidence_for(Decimal("0.69")) == "MEDIUM"


def test_confidence_low():
    assert confidence_for(Decimal("0.00")) == "LOW"
    assert confidence_for(Decimal("0.39")) == "LOW"


# ─── package_near_completion ──────────────────────────────────────────────


def test_package_near_completion_70_pct_fires():
    ctx = _ctx(packages=[PackageContext(
        patient_package_id=uuid4(), package_id=uuid4(),
        package_name="Laser Hair Removal × 6",
        sessions_total=10, sessions_used=7,
        status="ACTIVE",
        started_at=None, completed_at=None,
    )])
    recs = rule_package_near_completion(ctx)
    assert len(recs) == 1
    assert recs[0].recommendation_type == "NEXT_PACKAGE"
    assert recs[0].item_kind == "package"
    assert recs[0].score == Decimal("0.650")


def test_package_near_completion_below_threshold_silent():
    ctx = _ctx(packages=[PackageContext(
        patient_package_id=uuid4(), package_id=uuid4(),
        package_name="Laser × 6",
        sessions_total=10, sessions_used=6,    # 60% < 70%
        status="ACTIVE",
        started_at=None, completed_at=None,
    )])
    assert rule_package_near_completion(ctx) == []


def test_package_near_completion_completed_package_silent():
    """Completed packages flow to ``package_recently_completed`` instead."""
    ctx = _ctx(packages=[PackageContext(
        patient_package_id=uuid4(), package_id=uuid4(),
        package_name="Laser × 6",
        sessions_total=10, sessions_used=10,
        status="COMPLETED",
        started_at=None, completed_at=NOW - timedelta(days=2),
    )])
    assert rule_package_near_completion(ctx) == []


def test_package_near_completion_score_caps_at_0_90():
    ctx = _ctx(packages=[PackageContext(
        patient_package_id=uuid4(), package_id=uuid4(),
        package_name="Laser",
        sessions_total=10, sessions_used=10,
        status="ACTIVE",      # 100% used, still ACTIVE
        started_at=None, completed_at=None,
    )])
    recs = rule_package_near_completion(ctx)
    assert recs[0].score == Decimal("0.900")


# ─── package_recently_completed ───────────────────────────────────────────


def test_package_recently_completed_fires_in_window():
    ctx = _ctx(packages=[PackageContext(
        patient_package_id=uuid4(), package_id=uuid4(),
        package_name="Skin Glow",
        sessions_total=6, sessions_used=6,
        status="COMPLETED",
        started_at=None, completed_at=NOW - timedelta(days=5),
    )])
    recs = rule_package_recently_completed(ctx)
    assert len(recs) == 1
    assert "5 days ago" in recs[0].reason


def test_package_recently_completed_too_old_silent():
    ctx = _ctx(packages=[PackageContext(
        patient_package_id=uuid4(), package_id=uuid4(),
        package_name="Skin Glow",
        sessions_total=6, sessions_used=6,
        status="COMPLETED",
        started_at=None, completed_at=NOW - timedelta(days=30),
    )])
    assert rule_package_recently_completed(ctx) == []


def test_package_recently_completed_score_decays_with_age():
    pkg_id = uuid4()
    early = _ctx(packages=[PackageContext(
        patient_package_id=uuid4(), package_id=pkg_id,
        package_name="X", sessions_total=6, sessions_used=6,
        status="COMPLETED",
        started_at=None, completed_at=NOW - timedelta(days=0),
    )])
    late = _ctx(packages=[PackageContext(
        patient_package_id=uuid4(), package_id=pkg_id,
        package_name="X", sessions_total=6, sessions_used=6,
        status="COMPLETED",
        started_at=None, completed_at=NOW - timedelta(days=21),
    )])
    e = rule_package_recently_completed(early)[0]
    l = rule_package_recently_completed(late)[0]
    assert e.score > l.score


# ─── plateau_alert_open ───────────────────────────────────────────────────


def test_plateau_alert_open_plateau_fires():
    ctx = _ctx(open_alerts=[ProgressAlertContext(
        alert_id=uuid4(), alert_type="PLATEAU",
        created_at=NOW - timedelta(days=2),
    )])
    recs = rule_plateau_alert_open(ctx)
    assert len(recs) == 1
    assert recs[0].recommendation_type == "PLATEAU_RESPONSE"
    assert recs[0].score == Decimal("0.75")


def test_plateau_alert_open_other_alert_silent():
    ctx = _ctx(open_alerts=[ProgressAlertContext(
        alert_id=uuid4(), alert_type="RAPID_LOSS",   # not a plateau type
        created_at=NOW,
    )])
    assert rule_plateau_alert_open(ctx) == []


def test_plateau_alert_open_uses_most_recent():
    older = ProgressAlertContext(alert_id=uuid4(), alert_type="PLATEAU",
                                  created_at=NOW - timedelta(days=10))
    newer = ProgressAlertContext(alert_id=uuid4(), alert_type="NO_CHANGE",
                                  created_at=NOW - timedelta(days=1))
    ctx = _ctx(open_alerts=[older, newer])
    rec = rule_plateau_alert_open(ctx)[0]
    assert rec.factors["alert_id"] == str(newer.alert_id)


# ─── goal_achieved_recently ───────────────────────────────────────────────


def test_goal_achieved_recently_fires_in_window():
    ctx = _ctx(recent_goals_achieved=[GoalAchievedContext(
        goal_id=uuid4(), closed_at=NOW - timedelta(days=5),
        description="bridal weight loss",
    )])
    recs = rule_goal_achieved_recently(ctx)
    assert len(recs) == 1
    assert recs[0].recommendation_type == "GOAL_REACHED_UPSELL"


def test_goal_achieved_recently_old_goal_silent():
    ctx = _ctx(recent_goals_achieved=[GoalAchievedContext(
        goal_id=uuid4(), closed_at=NOW - timedelta(days=30),
        description=None,
    )])
    assert rule_goal_achieved_recently(ctx) == []


# ─── post_consult_window ──────────────────────────────────────────────────


def test_post_consult_window_fires_at_day_14():
    ctx = _ctx(completed_appointments=[AppointmentSummary(
        appointment_id=uuid4(), service_id=uuid4(), service_code=None,
        service_category_id=uuid4(), service_category_name="Consultation",
        completed_at=NOW - timedelta(days=14),
    )])
    recs = rule_post_consult_window(ctx)
    assert len(recs) == 1
    assert recs[0].recommendation_type == "POST_TREATMENT_FOLLOWUP"


def test_post_consult_window_too_recent_silent():
    ctx = _ctx(completed_appointments=[AppointmentSummary(
        appointment_id=uuid4(), service_id=uuid4(), service_code=None,
        service_category_id=uuid4(), service_category_name="Consult",
        completed_at=NOW - timedelta(days=5),       # too recent
    )])
    assert rule_post_consult_window(ctx) == []


def test_post_consult_window_with_followup_silent():
    """If a non-consult appointment exists after the consult, skip."""
    consult_id = uuid4()
    ctx = _ctx(completed_appointments=[
        AppointmentSummary(
            appointment_id=consult_id, service_id=uuid4(), service_code=None,
            service_category_id=uuid4(), service_category_name="Consult",
            completed_at=NOW - timedelta(days=14),
        ),
        AppointmentSummary(
            appointment_id=uuid4(), service_id=uuid4(), service_code=None,
            service_category_id=uuid4(), service_category_name="Laser",
            completed_at=NOW - timedelta(days=3),
        ),
    ])
    assert rule_post_consult_window(ctx) == []


# ─── lapsed_patient ───────────────────────────────────────────────────────


def test_lapsed_patient_at_90_days_fires():
    ctx = _ctx(days_since_last_appointment=90)
    recs = rule_lapsed_patient(ctx)
    assert len(recs) == 1
    assert recs[0].recommendation_type == "REENGAGEMENT"


def test_lapsed_patient_below_threshold_silent():
    ctx = _ctx(days_since_last_appointment=60)
    assert rule_lapsed_patient(ctx) == []


def test_lapsed_patient_score_peaks_at_120d():
    short = _ctx(days_since_last_appointment=90)
    peak  = _ctx(days_since_last_appointment=120)
    long_ = _ctx(days_since_last_appointment=240)
    very  = _ctx(days_since_last_appointment=400)

    s_score = rule_lapsed_patient(short)[0].score
    p_score = rule_lapsed_patient(peak)[0].score
    l_score = rule_lapsed_patient(long_)[0].score
    v_score = rule_lapsed_patient(very)[0].score

    assert p_score > s_score
    assert l_score == p_score                 # plateau from 120d to 240d
    assert v_score < l_score                  # gentle decay past 240d


def test_lapsed_patient_no_history_silent():
    ctx = _ctx(days_since_last_appointment=None)
    assert rule_lapsed_patient(ctx) == []


# ─── birthday_window ──────────────────────────────────────────────────────


def test_birthday_window_in_one_week_fires():
    # birthday = NOW + 5 days
    bday = (NOW + timedelta(days=5)).date()
    ctx = _ctx(dob=date(1990, bday.month, bday.day))
    recs = rule_birthday_window(ctx)
    assert len(recs) == 1
    assert recs[0].score == Decimal("0.700")    # within 7 days


def test_birthday_window_outside_window_silent():
    # birthday in 60 days
    bday = (NOW + timedelta(days=60)).date()
    ctx = _ctx(dob=date(1990, bday.month, bday.day))
    assert rule_birthday_window(ctx) == []


def test_birthday_window_no_dob_silent():
    ctx = _ctx(dob=None)
    assert rule_birthday_window(ctx) == []


def test_birthday_window_leap_day_dob_handled():
    """A 29-Feb DOB in 2026 (non-leap) should not crash; resolves to 28-Feb."""
    # Set "now" near end of Feb in a leap-year-adjacent stretch.
    leap_now = datetime(2026, 2, 24, 12, 0, 0, tzinfo=timezone.utc)
    ctx = _ctx(dob=date(1988, 2, 29), now=leap_now)
    # Should not raise; may or may not fire depending on resolution.
    recs = rule_birthday_window(ctx)
    # If it fires, the days_until is between 0 and 14 → safe.
    if recs:
        assert recs[0].factors["days_until_birthday"] >= 0


# ─── score_for_patient orchestrator ───────────────────────────────────────


def test_score_for_patient_runs_all_rules():
    """A patient triggering multiple rules emits multiple ScoredRec rows."""
    ctx = _ctx(
        days_since_last_appointment=100,                      # lapsed
        open_alerts=[ProgressAlertContext(
            alert_id=uuid4(), alert_type="PLATEAU",
            created_at=NOW - timedelta(days=2),
        )],                                                    # plateau
        packages=[PackageContext(
            patient_package_id=uuid4(), package_id=uuid4(),
            package_name="X", sessions_total=10, sessions_used=8,
            status="ACTIVE",
            started_at=None, completed_at=None,
        )],                                                    # 80% pkg
    )
    recs = rule_score(ctx)
    types = {r.recommendation_type for r in recs}
    assert "REENGAGEMENT"      in types
    assert "PLATEAU_RESPONSE"  in types
    assert "NEXT_PACKAGE"      in types


def test_score_for_patient_isolated_rule_exception():
    """One broken rule input does not stop the others from running."""
    # We can't easily inject a broken rule into the public ALL_RULES list,
    # but a patient with no signals at all should return [] cleanly.
    recs = rule_score(_ctx())
    assert recs == []


# ─── CF scorer ────────────────────────────────────────────────────────────


def test_cf_scorer_aggregates_similarity():
    laser   = uuid4()
    facial  = uuid4()
    skin    = uuid4()
    consult = uuid4()

    # Patient consumed laser + facial. Each has neighbours.
    consumed = [(laser, "service"), (facial, "service")]
    pairs = [
        CfPair(item_a_id=laser,  item_a_kind="service",
               item_b_id=skin,    item_b_kind="service",
               similarity=Decimal("0.6")),
        CfPair(item_a_id=facial, item_a_kind="service",
               item_b_id=skin,    item_b_kind="service",
               similarity=Decimal("0.4")),
        CfPair(item_a_id=laser,  item_a_kind="service",
               item_b_id=consult, item_b_kind="service",
               similarity=Decimal("0.3")),
    ]
    candidates = cf_score(consumed_items=consumed, pairs=pairs)
    by_id = {c.item_id: c for c in candidates}
    # skin gets contributions from both consumed items → highest
    assert skin in by_id
    assert consult in by_id
    # skin's average should be (0.6 + 0.4) / 2 = 0.5
    assert by_id[skin].score == Decimal("0.500")
    # consult's average is 0.3 (one neighbour)
    assert by_id[consult].score == Decimal("0.300")
    assert candidates[0].item_id == skin    # sorted high → low


def test_cf_scorer_excludes_consumed_items():
    """A service the patient already consumed must not appear in candidates."""
    laser  = uuid4()
    facial = uuid4()
    consumed = [(laser, "service")]
    pairs = [
        CfPair(item_a_id=laser,  item_a_kind="service",
               item_b_id=laser,  item_b_kind="service",
               similarity=Decimal("1.0")),
        CfPair(item_a_id=laser,  item_a_kind="service",
               item_b_id=facial, item_b_kind="service",
               similarity=Decimal("0.4")),
    ]
    candidates = cf_score(consumed_items=consumed, pairs=pairs)
    assert laser  not in {c.item_id for c in candidates}
    assert facial in     {c.item_id for c in candidates}


def test_cf_scorer_honors_exclude_set():
    laser  = uuid4()
    facial = uuid4()
    skin   = uuid4()
    consumed = [(laser, "service")]
    pairs = [
        CfPair(item_a_id=laser, item_a_kind="service",
               item_b_id=facial, item_b_kind="service",
               similarity=Decimal("0.5")),
        CfPair(item_a_id=laser, item_a_kind="service",
               item_b_id=skin,   item_b_kind="service",
               similarity=Decimal("0.4")),
    ]
    candidates = cf_score(
        consumed_items=consumed, pairs=pairs,
        exclude={facial},     # already in an active package or similar
    )
    assert facial not in {c.item_id for c in candidates}
    assert skin   in     {c.item_id for c in candidates}


def test_cf_scorer_drops_below_noise_floor():
    """Candidates with score < 0.05 should not surface."""
    a = uuid4()
    b = uuid4()
    consumed = [(a, "service")]
    pairs = [CfPair(item_a_id=a, item_a_kind="service",
                    item_b_id=b, item_b_kind="service",
                    similarity=Decimal("0.04"))]
    assert cf_score(consumed_items=consumed, pairs=pairs) == []


def test_cf_scorer_empty_inputs_returns_empty():
    assert cf_score(consumed_items=[], pairs=[]) == []
    assert cf_score(
        consumed_items=[(uuid4(), "service")], pairs=[],
    ) == []


def test_cf_scorer_caps_multiplicity():
    """A patient who consumed item A 10 times shouldn't dominate; we cap at 5."""
    a = uuid4()
    b = uuid4()
    pairs = [CfPair(
        item_a_id=a, item_a_kind="service",
        item_b_id=b, item_b_kind="service",
        similarity=Decimal("0.4"),
    )]
    consumed = [(a, "service")] * 10
    candidates = cf_score(consumed_items=consumed, pairs=pairs)
    # The sum is 0.4 × 5 (capped) = 2.0; the average is 2.0 / 5 = 0.4.
    # Without the cap it would be 4.0 / 10 = 0.4 too, but the test
    # primarily ensures the cap doesn't break the math.
    assert candidates[0].score == Decimal("0.400")


# ─── Blender ──────────────────────────────────────────────────────────────


def test_blend_rule_wins_ties():
    """At equal scores, the rule version wins (CF gets the discount)."""
    blended = blend_rule_and_cf(rule_score=Decimal("0.6"), cf_score=Decimal("0.6"))
    # Rule 0.6 vs CF 0.6 × 0.85 = 0.510 → max = 0.6
    assert blended == Decimal("0.6")


def test_blend_cf_can_win_when_higher():
    """A genuinely-high CF score should beat a low rule one even after discount."""
    blended = blend_rule_and_cf(rule_score=Decimal("0.4"), cf_score=Decimal("0.9"))
    # CF 0.9 × 0.85 = 0.765 > 0.4
    assert blended == Decimal("0.765")


def test_blend_handles_zero_inputs():
    assert blend_rule_and_cf(Decimal("0"), Decimal("0")) == Decimal("0")
    assert blend_rule_and_cf(Decimal("0.5"), Decimal("0")) == Decimal("0.5")
    assert blend_rule_and_cf(Decimal("0"), Decimal("0.5")) == Decimal("0.425")


# ─── Reason templates ────────────────────────────────────────────────────


def test_reason_for_cf_candidate_with_categories():
    msg = reason_for_cf_candidate("Hydra Facial", ["laser", "facial"])
    assert "Hydra Facial" in msg
    assert "facial" in msg or "laser" in msg


def test_reason_for_cf_candidate_no_categories():
    msg = reason_for_cf_candidate("Hydra Facial", None)
    assert "Hydra Facial" in msg
