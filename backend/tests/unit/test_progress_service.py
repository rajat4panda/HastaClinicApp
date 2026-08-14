"""Unit tests for ``app.services.progress_service.ProgressService.detect_alerts``.

The detector is pure: in-memory measurement list + adherence counters
+ optional goal → list of DetectedAlert. No DB needed.

Each test pins one detection rule end-to-end. The constants under test
(window sizes, thresholds) are imported from the service module so a
change to the thresholds either updates the tests or fails them — both
acceptable; silent drift is not.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.db.models.progress import (
    MeasurementGoalStatus,
    MeasurementSource,
    ProgressAlertType,
)
from app.services.progress_service import (
    ADHERENCE_THRESHOLD_PCT,
    NO_CHANGE_MIN_SESSIONS,
    NO_CHANGE_WEIGHT_DELTA_KG,
    PLATEAU_WEIGHT_DELTA_KG_ABS,
    PLATEAU_WINDOW_DAYS,
    RAPID_LOSS_KG_PER_WEEK_MAX,
    ProgressService,
)


# ─── In-memory test fixtures ───────────────────────────────────────────────
# We don't need real ORM rows — the detector only reads attributes. A
# SimpleNamespace with the same field names is sufficient and avoids
# loading sqlalchemy at all.


def _m(
    *,
    measured_on: date,
    weight_kg: float | None = None,
    body_fat_pct: float | None = None,
    measurements_jsonb: dict | None = None,
    source: MeasurementSource = MeasurementSource.STAFF_ENTRY,
):
    return SimpleNamespace(
        measured_on  = measured_on,
        weight_kg    = Decimal(str(weight_kg)) if weight_kg is not None else None,
        height_cm    = Decimal("170.00"),
        body_fat_pct = Decimal(str(body_fat_pct)) if body_fat_pct is not None else None,
        measurements_jsonb = measurements_jsonb or {},
        source       = source,
        id           = uuid4(),
        patient_id   = uuid4(),
        branch_id    = uuid4(),
    )


def _goal(target: dict, baseline: dict | None = None):
    return SimpleNamespace(
        id            = uuid4(),
        patient_id    = uuid4(),
        branch_id     = uuid4(),
        start_date    = date.today() - timedelta(days=30),
        target_date   = date.today() + timedelta(days=60),
        target_jsonb  = target,
        baseline_jsonb = baseline or {},
        status        = MeasurementGoalStatus.ACTIVE,
    )


# ─── PLATEAU ───────────────────────────────────────────────────────────────


def test_plateau_fires_when_weight_unchanged_across_window():
    """Two readings inside the window with spread < threshold → PLATEAU."""
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)

    # All three readings inside the PLATEAU_WINDOW_DAYS window, all clustered
    # within PLATEAU_WEIGHT_DELTA_KG_ABS of each other.
    measurements = [
        _m(measured_on=today - timedelta(days=PLATEAU_WINDOW_DAYS - 1), weight_kg=70.0),
        _m(measured_on=today - timedelta(days=PLATEAU_WINDOW_DAYS // 2), weight_kg=70.1),
        _m(measured_on=today,                                            weight_kg=70.2),
    ]

    alerts = svc.detect_alerts(
        measurements = measurements,
        sessions_attended = 5, sessions_scheduled = 5,
        active_goal = None,
        today = today,
    )
    kinds = {a.alert_type for a in alerts}
    assert ProgressAlertType.PLATEAU in kinds

    plat = next(a for a in alerts if a.alert_type == ProgressAlertType.PLATEAU)
    assert plat.detail["readings"] == 3
    assert plat.detail["days"] == PLATEAU_WINDOW_DAYS
    assert plat.detail["weight_delta_kg"] < float(PLATEAU_WEIGHT_DELTA_KG_ABS)


def test_plateau_does_not_fire_when_meaningful_movement():
    """Spread exceeds threshold → no PLATEAU."""
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)

    # Three readings inside the window with a 1.5 kg spread — not a plateau.
    measurements = [
        _m(measured_on=today - timedelta(days=PLATEAU_WINDOW_DAYS - 1), weight_kg=72.0),
        _m(measured_on=today - timedelta(days=PLATEAU_WINDOW_DAYS // 2), weight_kg=71.2),
        _m(measured_on=today,                                            weight_kg=70.5),
    ]
    alerts = svc.detect_alerts(
        measurements = measurements,
        sessions_attended = 5, sessions_scheduled = 5,
        active_goal = None,
        today = today,
    )
    assert ProgressAlertType.PLATEAU not in {a.alert_type for a in alerts}


def test_plateau_does_not_fire_with_single_reading():
    """Need at least 2 readings inside the window to compute a spread."""
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)
    measurements = [_m(measured_on=today, weight_kg=70.0)]
    alerts = svc.detect_alerts(
        measurements=measurements,
        sessions_attended=0, sessions_scheduled=0,
        active_goal=None, today=today,
    )
    assert ProgressAlertType.PLATEAU not in {a.alert_type for a in alerts}


# ─── NO_CHANGE ─────────────────────────────────────────────────────────────


def test_no_change_fires_across_min_sessions():
    """Last N readings (regardless of calendar spread) within threshold."""
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)

    # NO_CHANGE_MIN_SESSIONS readings, each one week apart.
    # All within NO_CHANGE_WEIGHT_DELTA_KG of each other.
    measurements = [
        _m(measured_on=today - timedelta(weeks=i), weight_kg=70.0 + (0.1 * i))
        for i in range(NO_CHANGE_MIN_SESSIONS - 1, -1, -1)
    ]
    alerts = svc.detect_alerts(
        measurements=measurements,
        sessions_attended=10, sessions_scheduled=10,    # high adherence
        active_goal=None, today=today,
    )
    nc = [a for a in alerts if a.alert_type == ProgressAlertType.NO_CHANGE]
    assert len(nc) == 1
    assert nc[0].detail["sessions"] == NO_CHANGE_MIN_SESSIONS


def test_no_change_does_not_fire_below_minimum_sessions():
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)
    measurements = [
        _m(measured_on=today - timedelta(weeks=i), weight_kg=70.0)
        for i in range(NO_CHANGE_MIN_SESSIONS - 1)
    ]
    alerts = svc.detect_alerts(
        measurements=measurements,
        sessions_attended=2, sessions_scheduled=2,
        active_goal=None, today=today,
    )
    # Below threshold for NO_CHANGE; PLATEAU may still fire — separate concern.
    assert ProgressAlertType.NO_CHANGE not in {a.alert_type for a in alerts}


# ─── RAPID_LOSS ────────────────────────────────────────────────────────────


def test_rapid_loss_fires_when_kg_per_week_exceeds_safety_cap():
    """Losing more than 1.5 kg/week is a safety concern → RAPID_LOSS."""
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)

    # 5 kg loss across 14 days = 2.5 kg/week → above the 1.5 cap.
    measurements = [
        _m(measured_on=today - timedelta(days=14), weight_kg=80.0),
        _m(measured_on=today,                       weight_kg=75.0),
    ]
    alerts = svc.detect_alerts(
        measurements=measurements,
        sessions_attended=5, sessions_scheduled=5,
        active_goal=None, today=today,
    )
    rl = [a for a in alerts if a.alert_type == ProgressAlertType.RAPID_LOSS]
    assert len(rl) == 1
    assert rl[0].detail["kg_per_week"] > float(RAPID_LOSS_KG_PER_WEEK_MAX)
    assert rl[0].detail["total_kg"] == 5.0


def test_rapid_loss_does_not_fire_below_safety_cap():
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)
    # 1 kg over 14 days = 0.5 kg/week → well within safe range.
    measurements = [
        _m(measured_on=today - timedelta(days=14), weight_kg=80.0),
        _m(measured_on=today,                       weight_kg=79.0),
    ]
    alerts = svc.detect_alerts(
        measurements=measurements,
        sessions_attended=5, sessions_scheduled=5,
        active_goal=None, today=today,
    )
    assert ProgressAlertType.RAPID_LOSS not in {a.alert_type for a in alerts}


def test_rapid_loss_ignores_short_windows_under_one_week():
    """Less than 7 days of history → can't reliably project a weekly rate."""
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)
    measurements = [
        _m(measured_on=today - timedelta(days=3), weight_kg=80.0),
        _m(measured_on=today,                       weight_kg=78.0),
    ]
    alerts = svc.detect_alerts(
        measurements=measurements,
        sessions_attended=2, sessions_scheduled=2,
        active_goal=None, today=today,
    )
    assert ProgressAlertType.RAPID_LOSS not in {a.alert_type for a in alerts}


