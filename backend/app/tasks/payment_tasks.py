"""
app/tasks/payment_tasks.py — P2-03.

Async handlers for Razorpay webhook events. The webhook endpoint persists
the event row and returns 200 within ~50ms; this task does the real work:

  * fetch the event row + linked PaymentIntent
  * transition the intent (PENDING → CAPTURED / FAILED / REFUNDED)
  * when the intent is an APPOINTMENT_DEPOSIT and is now CAPTURED,
    flip Appointment.deposit_paid + deposit_paid_at and move status
    BOOKED → CONFIRMED.
  * stamp handled_at on the event row on success; stamp handler_error
    and re-raise on failure so Celery retries.

INVOICE_CHECKOUT captured events DO NOT yet create a Payment ledger row —
that belongs in P2-04's invoice-checkout flow which wires this into the
billing service. Keeping this task's scope tight until then.

NOTE — SESSION FACTORY DRIFT:
The existing zoho_tasks / reminder_tasks modules reference a symbol named
``async_session_factory`` which does not exist in app.core.database (only
``AsyncSessionLocal`` does). Those modules will crash the moment their
tasks are actually invoked. This is a real bug outside P2-01 scope; I'm
using the real symbol ``AsyncSessionLocal`` here. Fix for the others lives
in the follow-up ticket P2-01-FOLLOWUP noted in PATCH_P2_01_NOTES.md.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select

from app.worker import celery_app

logger = logging.getLogger(__name__)


def _run_async(coro):
    """Run an async coroutine from a sync Celery task."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(
    name="app.tasks.payment_tasks.handle_razorpay_webhook_event",
    bind=True,
    max_retries=5,
    default_retry_delay=60,   # 60s, 120s, 240s, 480s, 960s (cap by retry_backoff)
    retry_backoff=True,
    retry_jitter=True,
)
def handle_razorpay_webhook_event(self, event_row_id: str):
    """Dispatch a persisted webhook event to the right handler."""
    try:
        return _run_async(_handle_event_async(UUID(event_row_id)))
    except Exception as exc:
        logger.exception(
            "payment_task.webhook_handler_failed",
            extra={"event_row_id": event_row_id},
        )
        # Celery will honor max_retries + backoff.
        raise self.retry(exc=exc)


