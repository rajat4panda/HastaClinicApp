"""Unit tests for ``app.automation.treatment_completed.handle_completed`` (P5-04).

The handler has two jobs and a defensive layer. Each is tested:

1. **Bad input is logged and skipped** — missing or malformed
   appointment_id should not crash the dispatcher.
2. **Service is invoked with the right appointment_id** — the
   handler must extract from envelope correctly.
3. **register() subscribes to the right event with the right callable.**
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.automation.treatment_completed import handle_completed, register
from app.events.types import EventName
from app.services.treatment_completed_service import CompletionResult


# ── Helpers ─────────────────────────────────────────────────────────────────

def _envelope(appointment_id: str | None = None) -> dict:
    return {
        "event_id":    str(uuid4()),
        "event_name":  EventName.APPOINTMENT_COMPLETED.value,
        "branch_id":   str(uuid4()),
        "entity_id":   appointment_id or str(uuid4()),
        "entity_type": "Appointment",
        "payload": {
            "appointment_id": appointment_id or str(uuid4()),
            "patient_id":     str(uuid4()),
            "branch_id":      str(uuid4()),
        },
    }


def _result(scheduled: int = 4, skipped: int = 0) -> CompletionResult:
    return CompletionResult(
        appointment_id        = uuid4(),
        is_new                = scheduled > 0,
        scheduled_count       = scheduled,
        skipped_count         = skipped,
        consumables_deducted  = False,
    )


# ── 1. Bad input handling ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_handler_skips_envelope_without_appointment_id():
    envelope = {"event_name": "appointment.completed", "payload": {}}
    factory  = MagicMock()
    with patch("app.automation.treatment_completed._schedule_followups") as sched:
        await handle_completed(envelope, factory)
        sched.assert_not_called()


@pytest.mark.asyncio
async def test_handler_skips_malformed_appointment_id():
    envelope = {
        "event_name": "appointment.completed",
        "payload":    {"appointment_id": "not-a-uuid"},
    }
    factory = MagicMock()
    with patch("app.automation.treatment_completed._schedule_followups") as sched:
        await handle_completed(envelope, factory)
        sched.assert_not_called()


@pytest.mark.asyncio
async def test_handler_does_not_raise_on_bad_input():
    """Critical: handler exceptions kill the dispatcher loop. Must swallow."""
    envelope = {"event_name": "appointment.completed"}    # no payload at all
    factory  = MagicMock()
    # No raise == pass.
    await handle_completed(envelope, factory)


# ── 2. Service invocation ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_handler_passes_appointment_id_to_service():
    appt_id = str(uuid4())
    envelope = _envelope(appt_id)
    factory  = MagicMock()

    with patch(
        "app.automation.treatment_completed._schedule_followups",
        new=AsyncMock(return_value=_result()),
    ) as sched:
        await handle_completed(envelope, factory)

    sched.assert_awaited_once()
    call_args = sched.await_args.args
    # First positional arg is the parsed UUID.
    assert str(call_args[0]) == appt_id
    assert call_args[1] is factory


@pytest.mark.asyncio
async def test_handler_logs_idempotent_path(caplog):
    """When all four touches already existed, log says 'idempotent return'."""
    import logging
    caplog.set_level(logging.INFO)

    with patch(
        "app.automation.treatment_completed._schedule_followups",
        new=AsyncMock(return_value=_result(scheduled=0, skipped=4)),
    ):
        await handle_completed(_envelope(), MagicMock())

    assert any(
        "idempotent return" in rec.message.lower()
        for rec in caplog.records
    )


@pytest.mark.asyncio
async def test_handler_logs_first_time_path(caplog):
    """When first event arrival, log says 'scheduled N follow-ups'."""
    import logging
    caplog.set_level(logging.INFO)

    with patch(
        "app.automation.treatment_completed._schedule_followups",
        new=AsyncMock(return_value=_result(scheduled=4, skipped=0)),
    ):
        await handle_completed(_envelope(), MagicMock())

    assert any(
        "scheduled 4 follow-ups" in rec.message.lower()
        for rec in caplog.records
    )


# ── 3. register() ──────────────────────────────────────────────────────────

def test_register_subscribes_to_completed_event():
    dispatcher = MagicMock()
    register(dispatcher)

    dispatcher.subscribe.assert_called_once()
    call = dispatcher.subscribe.call_args
    assert call.args[0] == EventName.APPOINTMENT_COMPLETED
    assert call.args[1].__name__ == "handle_completed"
