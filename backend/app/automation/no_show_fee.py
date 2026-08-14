"""No-show fee event handler (P5-03).

Subscribes to ``EventName.APPOINTMENT_NO_SHOW`` (published by the
appointment service when status transitions to NO_SHOW — see P5-01).
Per the Phased Plan §P5-03, on receipt the handler:

1. Resolves the deposit forfeiture policy (branch / built-in default).
2. Splits the deposit (if any) into forfeited + refundable amounts and
   creates an ``AppointmentDepositForfeiture`` audit row. Idempotent.
3. Enqueues a refund Celery task if there is a refundable amount.
4. Sends a WhatsApp message with a rebook deep-link to the patient,
   regardless of whether a deposit was captured.

Why send WhatsApp even when no deposit was captured
---------------------------------------------------
The PRD's no-show recovery loop is "we missed you — here's how to
rebook". That message is the action that drives the headline metric
*"no-show rate ↓ 30%"*. It is independent of money: a walk-in
appointment with no deposit still benefits from the rebook nudge.

Why the handler does NOT call the gateway directly
--------------------------------------------------
A Razorpay refund is a network call to a third-party API. Doing it
inline would couple the event-dispatch latency to gateway latency, and
a gateway error would prevent the WhatsApp send (a separate concern
that should *always* run). Instead the handler creates the audit row
synchronously and delegates the gateway call to a Celery task that
retries with backoff. The DB row is the source of truth for
"has this been processed"; the task moves it through PENDING →
COMPLETED / FAILED.

Cooldown behaviour
------------------
This handler does NOT use the legacy automation cooldown
(``rule_cooldown:{rule_id}:{patient_id}``). Each appointment is its own
event — a patient can no-show twice and we want both forfeitures
recorded. The DB-level UNIQUE(appointment_id) constraint is the right
idempotency key, not a per-patient cooldown.
"""
from __future__ import annotations

import logging
from decimal import Decimal
from uuid import UUID

from app.events.types import EventName

logger = logging.getLogger(__name__)


async def handle_no_show(envelope: dict, session_factory) -> None:
    """Top-level handler. Registered on the dispatcher in P5-03's worker init.

    The signature matches the dispatcher's ``EventHandler`` Protocol —
    receives the event envelope and a session factory it can open. Any
    exception is caught by the dispatcher; the event is still marked
    consumed (delivery succeeded — see P5-01 design notes).
    """
    payload = envelope.get("payload") or {}
    appointment_id_str = payload.get("appointment_id")
    if not appointment_id_str:
        logger.warning(
            "no_show_handler: missing appointment_id in envelope %s",
            envelope.get("event_id"),
        )
        return

    try:
        appointment_id = UUID(appointment_id_str)
    except (ValueError, TypeError):
        logger.warning(
            "no_show_handler: bad appointment_id %r in envelope %s",
            appointment_id_str, envelope.get("event_id"),
        )
        return

    # ── 1. Forfeiture decision ───────────────────────────────────────────
    decision = await _create_forfeiture(appointment_id, session_factory)

    # ── 2. Refund pipeline (only when needed) ────────────────────────────
    # We branch on the *result* of the decision, not the event payload —
    # the payload's ``deposit_paid`` flag is a hint, but the source of
    # truth for "is there a captured PaymentIntent" is in the DB lookup
    # the service just did. Using the result avoids races where the
    # payload was constructed before the deposit webhook landed.
    from app.db.models.appointment_deposit_forfeiture import ForfeitureRefundStatus

    if decision.refund_status == ForfeitureRefundStatus.PENDING:
        _enqueue_refund_task(decision.forfeiture_id)
        logger.info(
            "no_show_handler: enqueued refund task for forfeiture %s "
            "(refundable=%s)",
            decision.forfeiture_id, decision.refundable_amount,
        )

    # ── 3. WhatsApp rebook nudge ─────────────────────────────────────────
    # Always sent — see module docstring.
    _enqueue_rebook_message(appointment_id)
    logger.info(
        "no_show_handler: enqueued rebook message for appointment %s",
        appointment_id,
    )


# ── Internals ──────────────────────────────────────────────────────────────

async def _create_forfeiture(appointment_id: UUID, session_factory):
    """Run the service inside a fresh session and commit on success."""
    from app.services.no_show_fee_service import NoShowFeeService

    async with session_factory() as session:
        service  = NoShowFeeService(session)
        decision = await service.process_no_show(appointment_id)
        await session.commit()
    return decision


def _enqueue_refund_task(forfeiture_id: UUID) -> None:
    """Hand off the gateway call to the Celery refund task.

    Imported lazily to avoid pulling Celery into request-time stacks
    (the dispatcher itself runs in a Celery worker, but tests of the
    handler logic don't need to import the full worker config).
    """
    try:
        from app.tasks.refund_tasks import process_forfeiture_refund
        process_forfeiture_refund.apply_async(
            args=[str(forfeiture_id)],
            queue="payments",
        )
    except Exception:
        # Failure to enqueue is non-fatal — the daily-recon sweep
        # (added in a follow-up) will pick up rows still in PENDING
        # state. Log loudly so ops sees a broker outage immediately.
        logger.exception(
            "no_show_handler: failed to enqueue refund task for forfeiture %s",
            forfeiture_id,
        )


def _enqueue_rebook_message(appointment_id: UUID) -> None:
    """Hand off the WhatsApp send to the comms task chain."""
    try:
        from app.tasks.reminder_tasks import send_no_show_rebook_message
        send_no_show_rebook_message.apply_async(
            args=[str(appointment_id)],
            queue="reminders",
        )
    except Exception:
        logger.exception(
            "no_show_handler: failed to enqueue rebook message for appointment %s",
            appointment_id,
        )


# ── Registration ───────────────────────────────────────────────────────────

def register(dispatcher) -> None:
    """Subscribe ``handle_no_show`` to the no-show event.

    Called by the worker on startup, alongside the legacy-bridge
    handler (P5-01) and any future Phase 5 handlers.
    """
    dispatcher.subscribe(EventName.APPOINTMENT_NO_SHOW, handle_no_show)