async def _handle_event_async(event_row_id: UUID) -> dict:
    from app.core.database import AsyncSessionLocal
    from app.db.models.appointment import Appointment, AppointmentStatus
    from app.db.models.payment_intent import (
        PaymentIntent,
        PaymentIntentPurpose,
        PaymentIntentStatus,
    )
    from app.db.models.razorpay_webhook_event import RazorpayWebhookEvent
    from app.services.payment_intent_service import (
        InvalidTransitionError,
        PaymentIntentService,
    )

    async with AsyncSessionLocal() as db:
        event = await db.get(RazorpayWebhookEvent, event_row_id)
        if event is None:
            logger.warning(
                "payment_task.event_not_found",
                extra={"event_row_id": str(event_row_id)},
            )
            return {"status": "event_not_found"}

        # Already handled → no-op (defensive; Celery shouldn't re-dispatch
        # a successful task, but at-most-once is not guaranteed).
        if event.handled_at is not None:
            return {"status": "already_handled", "event_id": event.razorpay_event_id}

        intent = None
        if event.payment_intent_id is not None:
            intent = await db.get(PaymentIntent, event.payment_intent_id)

        # We accept but skip events we can't match to a known intent.
        if intent is None:
            logger.warning(
                "payment_task.no_matching_intent",
                extra={
                    "razorpay_event_id": event.razorpay_event_id,
                    "event_type": event.event_type,
                },
            )
            event.handled_at = datetime.now(timezone.utc)
            event.handler_error = None
            await db.commit()
            return {"status": "no_matching_intent"}

        service = PaymentIntentService(db=db)

        # Pull entity payloads defensively.
        payload = event.payload or {}
        payment_entity = (
            payload.get("payload", {}).get("payment", {}).get("entity", {})
        )
        refund_entity = (
            payload.get("payload", {}).get("refund", {}).get("entity", {})
        )

        try:
            if event.event_type == "payment.captured":
                await service.mark_captured(
                    intent,
                    gateway_payment_id=payment_entity.get("id", ""),
                    gateway_signature=None,  # webhook is signed separately
                    gateway_metadata=payment_entity,
                )
                # ── S10-08 — Record installment 1 for EMI intents ──────────
                # Razorpay Affordability doesn't push per-installment webhooks
                # (the bank holds the cardholder agreement). Installment 1 IS
                # the gateway capture; subsequent installments are
                # staff-confirmed via /admin/emi-repayments later.
                if intent.is_emi:
                    try:
                        await _record_emi_installment_one(
                            db, intent,
                            gateway_payment_id=payment_entity.get("id"),
                        )
                    except Exception as e:
                        # Non-fatal — webhook commit must still succeed.
                        logger.exception(
                            "EMI installment-1 record failed for intent=%s: %s",
                            intent.id, e,
                        )

                # Side effect: promote the appointment to CONFIRMED
                if intent.purpose == PaymentIntentPurpose.APPOINTMENT_DEPOSIT \
                        and intent.appointment_id is not None:
                    await _mark_appointment_deposit_paid(
                        db, intent.appointment_id, intent.amount,
                    )
                # ── S8 — quote payment side effect ─────────────────────────
                # Cache the captured timestamp on the quote so the public
                # accept page renders the right UI state on the next view.
                # Note: status transition (SENT/VIEWED → ACCEPTED) is owned
                # by the *accept action*, not by the webhook — payment is
                # the financial commitment, not the acceptance signal.
                elif intent.purpose in (
                    PaymentIntentPurpose.QUOTE_DEPOSIT,
                    PaymentIntentPurpose.QUOTE_FULL,
                ) and intent.quote_id is not None:
                    from app.services.quote_service import QuoteService
                    qsvc = QuoteService(db)
                    await qsvc.mark_payment_captured(
                        intent.quote_id,
                        purpose_value=intent.purpose.value,
                    )

                elif intent.purpose == PaymentIntentPurpose.MEMBERSHIP_SUBSCRIPTION:
                    # The subscription_id was stashed in gateway_metadata.notes
                    # when the intent was minted. Pull it out and activate.
                    meta = intent.gateway_metadata or {}
                    sub_id = meta.get("subscription_id")
                    if sub_id:
                        from uuid import UUID
                        from app.services.membership_service import membership_service
                        try:
                            await membership_service.activate_on_payment_captured(
                                db, UUID(sub_id),
                            )
                        except Exception as e:
                            # Log but don't kill the webhook handler —
                            # PaymentIntent CAPTURED still needs to commit.
                            logger.exception(
                                "Membership activation failed for sub=%s: %s",
                                sub_id, e,
                            )

            elif event.event_type == "payment.failed":
                await service.mark_failed(
                    intent,
                    failure_code=payment_entity.get("error_code"),
                    failure_reason=(
                        payment_entity.get("error_description")
                        or payment_entity.get("error_reason")
                    ),
                    gateway_metadata=payment_entity,
                )

            elif event.event_type == "refund.processed":
                # Only transition if we're currently CAPTURED — if we were
                # already REFUNDED (e.g. partial refund sequence), skip.
                if intent.status == PaymentIntentStatus.CAPTURED:
                    await service.mark_refunded(
                        intent, gateway_metadata=refund_entity,
                    )

            elif event.event_type == "refund.failed":
                # No state transition — just forensic metadata for ops.
                intent.gateway_metadata = {
                    **(intent.gateway_metadata or {}),
                    "refund_failed": refund_entity,
                }
                await db.flush()

            else:
                logger.info(
                    "payment_task.event_type_unhandled",
                    extra={
                        "razorpay_event_id": event.razorpay_event_id,
                        "event_type": event.event_type,
                    },
                )

            event.handled_at = datetime.now(timezone.utc)
            event.handler_error = None
            await db.commit()
            return {
                "status": "handled",
                "event_type": event.event_type,
                "intent_status": intent.status.value,
            }

        except InvalidTransitionError as exc:
            # Anomaly, not a retry candidate. Flag and stop.
            event.handled_at = datetime.now(timezone.utc)
            event.handler_error = f"invalid_transition: {exc}"
            event.retry_count = (event.retry_count or 0) + 1
            await db.commit()
            logger.warning(
                "payment_task.invalid_transition",
                extra={
                    "intent_id": str(intent.id),
                    "from": intent.status.value,
                    "event_type": event.event_type,
                },
            )
            return {"status": "invalid_transition", "reason": str(exc)}

        except Exception as exc:
            event.handler_error = str(exc)
            event.retry_count = (event.retry_count or 0) + 1
            await db.commit()
            raise


