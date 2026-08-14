"""Unit tests for the Zoho inbound webhook — S22 (P4-11).

Focus on the security and correctness invariants:
  • signature verification (valid / invalid / prod fail-closed / dev skip)
  • payment idempotency (a redelivered payment is applied once)
  • invoice status mapping

All DB access is mocked. The dedup query lives inside `_already_processed`,
which we patch — so the single `session.execute` in each reconciler is the
Invoice lookup, keeping the fakes simple.
"""
from __future__ import annotations

import hashlib
import hmac
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.db.models.invoice import InvoiceStatus
from app.zoho import webhook as wh


# ── Signature ────────────────────────────────────────────────────────────────

def _sig(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_signature_valid(monkeypatch):
    monkeypatch.setattr(wh.settings, "ZOHO_WEBHOOK_SECRET", "shh", raising=False)
    body = b'{"event_type":"invoice.paid"}'
    assert wh._verify_signature(body, _sig("shh", body)) is True


def test_signature_invalid(monkeypatch):
    monkeypatch.setattr(wh.settings, "ZOHO_WEBHOOK_SECRET", "shh", raising=False)
    body = b'{"event_type":"invoice.paid"}'
    assert wh._verify_signature(body, "deadbeef") is False
    assert wh._verify_signature(body, None) is False


def test_signature_no_secret_dev_skips(monkeypatch):
    monkeypatch.setattr(wh.settings, "ZOHO_WEBHOOK_SECRET", "", raising=False)
    monkeypatch.setattr(wh.settings, "APP_ENV", "development", raising=False)
    assert wh._verify_signature(b"x", None) is True


def test_signature_no_secret_prod_fails_closed(monkeypatch):
    monkeypatch.setattr(wh.settings, "ZOHO_WEBHOOK_SECRET", "", raising=False)
    monkeypatch.setattr(wh.settings, "APP_ENV", "production", raising=False)
    assert wh._verify_signature(b"x", "anything") is False


# ── Reconcile fakes ────────────────────────────────────────────────────────────

def _fake_session(invoice):
    s = MagicMock()
    result = MagicMock()
    result.scalar_one_or_none = MagicMock(return_value=invoice)
    s.execute = AsyncMock(return_value=result)
    s.commit  = AsyncMock()
    s.add     = MagicMock()
    return s


def _invoice():
    return SimpleNamespace(
        id=uuid4(), invoice_number="INV-1",
        amount_paid=Decimal("0"), balance_due=Decimal("1000"),
        total_amount=Decimal("1000"), status=InvoiceStatus.CONFIRMED,
        zoho_invoice_id="zoho-inv-1",
    )


@pytest.mark.asyncio
async def test_payment_applied_once_then_deduped():
    inv = _invoice()
    session = _fake_session(inv)
    payload = {"event_type": "payment.created",
               "payment": {"payment_id": "pay-9", "invoice_id": "zoho-inv-1", "amount": 400}}

    # First delivery: not yet processed → apply.
    with patch.object(wh, "_already_processed", AsyncMock(return_value=False)):
        await wh._reconcile_payment_event(session, payload)
    assert inv.amount_paid == Decimal("400")
    assert inv.status == InvoiceStatus.PARTIALLY_PAID
    session.add.assert_called_once()           # audit row staged
    assert session.commit.await_count == 1

    # Redelivery: already processed → skip (no double count, no new audit/commit).
    with patch.object(wh, "_already_processed", AsyncMock(return_value=True)):
        await wh._reconcile_payment_event(session, payload)
    assert inv.amount_paid == Decimal("400")   # unchanged
    session.add.assert_called_once()           # still just the one
    assert session.commit.await_count == 1


@pytest.mark.asyncio
async def test_payment_marks_paid_when_balance_clears():
    inv = _invoice()
    session = _fake_session(inv)
    payload = {"event_type": "payment.created",
               "payment": {"payment_id": "pay-1", "invoice_id": "zoho-inv-1", "amount": 1000}}
    with patch.object(wh, "_already_processed", AsyncMock(return_value=False)):
        await wh._reconcile_payment_event(session, payload)
    assert inv.amount_paid == Decimal("1000")
    assert inv.balance_due == Decimal("0")
    assert inv.status == InvoiceStatus.PAID


@pytest.mark.asyncio
async def test_invoice_void_maps_to_cancelled():
    inv = _invoice()
    session = _fake_session(inv)
    payload = {"event_type": "invoice.updated",
               "invoice": {"invoice_id": "zoho-inv-1", "status": "void"}}
    with patch.object(wh, "_already_processed", AsyncMock(return_value=False)):
        await wh._reconcile_invoice_event(session, payload)
    assert inv.status == InvoiceStatus.CANCELLED
    session.add.assert_called_once()
