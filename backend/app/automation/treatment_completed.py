"""Treatment-completed event handler (P5-04).

Subscribes to ``EventName.APPOINTMENT_COMPLETED`` (published by the
appointment service when status transitions to COMPLETED — see P5-01).
Per the Phased Plan §P5-04, on receipt the handler:

1. Auto-deducts consumables (currently no-op — see service docstring).
2. Schedules a follow-up task at day 7 and day 30.
3. Schedules an aftercare message immediately (within ~30s of completion).
4. Schedules a review prompt at +48h.

All four are *scheduled*, not sent. The Beat-driven sweep
(``app.tasks.aftercare_tasks.send_due_followups``) actually delivers
them. This handler is a row-creation step.

Why scheduling is decoupled from sending
----------------------------------------
The handler runs synchronously inside the dispatcher; the dispatch
latency budget is sub-2-second. Sending four messages inline would
mean a slow WhatsApp gateway delays the AFTERCARE_NOW row's commit,
which is durability we lose for no benefit. By writing four rows
synchronously and letting the sweep send them, each row is durable
the moment the handler returns; sweep delivery can take its time.

Idempotency
-----------
The DB-level UNIQUE(appointment_id, kind) constraint backs idempotency.
The handler may be called multiple times (event re-delivery) with the
same appointment; each call creates *new* rows only if they don't yet
exist for that (appointment, kind) pair. See the service's
``_schedule_touch`` for the SAVEPOINT mechanics that keep one
duplicate from rolling back the others.

Why this handler does NOT use cooldown
--------------------------------------
The legacy ``automation_rules`` engine cools down per
``(rule_id, patient_id)`` over N hours. P5-04 schedules per
*appointment*, not per patient. A patient who completes two
appointments in one day should get two aftercare messages — one per
treatment. The cooldown would silently swallow the second.

The DB UNIQUE on (appointment_id, kind) is the right idempotency key.
"""
from __future__ import annotations

import logging
from uuid import UUID

from app.events.types import EventName

logger = logging.getLogger(__name__)


async def handle_completed(envelope: dict, session_factory) -> None:
    """Top-level handler. Registered on the dispatcher in P5-04's worker init.

    Signature matches the dispatcher's ``EventHandler`` Protocol — receives
    the event envelope and a session factory. Any exception is caught by
    the dispatcher; the event is still marked consumed.
    """
    payload = envelope.get("payload") or {}
    appointment_id_str = payload.get("appointment_id")
    if not appointment_id_str:
        logger.warning(
            "treatment_completed_handler: missing appointment_id in envelope %s",
            envelope.get("event_id"),
        )
        return

    try:
        appointment_id = UUID(appointment_id_str)
    except (ValueError, TypeError):
        logger.warning(
            "treatment_completed_handler: bad appointment_id %r in envelope %s",
            appointment_id_str, envelope.get("event_id"),
        )
        return

    # ── Schedule the four touches (transaction-atomic) ────────────────────
    result = await _schedule_followups(appointment_id, session_factory)

    if result.is_new:
        logger.info(
            "treatment_completed_handler: scheduled %d follow-ups for "
            "appointment %s (skipped %d already-existing)",
            result.scheduled_count, appointment_id, result.skipped_count,
        )
    else:
        logger.info(
            "treatment_completed_handler: appointment %s already had all "
            "follow-ups scheduled — idempotent return",
            appointment_id,
        )


async def _schedule_followups(appointment_id: UUID, session_factory):
    """Run the service inside a fresh session and commit on success."""
    from app.services.treatment_completed_service import TreatmentCompletedService

    async with session_factory() as session:
        service = TreatmentCompletedService(session)
        result  = await service.process_completion(appointment_id)
        await session.commit()
    return result


# ── Registration ───────────────────────────────────────────────────────────

def register(dispatcher) -> None:
    """Subscribe ``handle_completed`` to the COMPLETED event.

    Called by the worker on startup, alongside the legacy-bridge
    handler (P5-01) and the no-show handler (P5-03).
    """
    dispatcher.subscribe(EventName.APPOINTMENT_COMPLETED, handle_completed)
