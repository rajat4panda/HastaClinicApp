"""
app/tasks/callback_tasks.py — P2-08

Single task: notify_callback_request
  Sends a WhatsApp text to the configured CALLBACK_NOTIFY_PHONE.
  Stamps notified_at on the CallbackRequest row on success.

Kept deliberately thin — no retry complexity needed because the
notification is best-effort. The request is already stored in the DB
so front desk can check the queue regardless of delivery.
"""
from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from app.worker import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.tasks.callback_tasks.notify_callback_request",
    queue="default",
    bind=True,
    max_retries=2,
    default_retry_delay=60,
)
def notify_callback_request(
    self,
    callback_id: str,
    name: str,
    phone: str,
    preferred_time: str | None,
    branch_name: str | None,
    notify_phone: str,
) -> None:
    """Fire a WhatsApp text to the front-desk notification number."""

    async def _run() -> None:
        from app.comms.clients import WABAClient
        from app.core.config import settings
        from app.core.database import AsyncSessionLocal
        from app.db.models.callback_request import CallbackRequest
        from datetime import datetime, timezone

        waba = WABAClient(settings.WABA_TOKEN, settings.WABA_PHONE_NUMBER_ID)

        time_line = f"Preferred time: {preferred_time}" if preferred_time else ""
        branch_line = f"Branch: {branch_name}" if branch_name else ""

        body_parts = [
            "📲 New callback request",
            f"Name: {name}",
            f"Phone: {phone}",
        ]
        if time_line:
            body_parts.append(time_line)
        if branch_line:
            body_parts.append(branch_line)
        body_parts.append("\nOpen HASTA to respond.")

        result = await waba.send_text(notify_phone, "\n".join(body_parts))

        # Stamp notified_at regardless of delivery success so we don't
        # re-notify on retries for the same underlying request.
        if result.success:
            try:
                async with AsyncSessionLocal() as db:
                    req = await db.get(CallbackRequest, UUID(callback_id))
                    if req and req.notified_at is None:
                        req.notified_at = datetime.now(timezone.utc)
                        await db.commit()
            except Exception:
                logger.warning(
                    "callback_tasks: could not stamp notified_at for %s",
                    callback_id, exc_info=True,
                )
        else:
            logger.warning(
                "callback_tasks: WABA delivery failed for callback %s — %s",
                callback_id, result.error,
            )
            raise self.retry(exc=Exception(result.error or "WABA delivery failed"))

    asyncio.run(_run())
