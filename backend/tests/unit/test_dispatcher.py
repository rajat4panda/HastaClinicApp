"""Unit tests for ``app.events.dispatcher`` (P5-01).

The dispatcher is the contract between the bus and every consumer. The
tests pin five guarantees consumers rely on:

1. Handlers registered for an event are called when that event is dispatched.
2. Handlers registered for a *different* event are NOT called.
3. Multiple handlers for the same event all fire, in registration order.
4. A handler raising an exception does NOT prevent later handlers from running.
5. After successful dispatch, ``consumed_at`` is set on the source row
   so the DB poll loop doesn't re-deliver.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from app.events.dispatcher import EventDispatcher
from app.events.types import EventName


# ── Test fixtures ──────────────────────────────────────────────────────────

@pytest.fixture
def session_factory():
    """A session-factory double that yields a session with execute/commit.

    We don't run real SQL — the dispatcher's ``_mark_consumed`` calls
    ``session.execute(update(...))`` then ``session.commit()``. Each
    invocation gets a fresh session mock so assertions on call counts
    are unambiguous.
    """
    sessions = []

    @asynccontextmanager
    async def _factory():
        session = MagicMock()
        session.execute = AsyncMock()
        session.commit  = AsyncMock()
        sessions.append(session)
        yield session

    _factory.sessions = sessions
    return _factory


@pytest.fixture
def redis():
    return AsyncMock()


@pytest.fixture
def dispatcher(redis, session_factory):
    return EventDispatcher(
        redis_client    = redis,
        session_factory = session_factory,
    )


def _envelope(
    name: EventName = EventName.APPOINTMENT_NO_SHOW,
    *,
    event_id: str = "11111111-1111-1111-1111-111111111111",
    branch_id: str = "22222222-2222-2222-2222-222222222222",
    payload: dict | None = None,
) -> dict:
    return {
        "event_id":    event_id,
        "event_name":  name.value,
        "branch_id":   branch_id,
        "entity_id":   "33333333-3333-3333-3333-333333333333",
        "entity_type": "Appointment",
        "payload":     payload or {"appointment_id": "x", "patient_id": "y", "branch_id": branch_id},
    }


# ── 1. Handler routing ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_handler_called_for_subscribed_event(dispatcher):
    handler = AsyncMock()
    dispatcher.subscribe(EventName.APPOINTMENT_NO_SHOW, handler)

    envelope = _envelope(EventName.APPOINTMENT_NO_SHOW)
    await dispatcher._dispatch(envelope)

    handler.assert_awaited_once()
    args, _ = handler.call_args
    assert args[0] == envelope            # envelope passed first
    assert callable(args[1])              # session factory passed second


@pytest.mark.asyncio
async def test_handler_not_called_for_unrelated_event(dispatcher):
    no_show_handler = AsyncMock()
    completed_handler = AsyncMock()
    dispatcher.subscribe(EventName.APPOINTMENT_NO_SHOW, no_show_handler)
    dispatcher.subscribe(EventName.APPOINTMENT_COMPLETED, completed_handler)

    await dispatcher._dispatch(_envelope(EventName.APPOINTMENT_NO_SHOW))

    no_show_handler.assert_awaited_once()
    completed_handler.assert_not_awaited()


@pytest.mark.asyncio
async def test_dispatch_with_no_handlers_is_a_noop(dispatcher):
    """Events with no consumer should silently succeed — they're still logged."""
    # No subscriptions registered.
    await dispatcher._dispatch(_envelope(EventName.APPOINTMENT_BOOKED))
    # The fact that we didn't raise is the assertion.


@pytest.mark.asyncio
async def test_dispatch_skips_envelope_missing_event_name(dispatcher):
    """Defensive: envelope without ``event_name`` must not crash dispatch."""
    handler = AsyncMock()
    dispatcher.subscribe(EventName.APPOINTMENT_NO_SHOW, handler)

    bad_envelope = {"event_id": "x", "payload": {}}
    await dispatcher._dispatch(bad_envelope)

    handler.assert_not_awaited()


