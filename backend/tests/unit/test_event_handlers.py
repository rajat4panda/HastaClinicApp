"""Unit tests for ``app.automation.event_handlers`` (P5-01).

These verify the bridge from domain events into the legacy rule engine:

1. The ``EVENT_TO_TRIGGER`` map covers the events automations actually
   need (no_show, completed, package 80%, low stock, batch expiring).
2. ``_envelope_to_context`` translates the event payload into the flat
   dict shape the legacy ``_passes_conditions`` expects.
3. Unmapped events are skipped without raising and without DB load.
4. Events with no ``branch_id`` are skipped with a log line.
5. The ``register()`` function subscribes one handler per mapped event.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.automation.event_handlers import (
    EVENT_TO_TRIGGER,
    _envelope_to_context,
    handle_event,
    register,
)
from app.events.types import EventName


# ── 1. Event-to-trigger mapping coverage ───────────────────────────────────

def test_no_show_maps_to_legacy_trigger():
    assert EVENT_TO_TRIGGER[EventName.APPOINTMENT_NO_SHOW.value] == "APPOINTMENT_NO_SHOW"


def test_completed_maps_to_legacy_trigger():
    assert EVENT_TO_TRIGGER[EventName.APPOINTMENT_COMPLETED.value] == "APPOINTMENT_COMPLETED"


def test_package_80_used_maps_to_package_expiring_trigger():
    """Legacy engine doesn't have a PACKAGE_80_USED trigger; the closest match
    is PACKAGE_EXPIRING. Documented here so a future refactor doesn't
    silently break it.
    """
    assert EVENT_TO_TRIGGER[EventName.PACKAGE_80_USED.value] == "PACKAGE_EXPIRING"


def test_stock_below_par_and_batch_expiring_share_low_stock_trigger():
    """Both inventory events route to LOW_STOCK — the rule library lives
    on the legacy side and wasn't split for two distinct triggers."""
    assert EVENT_TO_TRIGGER[EventName.STOCK_BELOW_PAR.value]     == "LOW_STOCK"
    assert EVENT_TO_TRIGGER[EventName.BATCH_EXPIRING_SOON.value] == "LOW_STOCK"


def test_appointment_booked_is_not_in_trigger_map():
    """Today no rule fires on appointment.booked. If one is added later,
    update EVENT_TO_TRIGGER and update this test (or delete it). Failing
    to do so means automation rules silently never fire — better to fail
    the test loudly."""
    assert EventName.APPOINTMENT_BOOKED.value not in EVENT_TO_TRIGGER


# ── 2. Envelope → context translation ──────────────────────────────────────

def test_envelope_to_context_extracts_standard_fields():
    envelope = {
        "event_id":    "e",
        "event_name":  EventName.APPOINTMENT_NO_SHOW.value,
        "branch_id":   "br-123",
        "entity_id":   "ap-456",
        "entity_type": "Appointment",
        "payload": {
            "appointment_id": "ap-456",
            "patient_id":     "pa-789",
            "patient_name":   "Asha P.",
            "patient_phone":  "+919999999999",
            "patient_email":  "asha@example.com",
            "branch_id":      "br-123",
        },
    }
    ctx = _envelope_to_context(envelope)
    assert ctx["patient_id"]    == "pa-789"
    assert ctx["patient_name"]  == "Asha P."
    assert ctx["patient_phone"] == "+919999999999"
    assert ctx["patient_email"] == "asha@example.com"
    assert ctx["branch_id"]     == "br-123"
    assert ctx["event_name"]    == EventName.APPOINTMENT_NO_SHOW.value
    assert ctx["entity_id"]     == "ap-456"


def test_envelope_to_context_provides_safe_defaults():
    """Sparse payload — no patient_name, no clinic_name. Defaults must not
    leak the literal string ``None`` into rendered messages."""
    envelope = {
        "event_id":   "e",
        "event_name": EventName.STOCK_BELOW_PAR.value,
        "branch_id":  "br-1",
        "payload":    {"item_id": "i", "branch_id": "br-1"},
    }
    ctx = _envelope_to_context(envelope)
    assert ctx["patient_name"] == "Patient"        # safe default
    assert ctx["clinic_name"]  == "HASTA Clinic"   # safe default
    assert ctx["patient_phone"] is None
    assert ctx["patient_email"] is None


