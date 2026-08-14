"""
Unit tests — Inbound WhatsApp → Lead (S29).

Covers the pure, DB-free logic that turns a Meta webhook POST into leads:

  - X-Hub-Signature-256 HMAC verification (valid / invalid / dev-mode)
  - Webhook payload flattening (text + media + caption)
  - Status-only payloads are NOT treated as inbound messages
  - wa_id → E.164 phone normalization
  - Lead display-name fallback when there's no WhatsApp profile name
  - Epoch-timestamp parsing
  - process_inbound_payload wires LeadService.create_lead with the right
    source / branch (shared number → branch_id=None) using a mocked session
"""
from __future__ import annotations

import hashlib
import hmac
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.comms.inbound import (
    INBOUND_LEAD_SOURCE,
    _display_name,
    _epoch_to_dt,
    _to_e164,
    extract_inbound_messages,
    process_inbound_payload,
    verify_signature,
)


# ─── Signature verification ─────────────────────────────────────────────────

def test_inbound_source_is_charted_whatsapp_value():
    """
    Inbound leads must carry the canonical 'whatsapp_dm' source so they land
    under the existing 'WhatsApp' chip on the Leads page (SOURCE_LABEL maps
    whatsapp_dm → 'WhatsApp'). Drifting to an unmapped value would show a raw
    string as the chip label.
    """
    assert INBOUND_LEAD_SOURCE == "whatsapp_dm"


def _sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_signature_valid():
    secret, body = "app_secret", b'{"a":1}'
    assert verify_signature(body, _sign(secret, body), secret) is True


def test_signature_invalid():
    assert verify_signature(b'{"a":1}', "sha256=deadbeef", "app_secret") is False


def test_signature_missing_header():
    assert verify_signature(b"x", "", "app_secret") is False


def test_signature_dev_mode_accepts_when_secret_unset():
    # No app secret configured (dev) → accept (warning logged elsewhere).
    assert verify_signature(b"x", "", "") is True


# ─── Payload extraction ─────────────────────────────────────────────────────

def _text_payload():
    return {"entry": [{"changes": [{"value": {
        "contacts": [{"profile": {"name": "Asha Rao"}, "wa_id": "919876543210"}],
        "messages": [{
            "from": "919876543210", "id": "wamid.AAA",
            "timestamp": "1719580800", "type": "text",
            "text": {"body": "Hi, do you do laser?"},
        }],
    }}]}]}


def test_extract_text_message():
    msgs = extract_inbound_messages(_text_payload())
    assert len(msgs) == 1
    m = msgs[0]
    assert m["wa_id"] == "919876543210"
    assert m["profile_name"] == "Asha Rao"
    assert m["msg_type"] == "text"
    assert m["body"] == "Hi, do you do laser?"
    assert m["wa_message_id"] == "wamid.AAA"


def test_extract_media_with_caption():
    payload = {"entry": [{"changes": [{"value": {
        "messages": [{
            "from": "919812345678", "id": "wamid.IMG", "type": "image",
            "image": {"caption": "my skin"},
        }],
    }}]}]}
    m = extract_inbound_messages(payload)[0]
    assert m["msg_type"] == "image"
    assert m["body"].startswith("[image]")
    assert "my skin" in m["body"]


def test_status_payload_is_not_inbound():
    payload = {"entry": [{"changes": [{"value": {
        "statuses": [{"id": "wamid.X", "status": "delivered"}],
    }}]}]}
    assert extract_inbound_messages(payload) == []


def test_empty_payload():
    assert extract_inbound_messages({}) == []
    assert extract_inbound_messages({"entry": []}) == []


# ─── Phone + name + time helpers ────────────────────────────────────────────

@pytest.mark.parametrize("raw,expected", [
    ("919876543210", "+919876543210"),
    ("9876543210", "+919876543210"),
    ("+91 98765 43210", "+919876543210"),
])
def test_e164(raw, expected):
    assert _to_e164(raw) == expected


def test_display_name_uses_profile():
    assert _display_name("Asha Rao", "919876543210") == "Asha Rao"


def test_display_name_fallback_masks_number():
    assert _display_name(None, "919876543210") == "WhatsApp \u2022\u2022\u2022\u20223210"
    assert _display_name("   ", "919876543210") == "WhatsApp \u2022\u2022\u2022\u20223210"


def test_epoch_parsing():
    dt = _epoch_to_dt("1719580800")
    assert isinstance(dt, datetime) and dt.tzinfo is not None
    assert _epoch_to_dt(None) is None
    assert _epoch_to_dt("nope") is None


# ─── End-to-end wiring (mocked session + LeadService) ───────────────────────

@pytest.mark.asyncio
async def test_process_inbound_creates_lead_with_correct_source(monkeypatch):
    """
    process_inbound_payload should call LeadService.create_lead with
    source=whatsapp_inbound and branch_id=None (shared clinic number).
    """
    db = MagicMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    # No existing message with this wa_message_id (idempotency check).
    exec_result = MagicMock()
    exec_result.first.return_value = None
    db.execute = AsyncMock(return_value=exec_result)

    fake_lead = MagicMock()
    fake_lead.id = uuid4()

    captured = {}

    async def fake_create_lead(**kwargs):
        captured.update(kwargs)
        return fake_lead, True

    record_activity = AsyncMock()

    # Patch LeadService so we don't touch a real DB.
    import app.services.lead_service as ls_mod

    class FakeLeadService:
        def __init__(self, session):
            self.db = session
        create_lead = staticmethod(fake_create_lead)
        _record_activity = record_activity

    monkeypatch.setattr(ls_mod, "LeadService", FakeLeadService)

    summary = await process_inbound_payload(db, _text_payload())

    assert captured["source"] == INBOUND_LEAD_SOURCE
    assert captured["branch_id"] is None
    assert captured["phone"] == "+919876543210"
    assert summary["leads_created"] == 1
    assert summary["persisted"] == 1
    # A WhatsAppMessage row was added and a lead activity recorded.
    assert db.add.called
    assert record_activity.called


@pytest.mark.asyncio
async def test_process_inbound_skips_duplicate_message(monkeypatch):
    """A wa_message_id already seen is skipped without creating a lead."""
    db = MagicMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    # _already_seen → returns a row → duplicate.
    exec_result = MagicMock()
    exec_result.first.return_value = (uuid4(),)
    db.execute = AsyncMock(return_value=exec_result)

    import app.services.lead_service as ls_mod
    create_lead_mock = AsyncMock()

    class FakeLeadService:
        def __init__(self, session): ...
        _record_activity = AsyncMock()

    FakeLeadService.create_lead = create_lead_mock

    monkeypatch.setattr(ls_mod, "LeadService", FakeLeadService)

    summary = await process_inbound_payload(db, _text_payload())

    assert summary["duplicates"] == 1
    assert summary["leads_created"] == 0
    create_lead_mock.assert_not_called()
