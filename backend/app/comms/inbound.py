"""
app/comms/inbound.py — S29.

Everything needed to turn a Meta WhatsApp webhook POST into:
  1. persisted WhatsAppMessage rows (idempotent), and
  2. a Lead in the Leads page (created or de-duplicated), with a
     lead-activity note recording the inbound contact.

Split out from the webhook router so the logic is unit-testable without
FastAPI: the pure functions (signature verification, payload extraction,
phone normalization) take plain bytes/dicts and return plain values.

Meta payload shape (inbound message)
------------------------------------
  {"entry":[{"changes":[{"value":{
     "messaging_product":"whatsapp",
     "metadata":{"phone_number_id":"...","display_phone_number":"..."},
     "contacts":[{"profile":{"name":"Asha"},"wa_id":"919876543210"}],
     "messages":[{"from":"919876543210","id":"wamid.HBg...",
                  "timestamp":"1719580800","type":"text",
                  "text":{"body":"Hi, do you do laser?"}}]
  }}]}]}

The same callback URL also receives delivery *status* updates
(sent/delivered/read) — those carry ``value.statuses`` instead of
``value.messages`` and are handled separately by the existing engagement
recorder in comms/router.py. This module only cares about ``messages``.

DPDP note
---------
An inbound message is implied consent to converse about the enquiry — it is
NOT marketing opt-in. We deliberately do not touch the lead's marketing
preferences or enroll it in any campaign here. Marketing consent stays an
explicit, separate action.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.whatsapp_message import WhatsAppDirection, WhatsAppMessage

logger = logging.getLogger("comms.whatsapp_inbound")

# Source tag for leads created from an inbound WhatsApp message. Uses the
# canonical "whatsapp_dm" value (same _dm convention as instagram_dm) so the
# lead lands under the existing "WhatsApp" source chip on the Leads page —
# no separate inbox, no special-case label. Other inbound channels follow the
# same pattern (instagram_dm, etc.).
INBOUND_LEAD_SOURCE = "whatsapp_dm"

# Human placeholders for non-text inbound message types, so the inbox thread
# shows *something* meaningful and the encrypted body is never empty/None for
# a media message.
_TYPE_PLACEHOLDER = {
    "image":       "[image]",
    "video":       "[video]",
    "audio":       "[audio / voice note]",
    "document":    "[document]",
    "sticker":     "[sticker]",
    "location":    "[location]",
    "contacts":    "[contact card]",
    "button":      "[button reply]",
    "interactive": "[interactive reply]",
}


# ── Signature verification ────────────────────────────────────────────────────

def verify_signature(raw_body: bytes, signature_header: str, app_secret: str) -> bool:
    """
    Verify Meta's ``X-Hub-Signature-256`` HMAC over the raw request body.

    Header format: ``sha256=<hexdigest>``. The HMAC key is the app secret.

    Dev-mode escape hatch: if ``app_secret`` is empty we return True and log
    a warning — same posture as the existing SendGrid verifier. Set
    WABA_APP_SECRET in production to actually authenticate inbound POSTs.
    """
    if not app_secret:
        # S34: this previously returned True unconditionally, so a production
        # deployment that forgot WABA_APP_SECRET accepted ANY unauthenticated
        # POST to the inbound webhook — arbitrary lead injection and message
        # forgery from the open internet. The Zoho verifier already failed
        # closed in production; this one now matches it.
        from app.core.config import settings
        if getattr(settings, "APP_ENV", "development") == "production":
            logger.error(
                "WABA_APP_SECRET unset in production — rejecting WhatsApp "
                "webhook. Set WABA_APP_SECRET to authenticate inbound POSTs."
            )
            return False
        logger.warning(
            "WABA_APP_SECRET unset — accepting WhatsApp webhook without "
            "signature verification (non-production only)."
        )
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(
        app_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    provided = signature_header.split("=", 1)[1]
    return hmac.compare_digest(expected, provided)


# ── Payload extraction ────────────────────────────────────────────────────────

def extract_inbound_messages(body: dict) -> list[dict]:
    """
    Flatten a Meta webhook payload into a list of normalized message dicts.

    Each returned dict:
      {
        "wa_message_id": "wamid...",
        "wa_id":         "919876543210",   # digits, from message.from
        "profile_name":  "Asha" | None,
        "msg_type":      "text" | "image" | ...,
        "body":          "Hi, do you ..." (text or placeholder),
        "wa_timestamp":  datetime | None,
        "raw":           {...original message...},
      }

    Returns [] for status-only payloads (no ``messages``).
    """
    out: list[dict] = []
    for entry in (body or {}).get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            messages = value.get("messages") or []
            if not messages:
                continue
            # Build wa_id → profile name lookup from the contacts block.
            name_by_waid: dict[str, str] = {}
            for c in value.get("contacts") or []:
                wa_id = c.get("wa_id")
                name = (c.get("profile") or {}).get("name")
                if wa_id and name:
                    name_by_waid[wa_id] = name

            for m in messages:
                wa_id = m.get("from")
                if not wa_id:
                    continue
                mtype = m.get("type") or "unsupported"
                out.append({
                    "wa_message_id": m.get("id"),
                    "wa_id":         _digits(wa_id),
                    "profile_name":  name_by_waid.get(wa_id),
                    "msg_type":      mtype,
                    "body":          _message_text(m, mtype),
                    "wa_timestamp":  _epoch_to_dt(m.get("timestamp")),
                    "raw":           m,
                })
    return out


def _message_text(message: dict, mtype: str) -> str:
    """Pull display text for a message, falling back to a typed placeholder."""
    if mtype == "text":
        return (message.get("text") or {}).get("body") or ""
    # Media with a caption → use the caption alongside the placeholder.
    caption = (message.get(mtype) or {}).get("caption") if isinstance(
        message.get(mtype), dict
    ) else None
    placeholder = _TYPE_PLACEHOLDER.get(mtype, f"[{mtype}]")
    return f"{placeholder} {caption}".strip() if caption else placeholder


def _digits(value: str) -> str:
    return "".join(c for c in (value or "") if c.isdigit())


def _to_e164(wa_id: str) -> str:
    """wa_id is already country-coded digits (e.g. 919876543210) → +E.164."""
    d = _digits(wa_id)
    if len(d) == 10:        # bare Indian mobile, defensively add country code
        d = "91" + d
    return "+" + d


def _epoch_to_dt(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc)
    except (ValueError, TypeError, OSError):
        return None


def _display_name(profile_name: Optional[str], wa_id: str) -> str:
    """Lead full_name: profile name if present, else a masked fallback."""
    if profile_name and profile_name.strip():
        return profile_name.strip()[:200]
    tail = wa_id[-4:] if len(wa_id) >= 4 else wa_id
    return f"WhatsApp ••••{tail}"


# ── Persistence + lead wiring ─────────────────────────────────────────────────

async def process_inbound_payload(session: AsyncSession, body: dict) -> dict:
    """
    Process one webhook payload end-to-end inside a single session/transaction.

    For each inbound message:
      • insert a WhatsAppMessage (skip on duplicate wa_message_id),
      • create or find the Lead (dedup on phone, branch_id=NULL shared number),
      • link the message to the lead and log a lead-activity note.

    Returns a small summary dict for logging/metrics.
    """
    from app.services.lead_service import LeadService
    from app.db.models.lead import LeadActivityType

    messages = extract_inbound_messages(body)
    summary = {"messages": len(messages), "persisted": 0,
               "leads_created": 0, "duplicates": 0}
    if not messages:
        return summary

    lead_service = LeadService(session)

    for msg in messages:
        # ── Idempotent message insert ────────────────────────────────────
        if msg["wa_message_id"] and await _already_seen(session, msg["wa_message_id"]):
            summary["duplicates"] += 1
            continue

        phone_e164 = _to_e164(msg["wa_id"])
        full_name = _display_name(msg["profile_name"], msg["wa_id"])

        # ── Lead create / dedup (shared number → branch_id=None) ─────────
        lead, created = await lead_service.create_lead(
            full_name=full_name,
            phone=phone_e164,
            branch_id=None,
            source=INBOUND_LEAD_SOURCE,
            notes=(f"First WhatsApp message: {msg['body'][:240]}"
                   if created_note_wanted(msg) else None),
        )
        if created:
            summary["leads_created"] += 1

        # ── Persist the message row ──────────────────────────────────────
        row = WhatsAppMessage(
            wa_message_id = msg["wa_message_id"],
            direction     = WhatsAppDirection.INBOUND.value,
            wa_id         = msg["wa_id"],
            profile_name  = msg["profile_name"],
            lead_id       = lead.id,
            branch_id     = None,
            msg_type      = msg["msg_type"],
            body          = msg["body"] or None,
            wa_timestamp  = msg["wa_timestamp"],
            raw           = msg["raw"],
        )
        session.add(row)

        # ── Lead activity note (inbound = NOTE, not CONTACTED) ───────────
        # CONTACTED implies *staff* reached out; this is the customer
        # reaching in, so we log a NOTE on the whatsapp channel.
        await lead_service._record_activity(
            lead=lead,
            user_id=None,
            activity_type=LeadActivityType.NOTE,
            channel="whatsapp",
            summary=f"Inbound WhatsApp: {(msg['body'] or '')[:200]}",
        )

        try:
            await session.commit()
            summary["persisted"] += 1
        except IntegrityError:
            # Lost the race on the UNIQUE(wa_message_id) — another delivery
            # of the same message committed first. Safe to treat as dup.
            await session.rollback()
            summary["duplicates"] += 1

    return summary


def created_note_wanted(msg: dict) -> bool:
    """Only attach a first-message note when there's real text to show."""
    return bool(msg.get("body"))


async def _already_seen(session: AsyncSession, wa_message_id: str) -> bool:
    existing = (await session.execute(
        select(WhatsAppMessage.id)
        .where(WhatsAppMessage.wa_message_id == wa_message_id)
        .limit(1)
    )).first()
    return existing is not None
