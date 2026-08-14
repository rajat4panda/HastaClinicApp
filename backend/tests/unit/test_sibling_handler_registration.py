"""
S10-09/10/11 regression guard: ensure all four sibling event handlers
are wired by ``event_handlers.register(dispatcher)``.

History: In S9 we discovered that ``treatment_completed``,
``package_upsell``, and ``no_show_fee`` had ``register()`` functions
defined but nobody was calling them — the dispatcher never knew about
the handlers, so the events fired but nothing reacted. The fix
(S9-P3) was to call all four sibling registrations inside
``event_handlers.register()``. This test pins that contract so a
future refactor doesn't accidentally re-orphan them.

These tests intentionally use MagicMock — we don't care about handler
internals here (each handler has its own unit-test file). We only
care that the *wiring* is correct.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.automation.event_handlers import register as register_all
from app.events.types import EventName


def test_all_four_sibling_handlers_register_against_completed_no_show_and_package_events():
    """
    After register(dispatcher) runs, the dispatcher should have
    subscriptions for:
      - APPOINTMENT_COMPLETED (treatment_completed + referral_completion + bridge)
      - APPOINTMENT_NO_SHOW   (no_show_fee + bridge)
      - PACKAGE_80_USED       (package_upsell + bridge)

    The exact subscriber counts per event vary by which bridge events
    are mapped in EVENT_TO_TRIGGER, but each of these three events
    MUST have at least one subscription beyond the bridge.
    """
    dispatcher = MagicMock()
    register_all(dispatcher)

    subscribed_events = {
        call.args[0] for call in dispatcher.subscribe.call_args_list
    }

    # The three events with sibling handlers
    assert EventName.APPOINTMENT_COMPLETED in subscribed_events
    assert EventName.APPOINTMENT_NO_SHOW   in subscribed_events
    assert EventName.PACKAGE_80_USED       in subscribed_events


def test_appointment_completed_has_at_least_three_subscribers():
    """
    APPOINTMENT_COMPLETED should have at least three subscribers:
      - The legacy bridge (event_handlers.handle_event)
      - treatment_completed.handle_completed (P5-04)
      - referral_completion.handle_completed_for_referral (S9-11)

    A regression that re-orphaned any one of them would drop this count.
    """
    dispatcher = MagicMock()
    register_all(dispatcher)

    completed_subs = [
        call for call in dispatcher.subscribe.call_args_list
        if call.args[0] == EventName.APPOINTMENT_COMPLETED
    ]
    assert len(completed_subs) >= 3, (
        f"Expected at least 3 subscribers to APPOINTMENT_COMPLETED, "
        f"got {len(completed_subs)} — was a handler re-orphaned?"
    )


def test_appointment_no_show_has_no_show_fee_handler():
    """no_show_fee.handle_no_show must subscribe to APPOINTMENT_NO_SHOW."""
    dispatcher = MagicMock()
    register_all(dispatcher)

    no_show_subs = [
        call for call in dispatcher.subscribe.call_args_list
        if call.args[0] == EventName.APPOINTMENT_NO_SHOW
    ]
    # At least one of them is the no_show_fee handler (other is the bridge)
    handler_names = [call.args[1].__name__ for call in no_show_subs]
    assert "handle_no_show" in handler_names, (
        f"no_show_fee handler not subscribed; current: {handler_names}"
    )


def test_package_80_used_has_upsell_handler():
    """package_upsell.handle_package_80_used must subscribe to PACKAGE_80_USED."""
    dispatcher = MagicMock()
    register_all(dispatcher)

    pkg_subs = [
        call for call in dispatcher.subscribe.call_args_list
        if call.args[0] == EventName.PACKAGE_80_USED
    ]
    handler_names = [call.args[1].__name__ for call in pkg_subs]
    assert "handle_package_80_used" in handler_names, (
        f"package_upsell handler not subscribed; current: {handler_names}"
    )


def test_referral_completion_subscribes_to_completed():
    """referral_completion handler (S9-11) must subscribe to APPOINTMENT_COMPLETED."""
    dispatcher = MagicMock()
    register_all(dispatcher)

    completed_subs = [
        call for call in dispatcher.subscribe.call_args_list
        if call.args[0] == EventName.APPOINTMENT_COMPLETED
    ]
    handler_names = [call.args[1].__name__ for call in completed_subs]
    assert "handle_completed_for_referral" in handler_names, (
        f"referral_completion handler not subscribed; current: {handler_names}"
    )


# ── S16 marketing automation regression guards ───────────────────────────────


def test_s16_campaign_enroller_subscribes_to_three_events():
    """campaign_enroller (S16) must subscribe to:
      LEAD_SCORE_BUCKET_CROSSED, PACKAGE_80_USED, RECOMMENDATION_GENERATED.
    These are the three events HCOS specifies as marketing triggers."""
    dispatcher = MagicMock()
    register_all(dispatcher)

    enroller_handler_names = {
        "handle_lead_score_crossed",
        "handle_package_80_used",
        "handle_recommendation_generated",
    }
    seen = {
        call.args[1].__name__ for call in dispatcher.subscribe.call_args_list
        if call.args[1].__name__ in enroller_handler_names
        and call.args[1].__module__ == "app.automation.campaign_enroller"
    }
    missing = enroller_handler_names - seen
    assert not missing, (
        f"S16 enroller handlers missing subscriptions: {missing}. "
        f"event_handlers.register() must call campaign_enroller.register()."
    )


def test_s16_campaign_conversion_subscribes_to_invoice_finalized():
    """campaign_conversion (S16) must subscribe to INVOICE_FINALIZED to
    attribute invoices back to enrollment touchpoints."""
    dispatcher = MagicMock()
    register_all(dispatcher)

    inv_subs = [
        call for call in dispatcher.subscribe.call_args_list
        if call.args[0] == EventName.INVOICE_FINALIZED
        and call.args[1].__module__ == "app.automation.campaign_conversion"
    ]
    assert inv_subs, (
        "S16 campaign_conversion not wired to INVOICE_FINALIZED. "
        "event_handlers.register() must call campaign_conversion.register()."
    )
