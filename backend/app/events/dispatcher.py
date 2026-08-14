"""Event dispatcher (P5-01).

Consumes events from two sources and routes them to subscribers:

1. **Redis pub/sub** — low-latency path. The dispatcher subscribes to
   ``hasta:events:*`` and dispatches each message synchronously.
2. **DB poll** — durability path. Every 30 seconds, scan
   ``domain_events`` for rows where ``consumed_at IS NULL`` AND
   ``published_at < now() - grace_period`` and dispatch them. The grace
   period (default 5s) avoids racing the Redis path: if Redis is
   working, the dispatcher consumes it via pub/sub, marks it consumed,
   and the poll never picks it up.

The dispatcher is intentionally simple — one process, one consumer name.
For Phase 7 multi-region scale we'll move to a real broker (NATS,
Kafka), but Redis pub/sub + a DB outbox is sufficient for one-clinic
pilot and the early franchise rollout.

Subscribers register handlers via ``subscribe(event_name, handler)``.
Handlers receive the parsed event dict and a session factory:

    async def on_no_show(event: dict, session_factory):
        async with session_factory() as session:
            ...

Handlers must be idempotent — a single event may be delivered more than
once across the Redis path and the DB poll. The dispatcher updates
``consumed_at`` after a successful handler run, so the poll skips it
next time, but a crash between dispatch and DB update can re-deliver.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.future import select

from app.db.models.domain_event import DomainEvent
from .types import EventName

logger = logging.getLogger(__name__)

# Handler signature: receives the parsed event payload (the dict that was
# published, including event_name + payload subkeys) and a session factory
# (callable that returns an AsyncSession context manager). Returns nothing.
EventHandler = Callable[[dict, Callable], Awaitable[None]]


class EventDispatcher:
    """Single dispatcher instance for the worker process.

    Not a singleton — tests instantiate fresh dispatchers. Production
    code uses ``get_dispatcher()`` which lazy-initializes a module-level
    instance the first time the consumer task starts.
    """

    def __init__(
        self,
        redis_client,
        session_factory,
        *,
        grace_seconds: int = 5,
        poll_interval_seconds: int = 30,
    ):
        self._redis           = redis_client
        self._session_factory = session_factory
        self._grace           = timedelta(seconds=grace_seconds)
        self._poll_interval   = poll_interval_seconds
        self._handlers: dict[str, list[EventHandler]] = defaultdict(list)
        self._stop_event = asyncio.Event()

    # ── Subscription ───────────────────────────────────────────────────────

    def subscribe(self, event_name: EventName, handler: EventHandler) -> None:
        """Register a handler for an event name.

        Multiple handlers may register for the same event; they fire in
        registration order. A handler raising an exception does NOT stop
        later handlers from running — we log and continue.
        """
        self._handlers[event_name.value].append(handler)
        logger.info(
            "Subscribed handler %s to event %s",
            getattr(handler, "__name__", repr(handler)),
            event_name.value,
        )

    # ── Dispatch ───────────────────────────────────────────────────────────

    async def _dispatch(self, event_envelope: dict) -> None:
        """Run every handler registered for ``event_envelope['event_name']``.

        ``event_envelope`` is the dict published on Redis (or rebuilt from
        a ``domain_events`` row by the poll loop):

            {
              "event_id":    "uuid-str",
              "event_name":  "appointment.no_show",
              "branch_id":   "uuid-str | null",
              "entity_id":   "uuid-str | null",
              "entity_type": "Appointment | null",
              "payload":     {... business payload ...},
            }
        """
        name = event_envelope.get("event_name")
        if not name:
            logger.warning("Dispatch skipped: envelope missing event_name: %r", event_envelope)
            return

        handlers = self._handlers.get(name, [])
        if not handlers:
            return

        for handler in handlers:
            try:
                await handler(event_envelope, self._session_factory)
            except Exception:
                # One handler's failure must not block others. The
                # event remains "consumed" from the dispatcher's point
                # of view because the *delivery* succeeded; the handler
                # is responsible for its own retry semantics.
                logger.exception(
                    "Handler %s failed for event %s (event_id=%s)",
                    getattr(handler, "__name__", repr(handler)),
                    name,
                    event_envelope.get("event_id"),
                )

        await self._mark_consumed(event_envelope.get("event_id"))

    async def _mark_consumed(self, event_id_str: str | None) -> None:
        if not event_id_str:
            return
        try:
            event_id = UUID(event_id_str)
        except (ValueError, TypeError):
            logger.warning("Bad event_id in envelope: %r", event_id_str)
            return

        async with self._session_factory() as session:
            await session.execute(
                update(DomainEvent)
                .where(DomainEvent.event_id == event_id)
                .values(
                    consumed_at    = datetime.now(timezone.utc),
                    consumer_count = DomainEvent.consumer_count + 1,
                )
            )
            await session.commit()

    # ── Redis subscription loop ────────────────────────────────────────────

    async def run_redis_loop(self) -> None:
        """Subscribe to ``hasta:events:*`` and dispatch each message.

        Runs until ``stop()`` is called. Designed to be the body of a
        long-running task in the Celery worker process.
        """
        pubsub = self._redis.pubsub()
        await pubsub.psubscribe("hasta:events:*")
        logger.info("EventDispatcher Redis loop started")

        try:
            while not self._stop_event.is_set():
                msg = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=1.0,
                )
                if msg is None:
                    continue
                if msg.get("type") not in ("pmessage", "message"):
                    continue

                data = msg.get("data")
                if isinstance(data, bytes):
                    data = data.decode("utf-8")
                try:
                    envelope = json.loads(data)
                except (TypeError, ValueError):
                    logger.warning("Dropped non-JSON event message: %r", data)
                    continue

                await self._dispatch(envelope)
        finally:
            await pubsub.punsubscribe("hasta:events:*")
            await pubsub.close()
            logger.info("EventDispatcher Redis loop stopped")

    # ── DB poll loop ───────────────────────────────────────────────────────

    async def run_poll_loop(self) -> None:
        """Periodically scan ``domain_events`` for unconsumed rows.

        This is the durability backbone — if Redis dropped a message or
        the dispatcher was offline when it was published, the poll
        catches it. The grace period prevents racing the Redis path:
        events younger than ``grace_seconds`` are left to the pub-sub
        path on the assumption that's faster.
        """
        logger.info(
            "EventDispatcher poll loop started "
            "(interval=%ss, grace=%ss)",
            self._poll_interval, int(self._grace.total_seconds()),
        )

        while not self._stop_event.is_set():
            try:
                await self._scan_once()
            except Exception:
                logger.exception("Poll scan failed; will retry next interval")

            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self._poll_interval,
                )
            except asyncio.TimeoutError:
                continue

        logger.info("EventDispatcher poll loop stopped")

    async def _scan_once(self) -> int:
        cutoff = datetime.now(timezone.utc) - self._grace
        async with self._session_factory() as session:
            stmt = (
                select(DomainEvent)
                .where(
                    DomainEvent.consumed_at.is_(None),
                    DomainEvent.published_at < cutoff,
                )
                .order_by(DomainEvent.published_at.asc())
                .limit(100)
            )
            result = await session.execute(stmt)
            rows = list(result.scalars().all())

        for row in rows:
            envelope = {
                "event_id":    str(row.event_id),
                "event_name":  row.event_name,
                "branch_id":   str(row.branch_id) if row.branch_id else None,
                "entity_id":   str(row.entity_id) if row.entity_id else None,
                "entity_type": row.entity_type,
                "payload":     row.payload or {},
            }
            await self._dispatch(envelope)

        if rows:
            logger.info("Replayed %d unconsumed events from DB", len(rows))
        return len(rows)

    def stop(self) -> None:
        self._stop_event.set()


# ── Module-level singleton (for the worker process) ────────────────────────
_dispatcher: EventDispatcher | None = None


def get_dispatcher() -> EventDispatcher | None:
    """Return the active dispatcher, if any. Tests should not use this."""
    return _dispatcher


def set_dispatcher(d: EventDispatcher | None) -> None:
    """Install or clear the module-level dispatcher.

    The worker entry point calls this once on startup. Tests that exercise
    the dispatcher should construct their own and call ``_dispatch``
    directly rather than touching the module global.
    """
    global _dispatcher
    _dispatcher = d
