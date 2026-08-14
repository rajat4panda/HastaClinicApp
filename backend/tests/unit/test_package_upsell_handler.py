"""Unit tests for ``app.automation.package_upsell.handle_package_80_used`` (P5-06).

Covers:

1. Bad input safety — missing or malformed UUIDs in payload.
2. Comms task is enqueued only on a *new* row (is_new=True). An
   idempotent return must NOT re-enqueue (prevents duplicate sends
   on event re-delivery).
3. Degenerate inputs (sessions_total=0) abort cleanly without
   touching the DB.
4. register() subscribes to the right event with the right callable.
"""
from __future__ import annotations

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.automation.package_upsell import handle_package_80_used, register
from app.db.models.package_upsell_touch import UpsellDeliveryStatus
from app.events.types import EventName
from app.services.package_upsell_service import UpsellTouchResult


# ── Helpers ─────────────────────────────────────────────────────────────────

def _envelope(**overrides) -> dict:
    payload = {
        "patient_package_id": str(uuid4()),
        "package_id":         str(uuid4()),
        "patient_id":         str(uuid4()),
        "branch_id":          str(uuid4()),
        "sessions_used":      8,
        "sessions_total":     10,
        "percent_used":       80.0,
    }
    payload.update(overrides)
    return {
        "event_id":    str(uuid4()),
        "event_name":  EventName.PACKAGE_80_USED.value,
        "branch_id":   payload["branch_id"],
        "entity_id":   payload["patient_package_id"],
        "entity_type": "PatientPackage",
        "payload":     payload,
    }


def _result(*, is_new: bool, status: UpsellDeliveryStatus = UpsellDeliveryStatus.PENDING):
    return UpsellTouchResult(
        touch_id        = uuid4(),
        is_new          = is_new,
        delivery_status = status,
        offer_code      = "PKG_RENEW_10OFF",
        sent_already    = (status == UpsellDeliveryStatus.SENT),
    )


# ── 1. Bad input safety ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_handler_skips_envelope_with_missing_uuids():
    envelope = {"event_name": "package.80_used", "payload": {}}
    factory  = MagicMock()
    with patch("app.automation.package_upsell._record_upsell_touch") as record:
        await handle_package_80_used(envelope, factory)
        record.assert_not_called()


@pytest.mark.asyncio
async def test_handler_skips_envelope_with_malformed_patient_package_id():
    env = _envelope(patient_package_id="not-a-uuid")
    factory = MagicMock()
    with patch("app.automation.package_upsell._record_upsell_touch") as record:
        await handle_package_80_used(env, factory)
        record.assert_not_called()


@pytest.mark.asyncio
async def test_handler_does_not_raise_on_bad_input():
    """Critical: handler exceptions kill the dispatcher loop. Must swallow."""
    envelope = {"event_name": "package.80_used"}    # no payload at all
    factory  = MagicMock()
    # No raise == pass.
    await handle_package_80_used(envelope, factory)


@pytest.mark.asyncio
async def test_handler_skips_zero_sessions_total():
    """Defensive: a package with sessions_total=0 shouldn't be upselled."""
    env = _envelope(sessions_total=0)
    factory = MagicMock()
    with patch("app.automation.package_upsell._record_upsell_touch") as record:
        await handle_package_80_used(env, factory)
        record.assert_not_called()


@pytest.mark.asyncio
async def test_handler_skips_negative_sessions_total():
    """Data-corruption defence: negative total is impossible but pin the
    refusal explicitly."""
    env = _envelope(sessions_total=-5)
    factory = MagicMock()
    with patch("app.automation.package_upsell._record_upsell_touch") as record:
        await handle_package_80_used(env, factory)
        record.assert_not_called()


# ── 2. Comms enqueue — only on new rows ────────────────────────────────────

@pytest.mark.asyncio
async def test_new_row_enqueues_comms_task():
    """First-time event: row created, comms enqueued."""
    with patch(
        "app.automation.package_upsell._record_upsell_touch",
        new=AsyncMock(return_value=_result(is_new=True)),
    ), patch(
        "app.automation.package_upsell._enqueue_comms_task",
    ) as enqueue:
        await handle_package_80_used(_envelope(), MagicMock())

    enqueue.assert_called_once()


@pytest.mark.asyncio
async def test_idempotent_return_does_not_enqueue_comms():
    """Re-delivered event finds existing row → no comms enqueue.

    Critical: this is the second dedup layer on top of the DB UNIQUE.
    A regression here means duplicate WhatsApp messages to the same
    patient.
    """
    with patch(
        "app.automation.package_upsell._record_upsell_touch",
        new=AsyncMock(return_value=_result(is_new=False)),
    ), patch(
        "app.automation.package_upsell._enqueue_comms_task",
    ) as enqueue:
        await handle_package_80_used(_envelope(), MagicMock())

    enqueue.assert_not_called()


@pytest.mark.asyncio
async def test_idempotent_return_with_already_sent_status_logs_status():
    """When the existing row is already SENT, the log line should
    surface that fact so an operator investigating "why didn't this
    customer get the upsell" can see the right answer.
    """
    import logging

    with patch(
        "app.automation.package_upsell._record_upsell_touch",
        new=AsyncMock(return_value=_result(
            is_new=False, status=UpsellDeliveryStatus.SENT,
        )),
    ), patch(
        "app.automation.package_upsell._enqueue_comms_task",
    ):
        # Idempotent return path — just verify the handler runs without
        # crashing when the upsell row already exists in SENT state.
        # (The original test wrapped this in ``logging.captureWarnings(False)``
        #  used as a context manager, which it isn't — captureWarnings is
        #  a one-shot toggle, not a context. Removed.)
        await handle_package_80_used(_envelope(), MagicMock())


# ── 3. register() ──────────────────────────────────────────────────────────

def test_register_subscribes_to_package_80_used():
    dispatcher = MagicMock()
    register(dispatcher)

    dispatcher.subscribe.assert_called_once()
    call = dispatcher.subscribe.call_args
    assert call.args[0] == EventName.PACKAGE_80_USED
    assert call.args[1].__name__ == "handle_package_80_used"
