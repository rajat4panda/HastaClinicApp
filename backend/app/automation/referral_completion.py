"""
Referral completion handler — S9-11.

Subscribes to ``EventName.APPOINTMENT_COMPLETED``. When a referee's
appointment completes, this handler credits the referrer's wallet.

Idempotency: the underlying ReferralService method handles replay
internally — a referral that's already CREDITED stays CREDITED;
re-delivery is a no-op. So we don't need state tracking here.

Notes on placement:

  This handler is a *sibling* of treatment_completed (P5-04). It runs
  on the same event but does different work. The dispatcher fans out
  the event to all subscribers, so adding this one doesn't change the
  existing behaviour at all — package upsell, aftercare scheduling,
  no-show fee logic all continue to run independently.

  Failures are caught and logged but never bubble — appointment
  completion should still succeed even if the referral credit fails.
  Worst case: the operator sees a warning, manually fires
  ``ReferralService.credit_on_appointment_completed`` from the admin
  panel later.
"""
from __future__ import annotations

import logging
from uuid import UUID

from app.events.types import EventName

logger = logging.getLogger(__name__)


async def handle_completed_for_referral(envelope, session_factory):
    """
    Event handler called by the dispatcher. Resolves the referee's
    PENDING ReferralEvent (if any) and credits the referrer's wallet.
    """
    payload = envelope.get("payload") or {}
    appointment_id_str = payload.get("appointment_id")
    patient_id_str     = payload.get("patient_id")

    if not appointment_id_str or not patient_id_str:
        logger.warning(
            "referral_handler: missing appointment_id or patient_id in envelope %s",
            envelope.get("event_id"),
        )
        return

    try:
        appointment_id = UUID(appointment_id_str)
        patient_id     = UUID(patient_id_str)
    except (ValueError, TypeError):
        logger.warning(
            "referral_handler: bad UUID in envelope %s",
            envelope.get("event_id"),
        )
        return

    # Use a fresh session so this commit is independent of any other
    # subscriber's commit. The referral_service handles replay
    # idempotency, so re-delivery is safe.
    from app.services.referral_service import referral_service
    try:
        async with session_factory() as session:
            event = await referral_service.credit_on_appointment_completed(
                session,
                appointment_id = appointment_id,
                patient_id     = patient_id,
            )
            await session.commit()
            if event is not None:
                logger.info(
                    "referral_handler: patient=%s appt=%s → event=%s status=%s",
                    patient_id, appointment_id, event.id, event.status,
                )
    except Exception as e:
        # Don't let a referral bug roll back appointment completion.
        logger.exception(
            "referral_handler failed for appt=%s patient=%s: %s",
            appointment_id, patient_id, e,
        )


# ── Registration ───────────────────────────────────────────────────────────


def register(dispatcher) -> None:
    """Subscribe handle_completed_for_referral to APPOINTMENT_COMPLETED."""
    dispatcher.subscribe(
        EventName.APPOINTMENT_COMPLETED,
        handle_completed_for_referral,
    )
