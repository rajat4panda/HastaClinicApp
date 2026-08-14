"""
app/tasks/whatsapp_tasks.py — S29.

Off-loads inbound WhatsApp webhook processing from the HTTP request so the
endpoint can ack Meta in well under a second (Meta retries on any slow or
non-2xx response, which would otherwise duplicate-deliver and hammer us).

The webhook persists nothing itself beyond reading the raw body; it hands
the parsed JSON payload to this task, which does the DB work (message
persistence + lead create/attach) inside its own session.

Idempotency lives in the data layer (UNIQUE on whatsapp_messages.wa_message_id),
so a retried task re-processing the same payload is harmless.
"""
from __future__ import annotations

import asyncio
import logging

from app.worker import celery_app

logger = logging.getLogger(__name__)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(
    name="app.tasks.whatsapp_tasks.process_inbound_whatsapp",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    retry_backoff=True,
    retry_jitter=True,
)
def process_inbound_whatsapp(self, payload: dict):
    """Persist inbound messages + create/attach leads for one webhook payload."""
    try:
        return _run_async(_process_async(payload))
    except Exception as exc:  # pragma: no cover - retry path
        logger.exception("whatsapp_task.inbound_failed")
        raise self.retry(exc=exc)


async def _process_async(payload: dict) -> dict:
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.comms.inbound import process_inbound_payload

    async with async_session_factory() as session:
        summary = await process_inbound_payload(session, payload)

    logger.info("whatsapp_task.inbound_processed", extra=summary)
    return summary
