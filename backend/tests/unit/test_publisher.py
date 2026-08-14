"""Unit tests for ``app.events.publisher`` (P5-01).

Three things matter here, and each gets its own test:

1. **Payload validation rejects missing required keys.** This is the
   only schema enforcement we have on events — every consumer trusts
   that ``event_id``, ``patient_id`` etc. are present. If validation
   silently accepts a malformed payload, downstream rules either fire
   on garbage or silently skip.

2. **The DB row is added to the caller's session, not committed.** The
   bus is a participant in the caller's transaction, not a sibling.
   If we accidentally call ``session.commit()`` inside ``publish_event``
   the caller loses transaction atomicity.

3. **The Redis publish is scheduled for after-commit, not immediately.**
   Publishing before commit would broadcast a phantom event whenever
   the caller's transaction rolled back. The listener must register
   on the sync session with ``once=True``.

These tests run without Postgres or Redis. The session is a MagicMock
configured to expose a ``sync_session`` and an awaitable ``flush``.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from app.events.publisher import _channel_for, publish_event
from app.events.types import EventName


# ── Helpers ─────────────────────────────────────────────────────────────────

def _make_session():
    """Build a session double that mimics SQLAlchemy 2.0 async + sync session.

    The publisher calls ``session.add(...)``, ``await session.flush()``, and
    reads ``session.sync_session`` to attach the after-commit listener. We
    record everything so tests can assert on it.
    """
    session = MagicMock()
    session.add   = MagicMock()
    session.flush = AsyncMock()
    # ``sync_session`` is the attribute the publisher reads to attach the
    # after-commit listener. Any object SQLAlchemy's ``event.listen`` accepts
    # works — MagicMock satisfies that by being a "target" object SQLAlchemy
    # internally tries to register against. We don't run real SQLA event
    # plumbing here; instead the publisher's call to sa_event.listen is
    # captured by patching it at the module level (see test below).
    session.sync_session = MagicMock()
    return session


def _valid_payload(event: EventName) -> dict:
    """Build a minimum-valid payload for any EventName.

    Reads the required keys directly from the registry so adding a new
    event with new required keys updates this helper automatically.
    """
    from app.events.types import REQUIRED_PAYLOAD_KEYS
    return {key: f"placeholder-{key}" for key in REQUIRED_PAYLOAD_KEYS[event]}


# ── 1. Payload validation ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_publish_rejects_missing_required_keys():
    """Missing a required key is a programmer error — fail loudly."""
    session = _make_session()
    bad_payload = {"appointment_id": "abc"}  # missing patient_id, branch_id

    with pytest.raises(ValueError) as exc_info:
        await publish_event(
            session,
            EventName.APPOINTMENT_NO_SHOW,
            payload=bad_payload,
        )

    msg = str(exc_info.value)
    assert "appointment.no_show" in msg
    assert "patient_id" in msg
    assert "branch_id" in msg
    # Critical: nothing should have been added to the session — a
    # validation failure must not leave a stub row behind.
    session.add.assert_not_called()
    session.flush.assert_not_awaited()


@pytest.mark.asyncio
async def test_publish_accepts_minimum_required_payload(monkeypatch):
    """Payload with exactly the required keys passes validation."""
    # Suppress the after-commit listener — it imports redis_client which
    # would fail without a configured redis URL. Other tests cover the
    # listener registration directly.
    monkeypatch.setattr(
        "app.events.publisher.sa_event.listen",
        MagicMock(),
    )

    session = _make_session()
    payload = _valid_payload(EventName.APPOINTMENT_NO_SHOW)

    row = await publish_event(
        session,
        EventName.APPOINTMENT_NO_SHOW,
        branch_id=uuid4(),
        entity_type="Appointment",
        entity_id=uuid4(),
        payload=payload,
    )

    session.add.assert_called_once()
    session.flush.assert_awaited_once()
    assert row.event_name == EventName.APPOINTMENT_NO_SHOW.value
    assert row.payload    == payload


@pytest.mark.asyncio
async def test_publish_extra_keys_are_allowed(monkeypatch):
    """Required-keys is a *minimum*. Extra keys are normal and allowed."""
    monkeypatch.setattr("app.events.publisher.sa_event.listen", MagicMock())

    session = _make_session()
    payload = _valid_payload(EventName.APPOINTMENT_COMPLETED)
    payload["doctor_id"]      = "doc-123"
    payload["treatment_type"] = "laser"
    payload["completed_at_iso"] = "2026-04-26T10:30:00+05:30"

    row = await publish_event(
        session,
        EventName.APPOINTMENT_COMPLETED,
        payload=payload,
    )
    assert row.payload["doctor_id"]      == "doc-123"
    assert row.payload["treatment_type"] == "laser"


# ── 2. Session participation ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_publish_adds_to_session_does_not_commit(monkeypatch):
    """The bus must NOT call ``session.commit()`` — the caller owns commit."""
    monkeypatch.setattr("app.events.publisher.sa_event.listen", MagicMock())

    session = _make_session()
    session.commit = AsyncMock()

    await publish_event(
        session,
        EventName.INVOICE_FINALIZED,
        payload=_valid_payload(EventName.INVOICE_FINALIZED),
    )

    session.add.assert_called_once()
    session.flush.assert_awaited_once()
    # The critical assertion: bus participates, doesn't commit.
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_publish_uses_caller_supplied_event_id(monkeypatch):
    """Idempotent re-publishes: same event_id ⇒ same row identity."""
    monkeypatch.setattr("app.events.publisher.sa_event.listen", MagicMock())

    session  = _make_session()
    fixed_id = UUID("11111111-1111-1111-1111-111111111111")

    row = await publish_event(
        session,
        EventName.PAYMENT_CAPTURED,
        payload=_valid_payload(EventName.PAYMENT_CAPTURED),
        event_id=fixed_id,
    )
    assert row.event_id == fixed_id


@pytest.mark.asyncio
async def test_publish_generates_event_id_when_omitted(monkeypatch):
    """If the caller doesn't supply event_id, the bus generates one."""
    monkeypatch.setattr("app.events.publisher.sa_event.listen", MagicMock())

    session = _make_session()

    row1 = await publish_event(
        session,
        EventName.PAYMENT_CAPTURED,
        payload=_valid_payload(EventName.PAYMENT_CAPTURED),
    )
    row2 = await publish_event(
        session,
        EventName.PAYMENT_CAPTURED,
        payload=_valid_payload(EventName.PAYMENT_CAPTURED),
    )

    assert row1.event_id != row2.event_id
    assert isinstance(row1.event_id, UUID)
    assert isinstance(row2.event_id, UUID)


