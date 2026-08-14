"""Domain event bus (P5-01).

The bus has three responsibilities:

1. **Persist** — insert a row into ``domain_events`` inside the caller's
   transaction so the event is durable before any side effect runs.
2. **Notify** — publish the event payload on a Redis channel after commit
   so subscribers (currently the automation engine, future: analytics
   stream, replication to a warehouse) react with sub-second latency.
3. **Replay** — on consumer startup, scan the table for events with
   ``consumed_at IS NULL`` and dispatch them, so a worker restart never
   loses an event.

The publisher API is in ``publisher`` and is the only thing services
should import. Subscribers register via ``consumer.subscribe`` and are
invoked by the dispatcher in ``dispatcher``.
"""
from __future__ import annotations

from .types import EventName  # noqa: F401
from .publisher import publish_event  # noqa: F401

__all__ = ["EventName", "publish_event"]
