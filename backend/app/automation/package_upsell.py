"""Package upsell event handler (P5-06).

Subscribes to ``EventName.PACKAGE_80_USED`` (published by the package
service when a redemption first crosses the 80% threshold — see
``app/packages/SERVICE_PATCH.md``). On receipt, the handler:

1. Records an upsell touch row (idempotent on patient_package_id).
2. If the row was newly created, enqueues a Celery task to send the
   WhatsApp/SMS/email offer.
3. If the row already existed, logs and returns — no duplicate send.

Why scheduling is decoupled from sending
----------------------------------------
Same pattern as P5-03 and P5-04: the handler runs synchronously
inside the event dispatcher (sub-2-second latency budget). A
WhatsApp send is a network call to a third-party API. Decoupling
keeps the audit row durable the moment the handler returns; comms
can take its time and retry independently.

Idempotency layers
------------------
There are two layers of dedup, by design:

1. **Threshold detection** in the publisher: ``package.80_used``
   only fires on the redemption that *first* crosses 80%. Subsequent
   redemptions past 80% don't re-fire.

2. **DB UNIQUE in the handler**: even if (1) somehow misfires (event
   replayed from the dispatcher, broker restart, etc), the
   ``UNIQUE(patient_package_id)`` index in ``package_upsell_touches``
   makes the second insert a silent skip.

Together they guarantee one upsell message per package even under
adverse conditions.

Why no cooldown
---------------
The DB UNIQUE is a per-package idempotency key. Cooldown is a
per-(rule, patient) key — wrong shape. A patient with two packages
(say, laser and skin) should get two separate upsell offers when
each crosses 80%, not one swallowed by cooldown.
"""
from __future__ import annotations

import logging
from uuid import UUID

from app.events.types import EventName

logger = logging.getLogger(__name__)


async def handle_package_80_used(envelope: dict, session_factory) -> None:
    """Top-level handler. Registered on the dispatcher in P5-06's worker init.

    Any exception is caught by the dispatcher; the event is still marked
    consumed (delivery succeeded — see P5-01 design notes).
    """
    payload = envelope.get("payload") or {}

    # ── Pull and validate IDs ──────────────────────────────────────────────
    try:
        patient_package_id = UUID(str(payload.get("patient_package_id")))
        patient_id         = UUID(str(payload.get("patient_id")))
        branch_id          = UUID(str(payload.get("branch_id")))
        package_id         = UUID(str(payload.get("package_id")))
    except (ValueError, TypeError):
        logger.warning(
            "package_upsell_handler: malformed UUIDs in envelope %s — payload=%s",
            envelope.get("event_id"), payload,
        )
        return

    sessions_used  = int(payload.get("sessions_used")  or 0)
    sessions_total = int(payload.get("sessions_total") or 0)
    if sessions_total <= 0:
        logger.warning(
            "package_upsell_handler: degenerate sessions_total=%d in envelope %s "
            "— skipping (won't send upsell on a zero-session package)",
            sessions_total, envelope.get("event_id"),
        )
        return

    # ── Record the touch ────────────────────────────────────────────────────
    result = await _record_upsell_touch(
        patient_package_id = patient_package_id,
        patient_id         = patient_id,
        branch_id          = branch_id,
        package_id         = package_id,
        sessions_used      = sessions_used,
        sessions_total     = sessions_total,
        session_factory    = session_factory,
    )

    if not result.is_new:
        logger.info(
            "package_upsell_handler: patient_package %s already had upsell touch "
            "(status=%s) — idempotent skip, no comms enqueued",
            patient_package_id, result.delivery_status.value,
        )
        return

    # ── Enqueue comms task ─────────────────────────────────────────────────
    _enqueue_comms_task(result.touch_id)
    logger.info(
        "package_upsell_handler: enqueued upsell comms for patient_package %s "
        "(touch=%s, offer=%s)",
        patient_package_id, result.touch_id, result.offer_code,
    )


# ── Internals ──────────────────────────────────────────────────────────────

async def _record_upsell_touch(
    *,
    patient_package_id: UUID,
    patient_id:         UUID,
    branch_id:          UUID,
    package_id:         UUID,
    sessions_used:      int,
    sessions_total:     int,
    session_factory,
):
    """Run the service inside a fresh session and commit on success."""
    from app.services.package_upsell_service import PackageUpsellService

    async with session_factory() as session:
        service = PackageUpsellService(session)
        result  = await service.record_touch(
            patient_package_id = patient_package_id,
            patient_id         = patient_id,
            branch_id          = branch_id,
            package_id         = package_id,
            sessions_used      = sessions_used,
            sessions_total     = sessions_total,
        )
        await session.commit()
    return result


def _enqueue_comms_task(touch_id: UUID) -> None:
    """Hand off the WhatsApp send to the Celery task chain.

    Imported lazily to avoid pulling Celery into request-time stacks
    (the dispatcher itself runs in a Celery worker, but tests of the
    handler logic don't need to import the full worker config).
    """
    try:
        from app.tasks.package_upsell_tasks import send_package_upsell_message
        send_package_upsell_message.apply_async(
            args=[str(touch_id)],
            queue="reminders",
        )
    except Exception:
        # Failure to enqueue is non-fatal — the row is durable; ops can
        # re-trigger from the touch_id once the broker is back. Log
        # loudly so a broker outage shows up immediately.
        logger.exception(
            "package_upsell_handler: failed to enqueue comms task for touch %s",
            touch_id,
        )


# ── Registration ───────────────────────────────────────────────────────────

def register(dispatcher) -> None:
    """Subscribe ``handle_package_80_used`` to the PACKAGE_80_USED event.

    Called by the worker on startup, alongside the other Phase 5
    handlers (no-show, treatment-completed).
    """
    dispatcher.subscribe(EventName.PACKAGE_80_USED, handle_package_80_used)
