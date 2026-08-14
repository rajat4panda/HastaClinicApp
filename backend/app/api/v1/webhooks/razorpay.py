"""
Razorpay webhook endpoint — P2-03.

Route: POST /api/v1/webhooks/razorpay

Contract we must honor:
  * Always return 200 on signatures we accept, even for duplicates. Razorpay
    retries aggressively on non-2xx, which would flood Celery.
  * Return 400 on signature mismatch. Razorpay doesn't care, but it lets ops
    diagnose misconfigured webhook secrets.
  * Never do business work inline. Persist the event row, enqueue a task,
    return. The HTTP roundtrip should be <100ms so Razorpay doesn't retry
    on slow handler. Heavy lifting (flipping appointments to CONFIRMED,
    sending WhatsApp, writing Payment rows) happens in the Celery task.

Rate limiting is applied at the nginx zone 'waba_hook' and also via slowapi
(see below) — 200/min per IP is generous and Razorpay comes from a small
set of IPs so bursts are rare.
"""
from __future__ import annotations

import json
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.limiter import limiter
from app.db.models.payment_intent import PaymentIntent
from app.db.models.razorpay_webhook_event import RazorpayWebhookEvent
from app.integrations.payment_gateway import RazorpayAdapter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


# Events we care about today. Everything else is accepted, logged, and
# ignored — we don't want to 400 on new Razorpay event types.
HANDLED_EVENT_TYPES = {
    "payment.captured",
    "payment.failed",
    "refund.processed",
    "refund.failed",
}


def _extract_razorpay_event_id(payload: dict) -> str | None:
    """
    Razorpay puts the unique event id in different places depending on the
    API version. We accept any of the well-known locations.
    """
    return (
        payload.get("id")
        or payload.get("event_id")
        or (payload.get("payload", {}).get("payment", {})
            .get("entity", {}).get("id"))
    )


def _extract_gateway_order_id(payload: dict) -> str | None:
    """Pull order_id out of the nested payment or refund payload."""
    try:
        entity = (
            payload["payload"].get("payment", {}).get("entity")
            or payload["payload"].get("refund", {}).get("entity")
            or {}
        )
        return entity.get("order_id")
    except (KeyError, AttributeError):
        return None


@router.post(
    "/razorpay",
    status_code=status.HTTP_200_OK,
    # Razorpay does not send auth headers; signature in X-Razorpay-Signature
    # is the only authenticator. Rate limit to keep a misconfigured peer
    # from flooding us.
)
@limiter.limit("200/minute")
async def razorpay_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Accept a Razorpay webhook, verify HMAC, dedupe by razorpay_event_id,
    and enqueue the async handler.
    """
    # ── Read the raw body BEFORE parsing JSON (signature is over raw bytes).
    raw_body = await request.body()
    signature = request.headers.get("X-Razorpay-Signature", "")

    # ── Signature check ────────────────────────────────────────────────────
    adapter = RazorpayAdapter()  # reads RAZORPAY_WEBHOOK_SECRET from env
    if not adapter.verify_webhook_signature(raw_body, signature):
        logger.warning(
            "razorpay.webhook.signature_invalid",
            extra={"signature": signature[:16] + "…" if signature else ""},
        )
        raise HTTPException(status_code=400, detail="Invalid signature")

    # ── Parse JSON ─────────────────────────────────────────────────────────
    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    event_id   = _extract_razorpay_event_id(payload)
    event_type = payload.get("event") or "unknown"

    if not event_id:
        logger.warning(
            "razorpay.webhook.missing_event_id",
            extra={"event_type": event_type},
        )
        # 200 — we don't want Razorpay to retry on malformed events.
        return {"status": "ignored", "reason": "missing_event_id"}

    # ── Link to our PaymentIntent (best-effort) ───────────────────────────
    gateway_order_id = _extract_gateway_order_id(payload)
    intent: PaymentIntent | None = None
    if gateway_order_id:
        intent_q = await db.execute(
            select(PaymentIntent).where(
                PaymentIntent.gateway_order_id == gateway_order_id
            )
        )
        intent = intent_q.scalars().first()

    # ── Idempotent insert ─────────────────────────────────────────────────
    # UNIQUE(razorpay_event_id) is the dedup mechanism. On a duplicate
    # delivery we catch IntegrityError, log a dedup hit, and return 200.
    event_row = RazorpayWebhookEvent(
        razorpay_event_id=event_id,
        event_type=event_type,
        payment_intent_id=intent.id if intent else None,
        payload=payload,
        signature=signature,
    )
    db.add(event_row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        logger.info(
            "razorpay.webhook.duplicate",
            extra={"razorpay_event_id": event_id, "event_type": event_type},
        )
        return {"status": "duplicate", "event_id": event_id}

    # ── Enqueue async handler ─────────────────────────────────────────────
    # Do not import at module top — avoids a circular between
    # app.tasks and app.api. Lazy import is cheap here.
    if event_type in HANDLED_EVENT_TYPES:
        from app.tasks.payment_tasks import handle_razorpay_webhook_event

        handle_razorpay_webhook_event.delay(str(event_row.id))
        logger.info(
            "razorpay.webhook.enqueued",
            extra={
                "event_row_id":   str(event_row.id),
                "razorpay_event_id": event_id,
                "event_type":     event_type,
                "intent_matched": intent is not None,
            },
        )
    else:
        logger.info(
            "razorpay.webhook.unhandled_type",
            extra={"razorpay_event_id": event_id, "event_type": event_type},
        )

    return {"status": "accepted", "event_id": event_id}