# ─── ADHERENCE_LOW ─────────────────────────────────────────────────────────


def test_adherence_low_fires_when_below_threshold():
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)
    # 4 of 10 attended = 40% < 60% threshold
    alerts = svc.detect_alerts(
        measurements=[_m(measured_on=today, weight_kg=70.0)],
        sessions_attended=4, sessions_scheduled=10,
        active_goal=None, today=today,
    )
    ad = [a for a in alerts if a.alert_type == ProgressAlertType.ADHERENCE_LOW]
    assert len(ad) == 1
    assert ad[0].detail["percent"] == 40.0
    assert ad[0].detail["attended"]  == 4
    assert ad[0].detail["scheduled"] == 10


def test_adherence_low_does_not_fire_above_threshold():
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)
    # 7 of 10 attended = 70% >= 60% threshold
    alerts = svc.detect_alerts(
        measurements=[_m(measured_on=today, weight_kg=70.0)],
        sessions_attended=7, sessions_scheduled=10,
        active_goal=None, today=today,
    )
    assert ProgressAlertType.ADHERENCE_LOW not in {a.alert_type for a in alerts}


def test_adherence_low_does_not_fire_with_no_appointments():
    """Zero scheduled appointments must not divide-by-zero into an alert."""
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)
    alerts = svc.detect_alerts(
        measurements=[_m(measured_on=today, weight_kg=70.0)],
        sessions_attended=0, sessions_scheduled=0,
        active_goal=None, today=today,
    )
    assert ProgressAlertType.ADHERENCE_LOW not in {a.alert_type for a in alerts}


