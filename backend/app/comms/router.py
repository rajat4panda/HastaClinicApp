"""
Communications API Router — /api/v1/comms  (Step 12)

GET  /comms/health          Channel health (configured / not configured)
POST /comms/test            Send a test message on any channel
GET  /comms/log             Recent send log from Redis
POST /comms/webhook/waba    WhatsApp status callback (webhook verification + event log)
"""
from __future__ import annotations

from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy import select

from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User, UserRole
from app.comms.service import CommsService

router = APIRouter(prefix="/comms", tags=["Communications"])

_ALL   = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR]
BranchIdDep = Annotated[UUID, Depends(get_branch_id)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _svc() -> CommsService:
    return CommsService()


# ── Health ────────────────────────────────────────────────────────────────────

@router.get("/health", dependencies=[Depends(require_roles(*_ALL))])
async def comms_health(svc: CommsService = Depends(_svc)) -> dict:
    """Returns which channels are configured."""
    return svc.channel_status()


# ── Test send ─────────────────────────────────────────────────────────────────

class TestSendRequest(BaseModel):
    channel:  str              # "whatsapp" | "sms" | "email"
    to:       str              # phone or email address
    message:  str = "This is a test message from HASTA Clinic platform."
    name:     str = "Test User"


@router.post("/test", dependencies=[Depends(require_roles(*_ALL))])
async def test_send(
    body: TestSendRequest,
    svc:  CommsService = Depends(_svc),
) -> dict:
    """Send a test message on the specified channel."""
    if body.channel == "whatsapp":
        result = await svc.send_whatsapp(body.to, body.message)
    elif body.channel == "sms":
        result = await svc.send_sms(body.to, body.message)
    elif body.channel == "email":
        result = await svc.send_email(
            body.to, body.name,
            subject="HASTA — Test Message",
            html_body=f"<p>{body.message}</p>",
        )
    else:
        return {"success": False, "error": f"Unknown channel: {body.channel}"}

    return {
        "success":    result.success,
        "channel":    result.channel,
        "message_id": result.message_id,
        "error":      result.error,
    }


# ── Send log ──────────────────────────────────────────────────────────────────

@router.get("/log", dependencies=[Depends(require_roles(*_ALL))])
async def get_comms_log(
    branch_id: BranchIdDep,
    limit:     int = Query(50, ge=1, le=200),
    svc:       CommsService = Depends(_svc),
) -> list[dict]:
    """Return recent communication log entries (stored in Redis, 7-day TTL)."""
    return await svc.get_log(str(branch_id), limit)


# ── WABA Webhook ──────────────────────────────────────────────────────────────

@router.get("/webhook/waba")
async def waba_webhook_verify(
    request: Request,
) -> Response:
    """
    Meta webhook verification challenge.
    Meta GET request contains: hub.mode, hub.verify_token, hub.challenge
    """
    from app.core.config import settings
    params      = request.query_params
    mode        = params.get("hub.mode")
    token       = params.get("hub.verify_token")
    challenge   = params.get("hub.challenge")
    verify_tok  = getattr(settings, "WABA_VERIFY_TOKEN", "")

    if mode == "subscribe" and token == verify_tok:
        return PlainTextResponse(challenge or "")
    return Response(status_code=403)


@router.post("/webhook/waba")
async def waba_webhook_events(request: Request) -> dict:
    """
    Receive WhatsApp webhook events on the single Meta callback URL.

    Meta delivers two kinds of payloads here:
      • status updates (value.statuses) — delivery receipts for our outbound
        campaign sends → recorded as campaign_engagement (S16, unchanged).
      • inbound messages (value.messages) — a customer messaging the clinic
        number → persisted + turned into a Lead (S29).

    Security (S29): we verify Meta's X-Hub-Signature-256 HMAC over the raw
    body using WABA_APP_SECRET before doing anything. If the secret is unset
    (dev), we accept with a logged warning. Inbound processing is handed to a
    Celery task so we ack Meta in <1s and never trigger its retry storm.
    """
    import logging
    from app.comms.inbound import verify_signature, extract_inbound_messages
    from app.core.config import settings

    logger = logging.getLogger("comms.waba_webhook")

    raw = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not verify_signature(raw, signature, getattr(settings, "WABA_APP_SECRET", "")):
        logger.warning("WABA webhook: signature invalid; rejecting")
        # 200 (not 4xx) so a momentary secret mismatch doesn't make Meta
        # retry-flood; the rejection is logged for ops.
        return {"status": "rejected"}

    try:
        body = await request.json()
    except Exception:
        logger.warning("WABA webhook: body not JSON")
        return {"status": "ok"}

    # ── Status updates → engagement (existing, inline) ───────────────────
    try:
        await _record_waba_engagement(body)
    except Exception as e:
        logger.exception("WABA engagement handler failed: %s", e)

    # ── Inbound messages → lead (S29, off-loaded to Celery) ──────────────
    try:
        if extract_inbound_messages(body):
            from app.tasks.whatsapp_tasks import process_inbound_whatsapp
            process_inbound_whatsapp.delay(body)
    except Exception as e:
        logger.exception("WABA inbound enqueue failed: %s", e)

    return {"status": "ok"}


async def _record_waba_engagement(body: dict) -> None:
    """Parse a WABA webhook payload and insert campaign_engagement rows
    for any matching campaign send.

    WABA payload shape (status updates):
      {"entry": [{"changes": [{"value": {"statuses": [
        {"id": "wamid.HBgL...", "status": "sent"|"delivered"|"read"|"failed",
         "timestamp": "1709...", ...}
      ]}}]}]}
    """
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.db.models.marketing import CampaignEngagement, CampaignSend

    statuses = _waba_extract_statuses(body)
    if not statuses:
        return

    async with async_session_factory() as session:
        for s in statuses:
            msg_id  = s.get("id")
            wa_kind = s.get("status")
            if not msg_id or not wa_kind:
                continue
            send = (await session.execute(
                select(CampaignSend)
                .where(CampaignSend.provider_message_id == msg_id)
                .limit(1)
            )).scalar_one_or_none()
            if send is None:
                continue
            kind = _waba_to_engagement_kind(wa_kind)
            if kind is None:
                continue
            row = CampaignEngagement(
                send_id     = send.id,
                kind        = kind,
                detail      = {"raw": s},
            )
            session.add(row)
        await session.commit()


def _waba_extract_statuses(body: dict) -> list[dict]:
    out = []
    for entry in (body or {}).get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for s in value.get("statuses") or []:
                out.append(s)
    return out


def _waba_to_engagement_kind(wa_kind: str) -> Optional[str]:
    """WABA's 'sent' is not engagement — we already recorded it at dispatch.
    Engagement starts at 'delivered'."""
    return {
        "delivered": "DELIVERED",
        "read":      "READ",
        "failed":    "FAILED",
    }.get(wa_kind)


# ── SendGrid Webhook (S16) ──────────────────────────────────────────────

@router.post("/webhook/sendgrid")
async def sendgrid_webhook_events(request: Request) -> dict:
    """Receive SendGrid Event Webhook payloads.

    Authenticity: SendGrid signs each request with an Ed25519 signature
    over the raw body. The verifier reads
    ``settings.SENDGRID_WEBHOOK_PUBLIC_KEY``; if unset, we accept the
    request without signature verification (dev mode) and log a warning.

    SendGrid payload is a JSON ARRAY (not object) of events:
      [{"event": "delivered"|"open"|"click"|"bounce"|"unsubscribe",
        "sg_message_id": "abc.123...",
        "timestamp": 1709...},
       ...]
    """
    import logging
    logger = logging.getLogger("comms.sendgrid_webhook")
    raw = await request.body()
    if not _verify_sendgrid_signature(raw, request.headers):
        logger.warning("SendGrid webhook: signature invalid; rejecting")
        return {"status": "rejected"}
    try:
        body = await request.json()
        if not isinstance(body, list):
            return {"status": "ok"}
        await _record_sendgrid_engagement(body)
    except Exception as e:
        logger.exception("SendGrid webhook handler failed: %s", e)
    return {"status": "ok"}


def _verify_sendgrid_signature(raw: bytes, headers) -> bool:
    """Verify the Ed25519 signature on a SendGrid webhook request.

    Headers used:
      X-Twilio-Email-Event-Webhook-Signature  (base64-encoded sig)
      X-Twilio-Email-Event-Webhook-Timestamp  (unix seconds)

    The signing payload is timestamp + raw_body. If
    ``SENDGRID_WEBHOOK_PUBLIC_KEY`` is unset, this returns True (dev
    mode) and emits a warning the first time it's hit.

    We deliberately don't pull in PyNaCl as a new dep — SendGrid uses
    ECDSA P-256 in their docs, despite the field name being
    'EllipticCurvePublicKey'. The cryptography lib already in
    requirements handles it.
    """
    import logging
    from app.core.config import settings

    pub_key = getattr(settings, "SENDGRID_WEBHOOK_PUBLIC_KEY", "")
    if not pub_key:
        logging.getLogger("comms.sendgrid_webhook").warning(
            "SENDGRID_WEBHOOK_PUBLIC_KEY unset — accepting webhook without verification"
        )
        return True

    sig = headers.get("X-Twilio-Email-Event-Webhook-Signature")
    ts  = headers.get("X-Twilio-Email-Event-Webhook-Timestamp")
    if not (sig and ts):
        return False
    try:
        import base64
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.serialization import load_der_public_key
        from cryptography.hazmat.primitives import hashes
        from cryptography.exceptions import InvalidSignature

        pk = load_der_public_key(base64.b64decode(pub_key))
        if not isinstance(pk, ec.EllipticCurvePublicKey):
            return False
        payload = ts.encode() + raw
        pk.verify(base64.b64decode(sig), payload, ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False
    except Exception:
        # Defensive: malformed keys / sigs simply reject rather than 500
        return False


async def _record_sendgrid_engagement(events: list[dict]) -> None:
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.db.models.marketing import CampaignEngagement, CampaignSend

    async with async_session_factory() as session:
        for ev in events:
            msg_id = ev.get("sg_message_id") or ev.get("smtp-id")
            if not msg_id:
                continue
            send = (await session.execute(
                select(CampaignSend)
                .where(CampaignSend.provider_message_id == msg_id)
                .limit(1)
            )).scalar_one_or_none()
            if send is None:
                continue
            kind = _sendgrid_event_to_kind(ev.get("event"))
            if kind is None:
                continue
            row = CampaignEngagement(
                send_id = send.id,
                kind    = kind,
                detail  = {"raw": ev},
            )
            session.add(row)
        await session.commit()


def _sendgrid_event_to_kind(sg_event: Optional[str]) -> Optional[str]:
    """Map SendGrid event names to our engagement kinds."""
    return {
        "delivered":     "DELIVERED",
        "open":          "READ",
        "click":         "CLICKED",
        "bounce":        "BOUNCED",
        "dropped":       "BOUNCED",
        "spamreport":    "BOUNCED",
        "unsubscribe":   "UNSUBSCRIBED",
        "group_unsubscribe": "UNSUBSCRIBED",
        "deferred":      None,    # Transient — ignore
        "processed":     None,    # Pre-delivery — ignore
    }.get(sg_event)
