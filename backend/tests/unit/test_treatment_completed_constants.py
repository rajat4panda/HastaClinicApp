"""Unit tests for ``TreatmentCompletedService`` (P5-04) — pure-function parts.

The service's DB-touching methods (``process_completion``,
``_schedule_touch``) are exercised by the integration test in
``test_treatment_completed_e2e.py``. These tests pin the constants
that the integration test relies on plus the small pure helpers.

Why this matters: the constants live in two places (the ENUM in the
DB column, the Python enum in the model). A drift between them is a
bug class that shows up only at row-insert time. The constants tests
catch the drift at CI.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from app.db.models.appointment_followup import (
    FollowupKind,
    FollowupStatus,
    LEAD_TIME_HOURS,
)
from app.services.treatment_completed_service import (
    TOUCHES_ON_COMPLETION,
    TreatmentCompletedService,
)


# ── Constant invariants ────────────────────────────────────────────────────

def test_touches_on_completion_has_all_four_kinds():
    """Pin the four touches the handler schedules."""
    assert set(TOUCHES_ON_COMPLETION) == {
        FollowupKind.AFTERCARE_NOW,
        FollowupKind.REVIEW_PROMPT,
        FollowupKind.FOLLOWUP_DAY_7,
        FollowupKind.FOLLOWUP_DAY_30,
    }


def test_touches_order_is_chronological():
    """Order doesn't matter for behaviour but pinning it makes debugging easier.

    The order also documents the timeline: aftercare first (immediate),
    review next (+48h), then the two follow-ups (+7d, +30d).
    """
    assert TOUCHES_ON_COMPLETION == (
        FollowupKind.AFTERCARE_NOW,
        FollowupKind.REVIEW_PROMPT,
        FollowupKind.FOLLOWUP_DAY_7,
        FollowupKind.FOLLOWUP_DAY_30,
    )


def test_lead_time_hours_covers_every_kind():
    """Every FollowupKind must have a lead-time entry — adding a kind
    without an entry would crash _schedule_touch on KeyError."""
    missing = [k for k in FollowupKind if k not in LEAD_TIME_HOURS]
    assert missing == [], (
        f"FollowupKind values missing from LEAD_TIME_HOURS: {missing}"
    )


@pytest.mark.parametrize("kind,expected_hours", [
    (FollowupKind.AFTERCARE_NOW,   0),
    (FollowupKind.REVIEW_PROMPT,   48),
    (FollowupKind.FOLLOWUP_DAY_7,  24 * 7),
    (FollowupKind.FOLLOWUP_DAY_30, 24 * 30),
])
def test_lead_time_values_match_phased_plan(kind, expected_hours):
    """The PRD's specified cadences are: aftercare immediate, review
    +48h, follow-up day 7 and day 30. Pin these explicitly so a casual
    edit to LEAD_TIME_HOURS is loud.
    """
    assert LEAD_TIME_HOURS[kind] == expected_hours


def test_lead_time_aftercare_is_zero_not_one_hour():
    """Specifically: AFTERCARE_NOW must be 0, not '60' (one-hour).

    The sweep cadence (5 min) bounds the actual delay; setting this to
    any positive number would push aftercare past the 5-min budget.
    """
    assert LEAD_TIME_HOURS[FollowupKind.AFTERCARE_NOW] == 0


# ── FollowupStatus enum sanity ─────────────────────────────────────────────

def test_status_enum_values_match_db():
    """The DB ENUM type ``appointment_followup_status`` has these four
    values; the Python enum must match exactly. A drift makes inserts
    fail at runtime with cryptic ENUM errors."""
    assert {s.value for s in FollowupStatus} == {
        "PENDING", "SENT", "FAILED", "CANCELLED",
    }


def test_kind_enum_values_match_db():
    assert {k.value for k in FollowupKind} == {
        "AFTERCARE_NOW", "REVIEW_PROMPT",
        "FOLLOWUP_DAY_7", "FOLLOWUP_DAY_30",
    }


# ── Method existence (catches accidental refactor renames) ────────────────

def test_service_exposes_process_completion():
    assert hasattr(TreatmentCompletedService, "process_completion")


def test_service_exposes_deduct_consumables():
    """The consumable deduction stub is the seam for P5-04b. If a
    refactor renames or removes it, P5-04b's data-model PR will need
    to find the new hook — easier to fail loudly here."""
    assert hasattr(TreatmentCompletedService, "deduct_consumables")
