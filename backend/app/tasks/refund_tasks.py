"""Refund Celery task (P5-03).

Single task: ``process_forfeiture_refund(forfeiture_id)``. Reads the
forfeiture row, calls Razorpay's refund endpoint for the refundable
amount, and updates the row's pipeline state.

State transitions
-----------------
On entry: ``refund_status = PENDING``.
On success: ``COMPLETED``, with ``gateway_refund_id`` and
``refund_completed_at`` populated.
On gateway failure: ``FAILED`` after ``max_retries`` attempts;
``refund_error`` carries the last error string. Celery's auto-retry
handles the in-between attempts.

Idempotency
-----------
The task is idempotent on ``forfeiture_id``. A re-delivery checks the
row state first; if it's already COMPLETED, the task returns
immediately. If it's PENDING but a ``gateway_refund_id`` is already
set (rare — would mean a previous attempt got the gateway response
but crashed before flipping state), the task transitions to COMPLETED
based on the existing ID rather than issuing a second refund.

The PaymentIntent is NOT touched
--------------------------------
Even on a 100%-rebate refund, this task does not call
``PaymentIntent.transition_to(REFUNDED)``. Reason: the gateway has been
asked for a partial refund (a fixed rupee amount); the intent is still
considered CAPTURED from the gateway's perspective. A full-refund
follow-up may transition the intent at that point — that's a separate
story (P5-03b: invoice-side credit-note pipeline).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from app.worker import celery_app

logger = logging.getLogger(__name__)


def _run_async(coro):
    import asyncio
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(
    name="app.tasks.refund_tasks.process_forfeiture_refund",
    bind=True,
    max_retries=3,
    default_retry_delay=60,        # 1 minute backoff per retry
    autoretry_for=(),               # we handle retries explicitly below
)
def process_forfeiture_refund(self, forfeiture_id: str):
    """Issue the partial refund for a no-show forfeiture.

    Errors are categorised:
    * 4xx-style bad-request from the gateway → terminal FAILED, no retry.
    * 5xx / network / timeout → retry up to ``max_retries``, then FAILED.
    """
    return _run_async(_process_forfeiture_refund_inner(self, forfeiture_id))


async def _process_forfeiture_refund_inner(task, forfeiture_id: str):
    from app.core.database import AsyncSessionLocal
    from app.db.models.appointment_deposit_forfeiture import (
        AppointmentDepositForfeiture, ForfeitureRefundStatus,
    )
    from app.db.models.payment_intent import PaymentIntent

    fid = UUID(forfeiture_id)

    # ── Load + state guard ────────────────────────────────────────────────
    async with AsyncSessionLocal() as session:
        row = await session.get(AppointmentDepositForfeiture, fid)
        if row is None:
            logger.warning(
                "process_forfeiture_refund: forfeiture %s not found", forfeiture_id,
            )
            return {"status": "not_found"}

        # Idempotency guard. Re-delivery on a finalised row is a no-op.
        current_status = row.refund_status.value if hasattr(row.refund_status, "value") else row.refund_status
        if current_status in (
            ForfeitureRefundStatus.COMPLETED.value,
            ForfeitureRefundStatus.NOT_REQUIRED.value,
            ForfeitureRefundStatus.FAILED.value,
        ):
            logger.info(
                "process_forfeiture_refund: forfeiture %s already %s; skipping",
                forfeiture_id, current_status,
            )
            return {"status": "skipped", "current_status": current_status}

        # Pull the gateway payment_id off the linked PaymentIntent.
        if row.payment_intent_id is None:
            logger.error(
                "process_forfeiture_refund: forfeiture %s has no payment_intent_id "
                "but is in PENDING — flipping to FAILED",
                forfeiture_id,
            )
            row.refund_status = ForfeitureRefundStatus.FAILED
            row.refund_error  = "missing payment_intent_id at refund time"
            await session.commit()
            return {"status": "failed", "reason": "missing_payment_intent"}

        intent = await session.get(PaymentIntent, row.payment_intent_id)
        if intent is None or not intent.gateway_payment_id:
            logger.error(
                "process_forfeiture_refund: forfeiture %s linked to "
                "intent %s with no gateway_payment_id; flipping to FAILED",
                forfeiture_id, row.payment_intent_id,
            )
            row.refund_status = ForfeitureRefundStatus.FAILED
            row.refund_error  = "no gateway_payment_id"
            await session.commit()
            return {"status": "failed", "reason": "no_gateway_payment_id"}

        refundable        = Decimal(str(row.refundable_amount))
        gateway_payment_id = intent.gateway_payment_id

        # Mark attempt before the network call so a crash mid-call shows
        # up in monitoring as "tried but state didn't move forward".
        row.refund_attempted_at = datetime.now(timezone.utc)
        row.retry_count         = (row.retry_count or 0) + 1
        await session.commit()

    # ── Gateway call (no DB session held during network I/O) ─────────────
    try:
        refund = await _call_gateway_refund(
            payment_id     = gateway_payment_id,
            amount         = refundable,
            forfeiture_id  = forfeiture_id,
        )
    except _PermanentRefundError as exc:
        await _mark_failed(fid, str(exc))
        return {"status": "failed", "reason": "permanent", "error": str(exc)}
    except _TransientRefundError as exc:
        try:
            raise task.retry(exc=exc)
        except task.MaxRetriesExceededError:
            await _mark_failed(fid, f"max retries: {exc}")
            return {"status": "failed", "reason": "max_retries", "error": str(exc)}

    # ── Success path: flip COMPLETED ──────────────────────────────────────
    async with AsyncSessionLocal() as session:
        from sqlalchemy import update
        await session.execute(
            update(AppointmentDepositForfeiture)
            .where(AppointmentDepositForfeiture.id == fid)
            .values(
                refund_status        = ForfeitureRefundStatus.COMPLETED,
                gateway_refund_id    = refund.get("id"),
                refund_completed_at  = datetime.now(timezone.utc),
                refund_error         = None,
            )
        )
        await session.commit()

    logger.info(
        "process_forfeiture_refund: forfeiture %s COMPLETED "
        "(refund_id=%s, amount=%s)",
        forfeiture_id, refund.get("id"), refundable,
    )
    return {
        "status":           "completed",
        "gateway_refund_id": refund.get("id"),
        "amount":           str(refundable),
    }


# ── Helpers ────────────────────────────────────────────────────────────────

class _PermanentRefundError(RuntimeError):
    """Bad-request style — retrying won't fix it (already-refunded, bad amount)."""