def test_envelope_to_context_preserves_raw_payload_under_event_payload_key():
    """Rules that opt into the richer per-event shape can read it."""
    payload = {
        "patient_package_id": "pkg-1",
        "patient_id":         "p1",
        "branch_id":          "b1",
        "sessions_used":      4,
        "sessions_total":     5,
        "percent_used":       80,
    }
    envelope = {
        "event_id":   "e",
        "event_name": EventName.PACKAGE_80_USED.value,
        "branch_id":  "b1",
        "payload":    payload,
    }
    ctx = _envelope_to_context(envelope)
    assert ctx["event_payload"] == payload
    assert ctx["event_payload"]["sessions_used"] == 4


# ── 3. handle_event short-circuits ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_handle_event_ignores_unmapped_events():
    """An event with no entry in EVENT_TO_TRIGGER must not even open
    a session — that would be wasted DB load on every booked event."""
    factory = MagicMock()
    factory.return_value = MagicMock()  # would error if called

    envelope = {
        "event_name": EventName.APPOINTMENT_BOOKED.value,
        "branch_id":  "b1",
        "payload":    {"appointment_id": "a", "patient_id": "p", "branch_id": "b1"},
    }
    await handle_event(envelope, factory)

    factory.assert_not_called()


@pytest.mark.asyncio
async def test_handle_event_skips_events_missing_branch_id():
    """An automation-driving event without a branch is unactionable."""
    factory = MagicMock()
    envelope = {
        "event_name": EventName.APPOINTMENT_NO_SHOW.value,
        "branch_id":  None,
        "payload":    {"appointment_id": "a"},
    }
    await handle_event(envelope, factory)
    factory.assert_not_called()


# ── 4. register() wires every mapped event ─────────────────────────────────

def test_register_subscribes_bridge_for_every_mapped_event():
    """register() must subscribe the bridge to every event in the map.

    This is the test that catches the regression where someone adds an
    EventName to EVENT_TO_TRIGGER but forgets to update the registration
    site — events would publish but nothing would react.

    Note: register() also wires sibling handlers (treatment_completed,
    package_upsell, no_show_fee, referral_completion). We don't pin
    their exact count here — that's their own modules' concern — we
    only verify the legacy bridge wiring is correct.
    """
    dispatcher = MagicMock()
    register(dispatcher)

    # Among ALL the subscribe calls, every EVENT_TO_TRIGGER key must
    # have at least one subscription pointing at handle_event.
    bridge_subs = {
        call.args[0].value
        for call in dispatcher.subscribe.call_args_list
        if call.args[1] is handle_event
    }
    assert bridge_subs == set(EVENT_TO_TRIGGER.keys())

    # Total subscribe count = mapped events (bridge) + sibling handlers
    # registered in event_handlers.register(). This count has grown across
    # sprints — keep it in sync with app.automation.event_handlers.register:
    #
    #   S6:    treatment_completed, package_upsell, no_show_fee (3 subs each 1 event)
    #   S9-11: referral_completion (1 sub)
    #   S11:   progress_alerts (1 sub)
    #   S12:   lead_hot (1 sub)
    #   S14:   incentives (multiple subs — see register())
    #   S15:   recommendations_conversion (1 sub)
    #   S15.7: recommendations_whatsapp (1 sub)
    #   S16:   campaign_enroller (3 subs: lead/package/recommendation)
    #          campaign_conversion (1 sub: invoice.finalized)
    #
    # Rather than pin the exact count (which churns each sprint), we now
    # assert that EVERY sibling register() was reached by checking each
    # subscriber module appears at least once in the call list.
    expected_modules = {
        "app.automation.treatment_completed",
        "app.automation.package_upsell",
        "app.automation.no_show_fee",
        "app.automation.referral_completion",
        "app.automation.progress_alerts",
        "app.automation.lead_hot",
        "app.automation.incentives",
        "app.automation.recommendations_conversion",
        "app.automation.recommendations_whatsapp",
        "app.automation.campaign_enroller",
        "app.automation.campaign_conversion",
    }
    actual_modules = {
        call.args[1].__module__ for call in dispatcher.subscribe.call_args_list
        if call.args[1] is not handle_event
    }
    missing = expected_modules - actual_modules
    assert not missing, f"sibling handler modules not subscribed: {missing}"