# ─── GOAL_ACHIEVED ─────────────────────────────────────────────────────────


def test_goal_achieved_fires_when_target_reached():
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)

    goal = _goal(
        target   = {"weight_kg": 70.0},
        baseline = {"weight_kg": 80.0},
    )
    # Patient hit 70 kg from 80 kg baseline — goal achieved.
    measurements = [
        _m(measured_on=today - timedelta(weeks=8), weight_kg=80.0),
        _m(measured_on=today - timedelta(weeks=4), weight_kg=75.0),
        _m(measured_on=today,                       weight_kg=70.0),
    ]
    alerts = svc.detect_alerts(
        measurements=measurements,
        sessions_attended=8, sessions_scheduled=8,
        active_goal=goal, today=today,
    )
    ga = [a for a in alerts if a.alert_type == ProgressAlertType.GOAL_ACHIEVED]
    assert len(ga) == 1
    assert ga[0].goal_id == goal.id
    assert ga[0].detail["progress_pct"] >= 100.0


def test_goal_achieved_does_not_fire_below_target():
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)
    goal = _goal(
        target   = {"weight_kg": 70.0},
        baseline = {"weight_kg": 80.0},
    )
    # 75 kg = half-way there, not achieved.
    measurements = [
        _m(measured_on=today - timedelta(weeks=8), weight_kg=80.0),
        _m(measured_on=today,                       weight_kg=75.0),
    ]
    alerts = svc.detect_alerts(
        measurements=measurements,
        sessions_attended=8, sessions_scheduled=8,
        active_goal=goal, today=today,
    )
    assert ProgressAlertType.GOAL_ACHIEVED not in {a.alert_type for a in alerts}


def test_goal_achieved_skipped_without_active_goal():
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)
    measurements = [_m(measured_on=today, weight_kg=70.0)]
    alerts = svc.detect_alerts(
        measurements=measurements,
        sessions_attended=5, sessions_scheduled=5,
        active_goal=None, today=today,
    )
    assert ProgressAlertType.GOAL_ACHIEVED not in {a.alert_type for a in alerts}


# ─── Combined / regression ─────────────────────────────────────────────────


def test_detect_returns_empty_on_no_data():
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)
    alerts = svc.detect_alerts(
        measurements=[], sessions_attended=0, sessions_scheduled=0,
        active_goal=None, today=today,
    )
    assert alerts == []


def test_detect_can_return_multiple_alert_types_at_once():
    """A patient can be plateauing AND non-adherent in the same window."""
    today = date(2026, 5, 23)
    svc = ProgressService(db=None)
    measurements = [
        _m(measured_on=today - timedelta(days=13), weight_kg=70.0),
        _m(measured_on=today - timedelta(days=6),  weight_kg=70.05),
        _m(measured_on=today,                       weight_kg=70.1),
    ]
    alerts = svc.detect_alerts(
        measurements=measurements,
        sessions_attended=2, sessions_scheduled=10,  # 20% adherence
        active_goal=None, today=today,
    )
    kinds = {a.alert_type for a in alerts}
    assert ProgressAlertType.PLATEAU       in kinds
    assert ProgressAlertType.ADHERENCE_LOW in kinds


def test_thresholds_are_imported_constants_not_magic_numbers():
    """Regression: the detector reads from the named constants, not literals."""
    # If a future refactor inlines a number, this test will still pass as
    # long as the constants exist. It's a sanity check that the names
    # are still part of the module's public surface.
    assert PLATEAU_WINDOW_DAYS > 0
    assert PLATEAU_WEIGHT_DELTA_KG_ABS > 0
    assert NO_CHANGE_MIN_SESSIONS >= 2
    assert NO_CHANGE_WEIGHT_DELTA_KG > 0
    assert 0 < ADHERENCE_THRESHOLD_PCT < 100
    assert RAPID_LOSS_KG_PER_WEEK_MAX > 0
