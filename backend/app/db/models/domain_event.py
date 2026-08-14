"""DomainEvent — append-only event log (P5-01).

Every domain event the platform publishes (``appointment.no_show``,
``invoice.finalized``, ``package.80_used``, etc.) is persisted here in the
same DB transaction that mutated the source entity. Redis pub/sub is a
latency optimization layered on top; this table is the source of truth.

The row is *append-only* by convention. There is no DB-level immutability
trigger because the consumer needs to update ``consumed_at`` and
``consumer_count`` after dispatch — those columns are part of the
operational signal, not the event itself. The event payload, name, and
identity (``id``, ``event_id``) are never modified after insert.
"""
from __future__ import annotations

import uuid as _uuid

from sqlalchemy import Column, DateTime, Integer, String, ForeignKey, func
from sqlalchemy.dialects.postgresql import JSONB, UUID

from .base import Base, UUIDMixin


class DomainEvent(UUIDMixin, Base):
    __tablename__ = "domain_events"

    # Caller-supplied event ID — used for idempotent re-publishes. The bus
    # generates one if the caller doesn't supply, but the semantics are:
    # "same event_id ⇒ same event, even if published twice". Critical when
    # a service retries a publish call after a transient failure.
    event_id = Column(
        UUID(as_uuid=True),
        nullable=False,
        default=_uuid.uuid4,
        unique=True,
        index=True,
    )

    # Dotted-namespace name. See ``app/events/types.py`` for the canonical
    # registry. Examples: ``appointment.no_show``, ``invoice.finalized``,
    # ``package.80_used``, ``stock.below_par``.
    event_name = Column(String(80), nullable=False)

    # Branch scope. NULL is allowed for cross-branch events
    # (e.g. ``platform.beat_tick``) but every business event has a branch.
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    # Entity that this event is *about*. Lets the audit UI answer
    # "show me everything that happened to appointment X". Optional —
    # cross-cutting events like ``daily.close`` have no single subject.
    entity_type = Column(String(40), nullable=True)
    entity_id   = Column(UUID(as_uuid=True), nullable=True)

    # Free-form JSONB payload. Each event_name has a documented shape in
    # ``app/events/types.py`` but the DB does not enforce it — payload
    # evolution shouldn't require a migration on a high-volume table.
    payload = Column(JSONB, nullable=False, default=dict)

    # Publisher-side timestamp (set inside the publish transaction).
    published_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Consumer-side bookkeeping. Updated by the dispatcher; never set on
    # insert. ``consumer_count`` is the number of subscribers that have
    # been notified — used in tests and for the "stuck event" alert.
    consumed_at    = Column(DateTime(timezone=True), nullable=True)
    consumer_count = Column(Integer, nullable=False, default=0)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"<DomainEvent {self.event_name} "
            f"entity={self.entity_type}:{self.entity_id} "
            f"published={self.published_at!s}>"
        )