async def _mark_appointment_deposit_paid(
    db, appointment_id: UUID, amount,
) -> None:
    """
    Side effect of a successful deposit capture: mark the appointment
    deposit_paid and move BOOKED → CONFIRMED.

    Idempotent: if already marked, no-op.
    """
    from app.db.models.appointment import Appointment, AppointmentStatus

    appt = await db.get(Appointment, appointment_id)
    if appt is None:
        logger.warning(
            "payment_task.appointment_not_found_for_deposit",
            extra={"appointment_id": str(appointment_id)},
        )
        return
    if appt.deposit_paid:
        return  # already processed — idempotent

    appt.deposit_paid = True
    appt.deposit_paid_at = datetime.now(timezone.utc)
    # Only auto-confirm if still BOOKED — don't clobber CANCELLED etc.
    if appt.status == AppointmentStatus.BOOKED:
        appt.status = AppointmentStatus.CONFIRMED
    await db.flush()
    logger.info(
        "payment_task.appointment_confirmed",
        extra={"appointment_id": str(appointment_id),
               "deposit_amount": str(amount)},
    )

    # P2-12: fire booking confirmation WhatsApp (best-effort)
    try:
        from app.tasks.reminder_tasks import send_booking_confirmation_task
        send_booking_confirmation_task.delay(str(appointment_id))
    except Exception:
        pass  # never block the payment flow on a notification failure


async def _record_emi_installment_one(
    db, intent, gateway_payment_id: str | None = None,
) -> None:
    """
    S10-08 — On EMI payment.captured, write a GATEWAY_CAPTURE row to
    emi_repayment_events as installment 1.

    Idempotent via the (payment_intent_id, installment_number) UNIQUE
    constraint; a duplicate webhook delivery raises IntegrityError
    which we swallow.
    """
    from sqlalchemy.exc import IntegrityError
    from app.db.models.emi_repayment import (
        EmiRepaymentEvent, EmiRepaymentSource,
    )
    from datetime import date as _date

    # Belt-and-braces — only invoked from an is_emi=True branch but
    # cheap to double-check.
    if not intent.is_emi:
        return

    amount = intent.emi_monthly_amount or intent.amount
    row = EmiRepaymentEvent(
        payment_intent_id  = intent.id,
        installment_number = 1,
        amount             = amount,
        paid_on            = _date.today(),
        source             = EmiRepaymentSource.GATEWAY_CAPTURE,
        gateway_payment_id = gateway_payment_id,
        note               = "Auto-recorded from gateway capture",
    )
    db.add(row)
    try:
        await db.flush()
    except IntegrityError:
        # Duplicate webhook delivery — installment 1 already recorded.
        await db.rollback()
        logger.info(
            "emi_repayment.duplicate_installment_one",
            extra={"intent_id": str(intent.id)},
        )
        return
    logger.info(
        "emi_repayment.installment_one_recorded",
        extra={"intent_id": str(intent.id),
               "amount": str(amount),
               "gateway_payment_id": gateway_payment_id},
    )
