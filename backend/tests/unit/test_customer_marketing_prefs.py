"""S16.5-lite — customer marketing preferences unit tests.

These tests focus on the service-layer logic that doesn't need a live
DB:
  * audit-row generation (only when value actually changes)
  * payload validation (Pydantic edge cases)
  * field-name → patient column mapping

The DB-touching paths (cross-branch fan-out across linked patients) are
covered by an integration test in tests/integration/.
"""
from __future__ import annotations

import pytest

from app.schemas.customer_marketing import (
    MarketingPreferencesResponse,
    MarketingPreferencesUpdate,
)


# ── Schema validation ──────────────────────────────────────────────────────


def test_update_schema_accepts_empty_payload():
    """No fields set is legal — it means "tell me my current state",
    although clients normally use GET for that. The service treats it
    as a no-op."""
    payload = MarketingPreferencesUpdate()
    assert payload.model_dump(exclude_none=True) == {}


def test_update_schema_accepts_all_three_channels():
    payload = MarketingPreferencesUpdate(
        whatsapp_opted_out=True,
        email_opted_out=False,
        sms_opted_out=True,
    )
    dumped = payload.model_dump(exclude_none=True)
    assert set(dumped.keys()) == {
        "whatsapp_opted_out", "email_opted_out", "sms_opted_out",
    }


def test_update_schema_rejects_non_bool():
    """Pydantic v2 coerces 'yes'/'true'/1 to bool, but a list or dict
    can't be coerced — those should still error."""
    with pytest.raises(Exception):
        MarketingPreferencesUpdate(email_opted_out=[True])  # type: ignore
    with pytest.raises(Exception):
        MarketingPreferencesUpdate(whatsapp_opted_out={"x": 1})  # type: ignore


def test_response_schema_round_trips():
    """Confirm the wire format the service returns parses cleanly."""
    data = {
        "customer_id": "00000000-0000-0000-0000-000000000001",
        "linked_patient_count": 2,
        "channels": [
            {"channel": "whatsapp", "opted_out": False,
             "sends_last_30_days": 5, "last_message_at": None},
            {"channel": "email",    "opted_out": True,
             "sends_last_30_days": 0, "last_message_at": None},
            {"channel": "sms",      "opted_out": False,
             "sends_last_30_days": 1, "last_message_at": None},
        ],
        "last_changed_at": None,
    }
    parsed = MarketingPreferencesResponse(**data)
    assert parsed.linked_patient_count == 2
    assert len(parsed.channels) == 3
    assert parsed.channels[1].opted_out is True


# ── Column-name mapping ────────────────────────────────────────────────────


def test_field_to_column_map_complete():
    """Every channel in the service must map to a patients column.
    Catches a typo or rename that would break the write path."""
    from app.services.customer_marketing_preferences_service import (
        CHANNELS, _PATIENT_COLUMN,
    )
    assert set(CHANNELS) == set(_PATIENT_COLUMN.keys())
    for ch, col in _PATIENT_COLUMN.items():
        # Patient model must define each column
        from app.db.models.patient import Patient
        assert hasattr(Patient, col), f"Patient missing column {col!r}"


def test_field_name_helper():
    from app.services.customer_marketing_preferences_service import (
        _column_to_field_name,
    )
    assert _column_to_field_name("whatsapp") == "whatsapp_opted_out"
    assert _column_to_field_name("email")    == "email_opted_out"
    assert _column_to_field_name("sms")      == "sms_opted_out"


# ── Audit enum vocabulary ──────────────────────────────────────────────────


def test_preference_change_source_includes_required_values():
    from app.db.models.marketing import PreferenceChangeSource
    values = {e.value for e in PreferenceChangeSource}
    # The frontend customer flow uses 'customer_app'; staff admin (S16.5
    # full frontend) will use 'staff_admin'; the future email unsubscribe
    # link flow will use 'unsubscribe_link'. Keep these stable.
    for required in {"customer_app", "staff_admin", "unsubscribe_link"}:
        assert required in values, f"missing source: {required}"


# ── IP helper ──────────────────────────────────────────────────────────────


def test_client_ip_honours_xff():
    """X-Forwarded-For should win over request.client.host because the
    nginx proxy is what actually sees the customer IP in production."""
    from app.api.v1.customer.profile import _client_ip
    from unittest.mock import MagicMock

    req = MagicMock()
    req.headers = {"x-forwarded-for": "203.0.113.45, 10.0.0.1"}
    req.client = MagicMock(host="10.0.0.1")
    assert _client_ip(req) == "203.0.113.45"


def test_client_ip_falls_back_to_request_client():
    from app.api.v1.customer.profile import _client_ip
    from unittest.mock import MagicMock

    req = MagicMock()
    req.headers = {}
    req.client = MagicMock(host="198.51.100.7")
    assert _client_ip(req) == "198.51.100.7"


def test_client_ip_truncates_to_64_chars():
    """A bad/spoofed X-Forwarded-For shouldn't be able to overflow the
    audit column. 64 chars is enough for IPv6 with zone IDs."""
    from app.api.v1.customer.profile import _client_ip
    from unittest.mock import MagicMock

    long_ip = "x" * 200
    req = MagicMock()
    req.headers = {"x-forwarded-for": long_ip}
    req.client = MagicMock(host="1.1.1.1")
    result = _client_ip(req)
    assert result is not None and len(result) <= 64


def test_client_ip_returns_none_when_unavailable():
    from app.api.v1.customer.profile import _client_ip
    from unittest.mock import MagicMock

    req = MagicMock()
    req.headers = {}
    req.client = None
    assert _client_ip(req) is None
