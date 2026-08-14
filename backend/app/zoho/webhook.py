"""
P4-11 / S22 — Zoho Books inbound webhook handler (LIVE).

Receives Zoho Books events and reconciles local Invoice state:

  • invoice.* (paid / updated / void / …) → sync local invoice.status,
    balance_due, total_amount  (absolute assignments — naturally idempotent)
  • payment.*  (created)                  → add to local invoice.amount_paid
    (an INCREMENT — must be de-duplicated, see below)

Security
--------
Zoho signs the raw body with HMAC-SHA256 in 'X-Zoho-Webhook-Signature' using
ZOHO_WEBHOOK_SECRET. If the secret is unset we **fail closed in production**
(reject) and only skip the check in non-production for local testing.

Idempotency
-----------
Zoho retries a webhook on any non-2xx, and may even re-deliver after a 2xx. The
payment path increments amount_paid, so a re-delivery would double-count. Every
processed event is recorded in ``zoho_sync_logs`` and we de-duplicate before
mutating:

  • payment events  → keyed on Zoho's ``payment_id`` (the stable identity of the
    money movement).
  • invoice events  → keyed on a SHA-256 of the event body (a redelivered
    identical event is skipped; a genuinely new status change has a new hash).

The audit row is written in the **same transaction** as the invoice mutation,
so they commit atomically — a crash between mutate and log can't leave a
payment applied-but-unrecorded (which would let a retry double-apply).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.invoice import Invoice, InvoiceStatus
from app.db.models.zoho import ZohoEntityType, ZohoStatus, ZohoSyncLog


log = logging.getLogger("app.zoho.webhook")


# ── Signature ────────────────────────────────────────────────────────────────

def _verify_signature(body: bytes, signature: Optional[str]) -> bool:
    """Verify the Zoho HMAC-SHA256 signature of the raw body.

    Fail closed in production when the secret is missing; allow a skip only in
    non-production so local/dev testing isn't blocked.
    """
    secret = getattr(settings, "ZOHO_WEBHOOK_SECRET", "") or ""
    if not secret:
        if getattr(settings, "APP_ENV", "development") == "production":
            log.error("ZOHO_WEBHOOK_SECRET unset in production — rejecting webhook")
            return False
        log.warning("ZOHO_WEBHOOK_SECRET unset — signature check skipped (non-production only)")
        return True
    if not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _hash(data: dict) -> str:
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


async def _already_processed(
    session: AsyncSession,
    *,
    entity_type: ZohoEntityType,
    zoho_id:     Optional[str],
    phash:       Optional[str],
) -> bool:
    """True if a successful inbound log already exists for this event.

    payment events de-dupe on zoho_id (payment_id); invoice events on phash.
    """
    q = select(ZohoSyncLog.id).where(
        ZohoSyncLog.entity_type == entity_type,
        ZohoSyncLog.status == ZohoStatus.SUCCESS,
    )
    if zoho_id:
        q = q.where(ZohoSyncLog.zoho_id == zoho_id)
    elif phash:
        q = q.where(ZohoSyncLog.payload_hash == phash)
    else:
        return False
    return (await session.execute(q.limit(1))).scalar_one_or_none() is not None


def _stage_audit(
    session: AsyncSession,
    *,
    entity_type: ZohoEntityType,
    entity_id,
    zoho_id:  Optional[str],
    phash:    str,
) -> None:
    """Stage (do NOT commit) an inbound audit row, marked synced.

    Caller commits it together with the invoice mutation for atomicity.
    """
    import datetime as _dt
    session.add(ZohoSyncLog(
        entity_type   = entity_type,
        entity_id     = entity_id,
        zoho_id       = zoho_id,
        status        = ZohoStatus.SUCCESS,
        payload_hash  = phash,
        attempt_count = 1,
        synced_at     = _dt.datetime.utcnow(),
    ))


# ── Entrypoint ───────────────────────────────────────────────────────────────

async def process_zoho_event(request: Request, session: AsyncSession) -> dict:
    """Called from app/zoho/router.py. Returns 2xx in all normal cases; raises
    401 only on signature failure (so Zoho stops sending unsigned junk)."""
    raw = await request.body()
    signature = request.headers.get("X-Zoho-Webhook-Signature")

    if not _verify_signature(raw, signature):
        log.warning("Zoho webhook signature verification failed")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

    try:
        payload = json.loads(raw)
    except Exception:
        log.warning("Zoho webhook body not JSON, ignoring")
        return {"status": "ok", "ignored": "non_json"}

    event_type = payload.get("event_type") or payload.get("eventType") or "unknown"
    log.info("Zoho webhook received: %s", event_type)

    try:
        if event_type.startswith("invoice"):
            await _reconcile_invoice_event(session, payload)
        elif event_type.startswith("payment"):
            await _reconcile_payment_event(session, payload)
        else:
            log.info("Zoho event %s — no handler, acknowledged", event_type)
    except Exception:
        # Already logged. Roll back so the request-scoped session is clean.
        # We still 200 — Zoho retries rarely help and the nightly pull job
        # reconciles. (Idempotency means a later retry is safe anyway.)
        try:
            await session.rollback()
        except Exception:
            pass
        log.exception("Zoho webhook handler failed (will be reconciled by nightly pull)")

    return {"status": "ok", "event_type": event_type}


# ── Reconcilers ────────────────────────────────────────────────────────────────

_STATUS_MAP = {
    "sent":           InvoiceStatus.CONFIRMED,
    "draft":          InvoiceStatus.DRAFT,
    "partially_paid": InvoiceStatus.PARTIALLY_PAID,
    "paid":           InvoiceStatus.PAID,
    "overdue":        InvoiceStatus.CONFIRMED,
    "void":           InvoiceStatus.CANCELLED,
    "cancelled":      InvoiceStatus.CANCELLED,
}


async def _reconcile_invoice_event(session: AsyncSession, payload: dict) -> None:
    """Zoho payload: { "invoice": {"invoice_id": "...", "status": "paid", ...} }."""
    inv_data = payload.get("invoice") or {}
    zoho_invoice_id = inv_data.get("invoice_id")
    if not zoho_invoice_id:
        log.info("Invoice event lacks invoice_id; skipped")
        return

    local = (await session.execute(
        select(Invoice).where(Invoice.zoho_invoice_id == zoho_invoice_id)
    )).scalar_one_or_none()
    if local is None:
        log.info("No local invoice for zoho_invoice_id=%s", zoho_invoice_id)
        return

    phash = _hash({"t": "invoice", **inv_data})
    if await _already_processed(session, entity_type=ZohoEntityType.INVOICE,
                                zoho_id=None, phash=phash):
        log.info("Duplicate invoice event for %s — skipped", local.invoice_number)
        return

    new_status = _STATUS_MAP.get((inv_data.get("status") or "").lower())
    if new_status and local.status != new_status:
        log.info("Invoice %s: %s -> %s (from Zoho)", local.invoice_number, local.status, new_status)
        local.status = new_status

    if "balance" in inv_data:
        try:
            local.balance_due = Decimal(str(inv_data["balance"]))
        except Exception:
            pass
    if "total" in inv_data:
        try:
            local.total_amount = Decimal(str(inv_data["total"]))
        except Exception:
            pass

    _stage_audit(session, entity_type=ZohoEntityType.INVOICE, entity_id=local.id,
                 zoho_id=zoho_invoice_id, phash=phash)
    await session.commit()


async def _reconcile_payment_event(session: AsyncSession, payload: dict) -> None:
    """Zoho payload: { "payment": {"payment_id": "...", "invoice_id": "...",
    "amount": 1500.0, ...} }. Increments the parent invoice's amount_paid —
    de-duplicated on payment_id so retries don't double-count."""
    pay_data = payload.get("payment") or {}
    zoho_invoice_id = pay_data.get("invoice_id")
    payment_id      = pay_data.get("payment_id") or pay_data.get("payment_number")
    if not zoho_invoice_id:
        return

    local = (await session.execute(
        select(Invoice).where(Invoice.zoho_invoice_id == zoho_invoice_id)
    )).scalar_one_or_none()
    if local is None:
        return

    phash = _hash({"t": "payment", **pay_data})
    # Prefer payment_id for de-dup; fall back to body hash if Zoho omits it.
    if await _already_processed(session, entity_type=ZohoEntityType.PAYMENT,
                                zoho_id=payment_id, phash=phash):
        log.info("Duplicate Zoho payment %s for %s — skipped",
                 payment_id, local.invoice_number)
        return

    try:
        amt = Decimal(str(pay_data.get("amount", 0)))
    except Exception:
        amt = Decimal("0")

    if amt > 0:
        local.amount_paid = (local.amount_paid or Decimal("0")) + amt
        local.balance_due = max(
            Decimal("0"),
            (local.total_amount or Decimal("0")) - local.amount_paid,
        )
        if local.balance_due == 0:
            local.status = InvoiceStatus.PAID
        elif local.amount_paid > 0:
            local.status = InvoiceStatus.PARTIALLY_PAID
        log.info("Invoice %s: +%s from Zoho payment %s, balance_due=%s",
                 local.invoice_number, amt, payment_id, local.balance_due)

    _stage_audit(session, entity_type=ZohoEntityType.PAYMENT, entity_id=local.id,
                 zoho_id=payment_id, phash=phash)
    await session.commit()
