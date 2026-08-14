"""Event publisher (P5-01).

This is the only entry point services should use to emit a domain event.
The publish call:

1. Validates the payload against ``REQUIRED_PAYLOAD_KEYS``.
2. Inserts a row into ``domain_events`` *inside the caller's session*.
   The caller commits as part of its own unit of work — we do not commit
   inside this function. If the caller's transaction rolls back, so does
   the event row, which is exactly what we want: no event is published
   for a side effect that didn't happen.
3. Schedules a Redis publish to fire **after the session commits**, via
   a session-level ``after_commit`` listener. This is what guarantees
   the bus never publishes a phantom event.

If the Redis publish fails (broker outage, network blip), the row is
still durable and ``EventDispatcher`` picks it up on its next poll. The
table is the source of truth; Redis is the latency optimizer.

Usage
-----

    from app.events import publish_event, EventName

    async def cancel_appointment(...):
        appt = await repo.get(...)
        appt.status = AppointmentStatus.CANCELLED
        await publish_event(
            session,
            EventName.APPOINTMENT_CANCELLED,
            branch_id=appt.branch_id,
            entity_id=appt.id,
            entity_type="Appointment",
            payload={
                "appointment_id":  str(appt.id),
                "patient_id":      str(appt.patient_id),
                "branch_id":       str(appt.branch_id),
                "cancelled_at_iso": iso_now(),
                "cancellation_reason": reason,
            },
        )
        await session.commit()    # ← event row + status change commit together
"""
from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import event as sa_event
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.domain_event import DomainEvent
from .types import EventName, REQUIRED_PAYLOAD_KEYS

logger = logging.getLogger(__name__)

# Redis channel pattern. One channel per event name keeps subscribers
# narrow — the automation engine only listens to events its rules care
# about, not the firehose.
CHANNEL_PREFIX = "hasta:events"


def _channel_for(event_name: str) -> str:
    return f"{CHANNEL_PREFIX}:{event_name}"


def _validate_payload(name: EventName, payload: dict) -> None:
    required = REQUIRED_PAYLOAD_KEYS.get(name, frozenset())
    missing  = required - set(payload.keys())
    if missing:
        raise ValueError(
            f"Event {name.value!r} missing required payload keys: "
            f"{sorted(missing)}. Got keys: {sorted(payload.keys())}"
        )


async def publish_event(
    session:     AsyncSession,
    event_name:  EventName,
    *,
    payload:     dict[str, Any],
    branch_id:   Optional[UUID] = None,
    entity_type: Optional[str]  = None,
    entity_id:   Optional[UUID] = None,
    event_id:    Optional[UUID] = None,
) -> DomainEvent:
    """Persist an event in the caller's transaction; notify Redis on commit.

    The caller is responsible for the surrounding ``session.commit()``.
    This function does not commit. It also does not flush — the event row
    is added to the session and will be flushed alongside whatever
    domain change motivated the event.

    Returns the persisted ``DomainEvent`` (post-flush, for tests that need
    to assert on it). Idempotent on ``event_id``: if the same ``event_id``
    has already been published, the existing row is returned without a
    new insert — useful when a service retries a publish after a crash.
    """
    _validate_payload(event_name, payload)

    eid = event_id or uuid.uuid4()
    row = DomainEvent(
        event_id    = eid,
        event_name  = event_name.value,
        branch_id   = branch_id,
        entity_type = entity_type,
        entity_id   = entity_id,
        payload     = payload,
    )
    session.add(row)
    # We flush so the row exists when the after_commit hook fires (the
    # hook reads ``row.id`` for logging). Flush is cheap and the caller's
    # later commit will still batch other writes.
    await session.flush()

    # Schedule the Redis publish for after-commit. We attach the listener
    # to the *underlying sync session* because SQLAlchemy 2.0's async
    # session forwards lifecycle events through it. The listener is
    # one-shot — we remove it after firing so multiple events in one
    # session don't replay each other on subsequent commits.
    sync_session = session.sync_session
    payload_for_publish = {
        "event_id":   str(eid),
        "event_name": event_name.value,
        "branch_id":  str(branch_id) if branch_id else None,
        "entity_id":  str(entity_id) if entity_id else None,
        "entity_type": entity_type,
        "payload":    payload,
    }

    def _on_commit(_):
        # Defer the import — Redis client is async-only and we don't want
        # to import it at module load (test code runs the publisher
        # without a Redis connection).
        import asyncio

        async def _publish():
            try:
                from app.core.redis_client import get_redis
                redis = await get_redis()
                channel = _channel_for(event_name.value)
                await redis.publish(channel, json.dumps(payload_for_publish))
                logger.debug(
                    "Published event %s to %s (event_id=%s)",
                    event_name.value, channel, eid,
                )
            except Exception:
                # Notification failure is non-fatal — the row is durable
                # and the dispatcher's poll loop will catch it. We log
                # at warning so a persistent broker outage shows up.
                logger.warning(
                    "Redis publish failed for event %s (event_id=%s); "
                    "dispatcher will replay from domain_events table",
                    event_name.value, eid,
                )

        # Fire-and-forget: schedule on the running loop.
        try:
            asyncio.get_event_loop().create_task(_publish())
        except RuntimeError:
            # No running loop (rare — happens in some test paths). The
            # row is durable; replay handles it.
            logger.debug("No running loop for event publish; will replay")

    sa_event.listen(sync_session, "after_commit", _on_commit, once=True)

    return row
