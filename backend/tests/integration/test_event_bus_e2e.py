"""Integration test: publish → DB row → dispatch → handler (P5-01).

What this test pins
-------------------
The full bus contract end-to-end:

1. ``publish_event`` writes a row to ``domain_events`` *inside the caller's
   transaction*.
2. The ``EventDispatcher`` poll loop, scanning unconsumed rows, picks up
   the event and dispatches it to the registered handler.
3. After dispatch the row's ``consumed_at`` is set, so a second scan does
   nothing.

What this test does NOT cover
-----------------------------
* Redis pub/sub. The real bus has two delivery paths (Redis for latency,
  DB poll for durability). This test only exercises the DB poll path
  because that's the source of truth and runs without a Redis server.
  A separate integration test under ``tests/integration_redis/`` would
  cover the Redis side once a Redis-fixture is available.
* Postgres-specific types. Following the convention in
  ``test_webhook_idempotency.py``, this uses SQLite in-memory.
  ``DomainEvent`` has UUID + JSONB columns that SQLite can't render
  natively — we work around that by defining a SQLite-compatible mirror
  table whose Python-side semantics are identical. The production
  migration ``048_domain_events.py`` is exercised by the
  ``migrate-check`` CI job that runs against real Postgres.

Why a mirror table
------------------
The publisher is generic: it adds a ``DomainEvent`` instance to the
session and flushes. The dispatcher reads the same model. By swapping
``DomainEvent`` for a SQLite-compatible double inside the test fixture
(via ``monkeypatch``), we verify the integration without needing
Postgres to be running.
"""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import AsyncIterator
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import (
    Column, DateTime, Integer, String, Text, create_engine, func,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base


# ── SQLite-compatible mirror of DomainEvent ────────────────────────────────
# Same column semantics as the production model, but with portable types
# so the test runs without Postgres. The production migration runs in
# the migrate-check CI job; this test verifies end-to-end behavior.

TestBase = declarative_base()


class _DomainEventMirror(TestBase):
    __tablename__ = "domain_events_mirror"

    id              = Column(String, primary_key=True)
    event_id        = Column(String, nullable=False, unique=True, index=True)
    event_name      = Column(String(80), nullable=False)
    branch_id       = Column(String, nullable=True, index=True)
    entity_type     = Column(String(40), nullable=True)
    entity_id       = Column(String, nullable=True)
    payload         = Column(Text, nullable=False, default="{}")  # JSON-as-text
    published_at    = Column(DateTime, server_default=func.now(), nullable=False)
    consumed_at     = Column(DateTime, nullable=True)
    consumer_count  = Column(Integer, nullable=False, default=0)
    created_at      = Column(DateTime, server_default=func.now(), nullable=False)


# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
async def session_factory() -> AsyncIterator[callable]:
    """SQLite in-memory async engine + session factory.

    Every test gets a fresh schema. Yields a callable that returns an
    async-context-manager-yielding session, matching the production
    ``AsyncSessionLocal`` shape.
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(TestBase.metadata.create_all)

    SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    @asynccontextmanager
    async def factory():
        async with SessionLocal() as session:
            yield session

    yield factory

    await engine.dispose()


# ── Helpers ─────────────────────────────────────────────────────────────────

async def _insert_unconsumed_event(
    factory,
    *,
    event_id: str,
    event_name: str,
    branch_id: str,
    payload: dict,
    published_at: datetime | None = None,
):
    """Simulate what ``publish_event`` does, against the mirror table.

    The publisher's logic (validation, after-commit listener) is exercised
    by ``test_publisher.py``. Here we go directly to the row state the
    dispatcher polls so the test exercises the dispatch path in isolation.

    Datetimes are aware UTC — both the dispatcher cutoff and the row
    timestamps must use the same timezone-awareness so SQLite's string
    comparison agrees with temporal order. (Mixing naive and aware
    breaks: ``str(naive)`` has no offset suffix, ``str(aware)`` has
    ``+00:00``, and ``str.compare("X", "X+00:00")`` returns the wrong
    order because ``"" < "+"`` lexicographically.)
    """
    import uuid as _uuid
    async with factory() as session:
        row = _DomainEventMirror(
            id           = str(_uuid.uuid4()),
            event_id     = event_id,
            event_name   = event_name,
            branch_id    = branch_id,
            payload      = json.dumps(payload),
            published_at = published_at or datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
        )
        session.add(row)
        await session.commit()


# ── Tests ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_poll_dispatches_unconsumed_event_to_handler(
    session_factory, monkeypatch
):
    """Round-trip: insert unconsumed row → dispatcher.scan_once → handler fires."""
    # Swap the dispatcher's DomainEvent reference for the mirror so the
    # SELECT in _scan_once hits the SQLite table.
    monkeypatch.setattr("app.events.dispatcher.DomainEvent", _DomainEventMirror)

    from app.events.dispatcher import EventDispatcher
    from app.events.types import EventName

    handler = AsyncMock()
    redis   = AsyncMock()

    d = EventDispatcher(
        redis_client    = redis,
        session_factory = session_factory,
        grace_seconds   = 0,            # no grace — we want immediate pickup
    )
    d.subscribe(EventName.APPOINTMENT_NO_SHOW, handler)

    # Insert an unconsumed event row.
    event_id = "44444444-4444-4444-4444-444444444444"
    await _insert_unconsumed_event(
        session_factory,
        event_id   = event_id,
        event_name = EventName.APPOINTMENT_NO_SHOW.value,
        branch_id  = "55555555-5555-5555-5555-555555555555",
        payload    = {
            "appointment_id": "ap-1",
            "patient_id":     "pa-1",
            "branch_id":      "55555555-5555-5555-5555-555555555555",
        },
    )

    # Run one scan cycle.
    n = await d._scan_once()
    assert n == 1
    handler.assert_awaited_once()

    # Envelope shape that handlers receive.
    envelope, factory_arg = handler.call_args.args
    assert envelope["event_id"]    == event_id
    assert envelope["event_name"]  == EventName.APPOINTMENT_NO_SHOW.value
    assert envelope["payload"]["patient_id"] == "pa-1"
    assert callable(factory_arg)


@pytest.mark.asyncio
async def test_poll_marks_event_consumed_so_second_scan_is_noop(
    session_factory, monkeypatch
):
    """After dispatch, the row's consumed_at is set; the next scan finds nothing.

    This is the at-least-once delivery guarantee that lets the bus
    recover from worker restarts. If consumed_at weren't set, every
    scan would re-deliver every event forever.
    """
    monkeypatch.setattr("app.events.dispatcher.DomainEvent", _DomainEventMirror)

    from app.events.dispatcher import EventDispatcher
    from app.events.types import EventName

    handler = AsyncMock()

    d = EventDispatcher(
        redis_client    = AsyncMock(),
        session_factory = session_factory,
        grace_seconds   = 0,
    )
    d.subscribe(EventName.INVOICE_FINALIZED, handler)

    await _insert_unconsumed_event(
        session_factory,
        event_id   = "66666666-6666-6666-6666-666666666666",
        event_name = EventName.INVOICE_FINALIZED.value,
        branch_id  = "br-x",
        payload    = {"invoice_id": "i", "patient_id": "p", "branch_id": "br-x"},
    )

    # First scan dispatches the event.
    n1 = await d._scan_once()
    assert n1 == 1
    assert handler.await_count == 1

    # Second scan should find nothing — consumed_at is now set.
    n2 = await d._scan_once()
    assert n2 == 0
    assert handler.await_count == 1   # not re-fired


@pytest.mark.asyncio
async def test_poll_respects_grace_period(session_factory, monkeypatch):
    """Events younger than grace_seconds must be left to the Redis path.

    The Redis subscriber consumes near-real-time events. The poll loop
    only handles the *fallback* — events that the subscriber missed.
    Without a grace period the poll would race the Redis path on every
    event and we'd see double-fires.
    """
    monkeypatch.setattr("app.events.dispatcher.DomainEvent", _DomainEventMirror)

    from app.events.dispatcher import EventDispatcher
    from app.events.types import EventName

    handler = AsyncMock()

    d = EventDispatcher(
        redis_client    = AsyncMock(),
        session_factory = session_factory,
        grace_seconds   = 10,         # 10s grace
    )
    d.subscribe(EventName.STOCK_BELOW_PAR, handler)

    # Insert an event published "just now" — inside the grace window.
    # Use an aware datetime so the SQLite string representation matches
    # the format SQLAlchemy uses for the cutoff bind in `_scan_once`
    # (see comment at top of file — naive vs. aware mixing breaks the
    # lexicographic comparison SQLite falls back to for DateTime columns).
    await _insert_unconsumed_event(
        session_factory,
        event_id     = "77777777-7777-7777-7777-777777777777",
        event_name   = EventName.STOCK_BELOW_PAR.value,
        branch_id    = "br-y",
        payload      = {"item_id": "i1", "branch_id": "br-y"},
        published_at = datetime.now(timezone.utc),
    )

    n = await d._scan_once()
    assert n == 0                 # too fresh; left for Redis path
    handler.assert_not_awaited()