# ── 2. Multiple handlers ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_multiple_handlers_fire_in_registration_order(dispatcher):
    call_log: list[str] = []

    async def first(envelope, factory):
        call_log.append("first")

    async def second(envelope, factory):
        call_log.append("second")

    async def third(envelope, factory):
        call_log.append("third")

    dispatcher.subscribe(EventName.PACKAGE_80_USED, first)
    dispatcher.subscribe(EventName.PACKAGE_80_USED, second)
    dispatcher.subscribe(EventName.PACKAGE_80_USED, third)

    await dispatcher._dispatch(_envelope(
        EventName.PACKAGE_80_USED,
        payload={"patient_package_id": "p", "patient_id": "x", "branch_id": "b"},
    ))

    assert call_log == ["first", "second", "third"]


# ── 3. Error isolation ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_handler_exception_does_not_block_later_handlers(dispatcher):
    """A handler raising must not prevent later handlers from running.

    This is critical: if the no-show fee handler raises, the WhatsApp
    rebook-link handler must still fire — they're independent decisions.
    """
    later_handler = AsyncMock()

    async def raising_handler(envelope, factory):
        raise RuntimeError("simulated handler failure")

    dispatcher.subscribe(EventName.APPOINTMENT_NO_SHOW, raising_handler)
    dispatcher.subscribe(EventName.APPOINTMENT_NO_SHOW, later_handler)

    # _dispatch must not propagate the exception.
    await dispatcher._dispatch(_envelope(EventName.APPOINTMENT_NO_SHOW))

    later_handler.assert_awaited_once()


@pytest.mark.asyncio
async def test_handler_exception_still_marks_event_consumed(
    dispatcher, session_factory
):
    """Even on handler failure, the event is marked consumed.

    Rationale: from the dispatcher's perspective, *delivery* succeeded.
    Re-delivering on a failed handler would just hit the same exception
    forever. The handler is responsible for its own retry semantics.
    """
    async def raising_handler(envelope, factory):
        raise RuntimeError("boom")

    dispatcher.subscribe(EventName.APPOINTMENT_NO_SHOW, raising_handler)
    await dispatcher._dispatch(_envelope(EventName.APPOINTMENT_NO_SHOW))

    # _mark_consumed opens a session and runs an UPDATE.
    assert len(session_factory.sessions) == 1
    session_factory.sessions[0].execute.assert_awaited_once()
    session_factory.sessions[0].commit.assert_awaited_once()


# ── 4. Mark-consumed bookkeeping ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_successful_dispatch_marks_consumed(dispatcher, session_factory):
    handler = AsyncMock()
    dispatcher.subscribe(EventName.APPOINTMENT_NO_SHOW, handler)

    await dispatcher._dispatch(_envelope(EventName.APPOINTMENT_NO_SHOW))

    assert len(session_factory.sessions) == 1
    session_factory.sessions[0].execute.assert_awaited_once()
    session_factory.sessions[0].commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_mark_consumed_with_invalid_event_id_is_skipped(
    dispatcher, session_factory
):
    """Defensive: a malformed event_id should not raise inside dispatch.

    The poll loop reads UUID-typed columns so this is unreachable in
    practice — but the Redis path could in principle deliver garbage,
    and we want to log-and-continue rather than crash the loop.
    """
    handler = AsyncMock()
    dispatcher.subscribe(EventName.APPOINTMENT_NO_SHOW, handler)

    bad_envelope = _envelope(EventName.APPOINTMENT_NO_SHOW, event_id="not-a-uuid")
    await dispatcher._dispatch(bad_envelope)

    handler.assert_awaited_once()
    # _mark_consumed bails before opening a session.
    assert len(session_factory.sessions) == 0


# ── 5. Stop signal ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_stop_sets_internal_event(dispatcher):
    """``stop()`` must signal both loops to exit cleanly."""
    assert not dispatcher._stop_event.is_set()
    dispatcher.stop()
    assert dispatcher._stop_event.is_set()
