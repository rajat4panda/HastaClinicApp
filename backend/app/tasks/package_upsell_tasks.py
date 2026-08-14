"""Package upsell comms Celery task (P5-06).

Single task: ``send_package_upsell_message(touch_id)``. Reads the
upsell touch row, loads patient + package context, dispatches the
WhatsApp/SMS/email message, and updates the row's delivery state.

State transitions
-----------------
On entry: ``delivery_status = PENDING``.
On success: ``SENT`` with ``sent_at`` and ``delivery_channel`` populated.
On failure: ``FAILED`` after Celery's retry budget is exhausted.

Idempotency
-----------
Re-delivery on a finalised row (SENT or FAILED) is a no-op — the
task checks state on entry. If the same row is dispatched twice
concurrently (rare; would require two workers picking up the same
task ID), the per-row UPDATE is harmless either way; the second
write just re-stamps the already-SENT timestamps with current time.

Why this lives in its own module rather than reminder_tasks.py
--------------------------------------------------------------
``reminder_tasks.py`` is already growing — appointment confirmation,
no-show rebook, follow-up reminder, package expiry warning. Adding
the package upsell flow here would push that file past easy
review-ability. A dedicated module keeps the upsell pipeline
inspectable in one place; the test file naming follows the same
pattern (``test_package_upsell_*``).
"""
from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from app.worker import celery_app

logger = logging.getLogger(__name__)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(
    name="app.tasks.package_upsell_tasks.send_package_upsell_message",
    bind=True,
    max_retries=3,
    default_retry_delay=120,
)
def send_package_upsell_message(self, touch_id: str):
    """Send the upsell WhatsApp/SMS/email for a touch row.

    Errors:
    * Missing touch row → not_found, no retry (caller bug; logging is enough).
    * Touch already SENT/FAILED → skipped, no retry.
    * Comms dispatch returns success=False → row marked FAILED, no retry
      (CommsService already retries internally per channel).
    * Unhandled exception → Celery retry per ``max_retries``.
    """
    return _run_async(_send_package_upsell_message_inner(self, touch_id))


async def _send_package_upsell_message_inner(task, touch_id: str):
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.db.models.package_upsell_touch import (
        PackageUpsellTouch, UpsellDeliveryStatus,
    )
    from app.db.models.package import Package, PatientPackage
    from app.db.models.patient import Patient
    from app.comms.service import CommsService
    from app.comms.templates import package_upsell_offer

    tid = UUID(touch_id)

    async with async_session_factory() as session:
        # Load the touch row + the related entities in one go.
        result = await session.execute(
            select(PackageUpsellTouch)
            .where(PackageUpsellTouch.id == tid)
        )
        touch = result.scalars().first()
        if touch is None:
            logger.warning(
                "send_package_upsell_message: touch %s not found", touch_id,
            )
            return {"status": "not_found"}

        # Idempotency guard. Re-delivery on a finalised row is a no-op.
        current_status = (
            touch.delivery_status.value
            if hasattr(touch.delivery_status, "value")
            else touch.delivery_status
        )
        if current_status in (
            UpsellDeliveryStatus.SENT.value,
            UpsellDeliveryStatus.FAILED.value,
        ):
            logger.info(
                "send_package_upsell_message: touch %s already %s — skipping",
                touch_id, current_status,
            )
            return {"status": "skipped", "current_status": current_status}

        # Load patient + package(s) for the message body.
        patient = await session.get(Patient, touch.patient_id)
        if patient is None or not patient.phone:
            from app.services.package_upsell_service import PackageUpsellService
            await PackageUpsellService(session).mark_failed(
                touch_id = tid,
                error    = "patient missing or no phone on file",
            )
            await session.commit()
            return {"status": "failed", "reason": "no_patient"}

        # PatientPackage carries the sessions counts; Package carries the name + price.
        pp_result = await session.execute(
            select(PatientPackage)
            .options(selectinload(PatientPackage.package))
            .where(PatientPackage.id == touch.patient_package_id)
        )
        pp = pp_result.scalars().first()
        if pp is None or pp.package is None:
            from app.services.package_upsell_service import PackageUpsellService
            await PackageUpsellService(session).mark_failed(
                touch_id = tid,
                error    = "patient_package or package vanished",
            )
            await session.commit()
            return {"status": "failed", "reason": "package_missing"}

        # Build the message payload.
        from app.core.config import settings
        renew_url = (
            f"{getattr(settings, 'PUBLIC_BASE_URL', 'https://my.hasta.in')}"
            f"/customer/packages/renew?patient_package_id={pp.id}"
            f"&offer={touch.offer_code}"
        )

        payload = package_upsell_offer(
            patient_name        = patient.full_name,
            package_name        = pp.package.name,
            sessions_used       = touch.sessions_used_at_trigger,
            sessions_total      = touch.sessions_total_at_trigger,
            offer_discount_pct  = (
                float(touch.offer_discount_pct)
                if touch.offer_discount_pct is not None else None
            ),
            offer_expires_at    = touch.offer_expires_at,
            renew_url           = renew_url,
        )

        comms = CommsService()
        result = await comms.dispatch(
            patient_phone = patient.phone,
            patient_email = patient.email,
            message       = payload,
        )

    # Outside the session block — re-open to update state. Splitting the
    # write keeps the read transaction short and avoids holding row locks
    # across the network call.
    success = bool(getattr(result, "success", False))
    channel = getattr(result, "channel", None) or "unknown"

    async with async_session_factory() as session:
        from app.services.package_upsell_service import PackageUpsellService
        svc = PackageUpsellService(session)
        if success:
            await svc.mark_sent(touch_id=tid, delivery_channel=channel)
            await session.commit()
            logger.info(
                "send_package_upsell_message: touch %s SENT via %s",
                touch_id, channel,
            )
            return {"status": "sent", "channel": channel}
        else:
            error = getattr(result, "error", None) or "comms returned success=False"
            await svc.mark_failed(touch_id=tid, error=error)
            await session.commit()
            logger.warning(
                "send_package_upsell_message: touch %s FAILED — %s",
                touch_id, error,
            )
            return {"status": "failed", "reason": "comms_failed", "error": error}
