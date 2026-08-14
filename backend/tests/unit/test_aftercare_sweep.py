"""Unit tests for ``app.tasks.aftercare_tasks._build_message`` (P5-04).

The sweep itself (``send_due_followups``) is a DB-heavy loop; that
behaviour is exercised by the integration test. These unit tests pin
the small, error-prone bit: which template each FollowupKind picks,
and that the right placeholders make it through.

Why this matters
----------------
The sweep matches FollowupKind → template name. A misrouted kind (a
review prompt accidentally rendering as an aftercare message) is
exactly the kind of "I sent the wrong thing to a customer" bug that
the team will see once and never want to see again. Pinning the
mapping in tests prevents it from drifting silently.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.db.models.appointment_followup import FollowupKind


def _row(kind: FollowupKind):
    """Minimum followup row the sweep passes to _build_message."""
    return SimpleNamespace(
        id=str(uuid4()),
        kind=kind,
    )


def _appt():
    """Appointment with the fields _build_message reads."""
    return SimpleNamespace(
        id=uuid4(),
        treatment_type="Laser Hair Removal",
        aftercare_notes="Avoid sun exposure for 48 hours.",
        branch=SimpleNamespace(name="HASTA Mumbai"),
    )


def _patient():
    return SimpleNamespace(
        full_name="Asha P.",
        phone="+919999999999",
        email="asha@example.com",
    )


def _settings():
    """Stub settings with a known PUBLIC_BASE_URL."""
    return SimpleNamespace(PUBLIC_BASE_URL="https://test.hasta.in")


# ── Each kind routes to its own template ───────────────────────────────────

def test_aftercare_now_calls_aftercare_template():
    from app.tasks.aftercare_tasks import _build_message

    fake_payload = MagicMock(name="aftercare-payload")
    with patch(
        "app.comms.templates.aftercare_now",
        return_value=fake_payload,
    ) as mock_template, patch(
        "app.core.config.settings", _settings(),
    ):
        result = _build_message(
            _row(FollowupKind.AFTERCARE_NOW), _appt(), _patient(), "HASTA Mumbai",
        )

    assert result is fake_payload
    mock_template.assert_called_once()
    kwargs = mock_template.call_args.kwargs
    assert kwargs["patient_name"]    == "Asha P."
    assert kwargs["clinic_name"]     == "HASTA Mumbai"
    assert kwargs["treatment_type"]  == "Laser Hair Removal"
    assert kwargs["aftercare_notes"] == "Avoid sun exposure for 48 hours."


def test_review_prompt_calls_review_template_with_review_url():
    from app.tasks.aftercare_tasks import _build_message

    fake_payload = MagicMock(name="review-payload")
    appt         = _appt()
    with patch(
        "app.comms.templates.review_prompt", return_value=fake_payload,
    ) as mock_template, patch(
        "app.core.config.settings", _settings(),
    ):
        result = _build_message(
            _row(FollowupKind.REVIEW_PROMPT), appt, _patient(), "HASTA Mumbai",
        )

    assert result is fake_payload
    kwargs = mock_template.call_args.kwargs
    assert kwargs["patient_name"] == "Asha P."
    assert kwargs["clinic_name"]  == "HASTA Mumbai"
    # review_url should include the appointment id and point at /review.
    assert "/review" in kwargs["review_url"]
    assert str(appt.id) in kwargs["review_url"]


def test_day_7_followup_passes_day_n_7():
    from app.tasks.aftercare_tasks import _build_message

    fake_payload = MagicMock(name="followup-payload")
    with patch(
        "app.comms.templates.treatment_followup", return_value=fake_payload,
    ) as mock_template, patch(
        "app.core.config.settings", _settings(),
    ):
        _build_message(
            _row(FollowupKind.FOLLOWUP_DAY_7), _appt(), _patient(), "HASTA Mumbai",
        )

    kwargs = mock_template.call_args.kwargs
    assert kwargs["day_n"] == 7


def test_day_30_followup_passes_day_n_30():
    from app.tasks.aftercare_tasks import _build_message

    fake_payload = MagicMock(name="followup-payload")
    with patch(
        "app.comms.templates.treatment_followup", return_value=fake_payload,
    ) as mock_template, patch(
        "app.core.config.settings", _settings(),
    ):
        _build_message(
            _row(FollowupKind.FOLLOWUP_DAY_30), _appt(), _patient(), "HASTA Mumbai",
        )

    kwargs = mock_template.call_args.kwargs
    assert kwargs["day_n"] == 30


# ── Defensive fallbacks ────────────────────────────────────────────────────

def test_missing_aftercare_notes_passes_empty_string():
    """Service.aftercare_notes can be NULL — the template handles empty
    string but receiving None would crash on the .strip() call."""
    from app.tasks.aftercare_tasks import _build_message

    appt = _appt()
    appt.aftercare_notes = None

    fake_payload = MagicMock()
    with patch(
        "app.comms.templates.aftercare_now", return_value=fake_payload,
    ) as mock_template, patch(
        "app.core.config.settings", _settings(),
    ):
        _build_message(
            _row(FollowupKind.AFTERCARE_NOW), appt, _patient(), "HASTA Mumbai",
        )

    assert mock_template.call_args.kwargs["aftercare_notes"] == ""


def test_missing_treatment_type_falls_back_to_generic_phrase():
    """treatment_type can be NULL on walk-in appointments — fall back
    to a generic phrase rather than rendering 'your None' in the message."""
    from app.tasks.aftercare_tasks import _build_message

    appt = _appt()
    appt.treatment_type = None

    fake_payload = MagicMock()
    with patch(
        "app.comms.templates.aftercare_now", return_value=fake_payload,
    ) as mock_template, patch(
        "app.core.config.settings", _settings(),
    ):
        _build_message(
            _row(FollowupKind.AFTERCARE_NOW), appt, _patient(), "HASTA Mumbai",
        )

    assert mock_template.call_args.kwargs["treatment_type"] == "your treatment"


# ── Unknown kind safety ────────────────────────────────────────────────────

def test_unknown_kind_raises():
    """A new FollowupKind with no template mapping should fail loudly,
    not silently send a wrong template."""
    from app.tasks.aftercare_tasks import _build_message

    bogus_row = SimpleNamespace(id="x", kind="GIBBERISH_KIND")

    with patch("app.core.config.settings", _settings()):
        with pytest.raises(ValueError) as exc:
            _build_message(bogus_row, _appt(), _patient(), "HASTA Mumbai")

    assert "Unknown followup kind" in str(exc.value)