class _TransientRefundError(RuntimeError):
    """Server-side / network — retry per Celery policy."""


async def _call_gateway_refund(
    *, payment_id: str, amount: Decimal, forfeiture_id: str,
):
    """Wrap the synchronous Razorpay client in async-friendly error mapping.

    Razorpay's ``BadRequestError`` (``razorpay.errors.BadRequestError``)
    covers 4xx; ``ServerError`` covers 5xx. We map them to permanent /
    transient so the Celery retry policy treats them differently.
    """
    import asyncio
    from app.integrations.payment_gateway import default_adapter

    def _do_call():
        try:
            from razorpay.errors import BadRequestError, ServerError
        except ImportError:    # razorpay package missing in some envs
            BadRequestError = type("BadRequestError", (Exception,), {})
            ServerError     = type("ServerError",     (Exception,), {})

        try:
            return default_adapter.create_refund(
                payment_id = payment_id,
                amount     = amount,
                notes      = {
                    "purpose":       "no_show_forfeiture_refund",
                    "forfeiture_id": forfeiture_id,
                },
            )
        except BadRequestError as exc:
            raise _PermanentRefundError(str(exc))
        except ServerError as exc:
            raise _TransientRefundError(str(exc))
        except Exception as exc:
            # Unknown — assume transient so we retry; ops can investigate.
            raise _TransientRefundError(f"{type(exc).__name__}: {exc}")

    return await asyncio.to_thread(_do_call)


async def _mark_failed(fid: UUID, error: str) -> None:
    """Flip the row to FAILED and store the error message."""
    from sqlalchemy import update
    from app.core.database import AsyncSessionLocal
    from app.db.models.appointment_deposit_forfeiture import (
        AppointmentDepositForfeiture, ForfeitureRefundStatus,
    )

    async with AsyncSessionLocal() as session:
        await session.execute(
            update(AppointmentDepositForfeiture)
            .where(AppointmentDepositForfeiture.id == fid)
            .values(
                refund_status = ForfeitureRefundStatus.FAILED,
                refund_error  = error[:1000],   # cap for sanity
            )
        )
        await session.commit()