# ── 3. After-commit listener registration ──────────────────────────────────

@pytest.mark.asyncio
async def test_publish_registers_after_commit_listener_once(monkeypatch):
    """The listener must be registered with once=True so it fires exactly once.

    Without ``once=True``, a session that publishes one event then commits
    twice (rare but possible — flush + manual commit + nested commit) would
    publish the event twice on Redis, bypassing the table's UNIQUE
    constraint and bypassing dispatcher dedup.
    """
    listen_mock = MagicMock()
    monkeypatch.setattr("app.events.publisher.sa_event.listen", listen_mock)

    session = _make_session()
    await publish_event(
        session,
        EventName.STOCK_BELOW_PAR,
        payload=_valid_payload(EventName.STOCK_BELOW_PAR),
    )

    listen_mock.assert_called_once()
    args, kwargs = listen_mock.call_args
    # Positional: (target, event_name, handler).
    assert args[0] is session.sync_session
    assert args[1] == "after_commit"
    assert callable(args[2])
    assert kwargs.get("once") is True


# ── 4. Channel naming ──────────────────────────────────────────────────────

def test_channel_name_format():
    """Channel format is stable wire — pinned so subscribers don't drift."""
    assert _channel_for("appointment.no_show") == "hasta:events:appointment.no_show"
    assert _channel_for("invoice.finalized")   == "hasta:events:invoice.finalized"
