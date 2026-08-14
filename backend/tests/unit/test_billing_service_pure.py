"""Unit tests for BillingService pure methods — P3-17.

All methods tested here are synchronous and require no DB/Redis.
Tests extracted directly from the function bodies in billing/service.py.
"""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.billing.service import BillingService, D
from app.billing.schemas import PaymentRequest, PaymentSplitRequest
from app.db.models.invoice import InvoiceStatus
from app.db.models.payment import (
    Payment, PaymentMode, PaymentSplit,
    PaymentStatus, ReconciliationStatus,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _svc() -> BillingService:
    """BillingService with a stubbed repo and session — pure-method tests only."""
    svc = BillingService(session=AsyncMock())
    svc.repo = AsyncMock()
    return svc


def _invoice(**kwargs) -> MagicMock:
    inv = MagicMock()
    inv.status      = kwargs.get("status",      InvoiceStatus.CONFIRMED)
    inv.amount_paid = kwargs.get("amount_paid",  "0.00")
    inv.balance_due = kwargs.get("balance_due",  "1000.00")
    inv.items       = kwargs.get("items",        [MagicMock()])
    return inv


# ── _normalize_splits ─────────────────────────────────────────────────────────

class TestNormalizeSplits:
    def test_passes_through_explicit_splits(self):
        svc = _svc()
        split = PaymentSplitRequest(paymentMethod=PaymentMode.CASH.value, amount=500.0)
        body  = PaymentRequest(splits=[split])
        result = svc._normalize_splits(body)
        assert result == [split]

    def test_builds_single_split_from_method_plus_amount(self):
        svc  = _svc()
        body = PaymentRequest(paymentMethod=PaymentMode.CASH.value, amount=750.0)
        result = svc._normalize_splits(body)
        assert len(result) == 1
        assert result[0].paymentMethod == PaymentMode.CASH.value
        assert result[0].amount == 750.0

    def test_raises_422_when_neither_splits_nor_amount(self):
        svc  = _svc()
        body = PaymentRequest()      # no splits, no amount, no method
        with pytest.raises(HTTPException) as exc:
            svc._normalize_splits(body)
        assert exc.value.status_code == 422

    def test_raises_422_when_amount_but_no_method(self):
        svc  = _svc()
        body = PaymentRequest(amount=500.0)   # method is None
        with pytest.raises(HTTPException) as exc:
            svc._normalize_splits(body)
        assert exc.value.status_code == 422


# ── _validate_invoice_for_payment ─────────────────────────────────────────────

class TestValidateInvoiceForPayment:
    def test_cancelled_invoice_raises_422(self):
        svc = _svc()
        inv = _invoice(status=InvoiceStatus.CANCELLED)
        with pytest.raises(HTTPException) as exc:
            svc._validate_invoice_for_payment(inv)
        assert exc.value.status_code == 422
        assert "cancelled" in exc.value.detail.lower()

    def test_draft_invoice_raises_422(self):
        svc = _svc()
        inv = _invoice(status=InvoiceStatus.DRAFT)
        with pytest.raises(HTTPException) as exc:
            svc._validate_invoice_for_payment(inv)
        assert exc.value.status_code == 422
        assert "finalize" in exc.value.detail.lower()

    def test_paid_invoice_raises_422(self):
        svc = _svc()
        inv = _invoice(status=InvoiceStatus.PAID)
        with pytest.raises(HTTPException) as exc:
            svc._validate_invoice_for_payment(inv)
        assert exc.value.status_code == 422

    def test_confirmed_invoice_passes(self):
        svc = _svc()
        inv = _invoice(status=InvoiceStatus.CONFIRMED)
        svc._validate_invoice_for_payment(inv)   # should not raise

    def test_paid_invoice_rejects_further_payment(self):
        """Once an invoice is PAID, no further payment is accepted.
        (The old SETTLED→PAID rename changed semantics: SETTLED used to
        permit deposit-style topups; PAID is terminal.)"""
        svc = _svc()
        inv = _invoice(status=InvoiceStatus.PAID)
        with pytest.raises(HTTPException) as exc:
            svc._validate_invoice_for_payment(inv)
        assert exc.value.status_code == 422


# ── _validate_payment_splits ──────────────────────────────────────────────────

class TestValidatePaymentSplits:
    def test_empty_splits_raises_422(self):
        svc = _svc()
        with pytest.raises(HTTPException) as exc:
            svc._validate_payment_splits([])
        assert exc.value.status_code == 422

    def test_zero_amount_split_raises_422(self):
        svc = _svc()
        splits = [PaymentSplitRequest(paymentMethod=PaymentMode.CASH.value, amount=0.0)]
        with pytest.raises(HTTPException) as exc:
            svc._validate_payment_splits(splits)
        assert exc.value.status_code == 422

    def test_negative_amount_raises_422(self):
        svc = _svc()
        splits = [PaymentSplitRequest(paymentMethod=PaymentMode.CASH.value, amount=-100.0)]
        with pytest.raises(HTTPException) as exc:
            svc._validate_payment_splits(splits)
        assert exc.value.status_code == 422

    def test_card_without_reference_raises_422(self):
        svc = _svc()
        splits = [PaymentSplitRequest(paymentMethod=PaymentMode.CARD.value, amount=500.0)]
        with pytest.raises(HTTPException) as exc:
            svc._validate_payment_splits(splits)
        assert exc.value.status_code == 422
        assert "reference" in exc.value.detail.lower()

    def test_upi_without_reference_raises_422(self):
        svc = _svc()
        splits = [PaymentSplitRequest(paymentMethod=PaymentMode.UPI.value, amount=500.0)]
        with pytest.raises(HTTPException) as exc:
            svc._validate_payment_splits(splits)
        assert exc.value.status_code == 422

    def test_card_with_reference_passes(self):
        svc = _svc()
        splits = [PaymentSplitRequest(
            paymentMethod=PaymentMode.CARD.value, amount=500.0, referenceNumber="TXN123"
        )]
        total = svc._validate_payment_splits(splits)
        assert total == Decimal("500.00")

    def test_cash_without_reference_passes(self):
        svc = _svc()
        splits = [PaymentSplitRequest(paymentMethod=PaymentMode.CASH.value, amount=300.0)]
        total = svc._validate_payment_splits(splits)
        assert total == Decimal("300.00")

    def test_multi_split_returns_correct_total(self):
        svc = _svc()
        splits = [
            PaymentSplitRequest(paymentMethod=PaymentMode.CASH.value, amount=200.0),
            PaymentSplitRequest(paymentMethod=PaymentMode.UPI.value,  amount=300.0, referenceNumber="UPI-REF"),
        ]
        total = svc._validate_payment_splits(splits)
        assert total == Decimal("500.00")


# ── _exception_flags ──────────────────────────────────────────────────────────

class TestExceptionFlags:
    def _payment(self, **kwargs) -> MagicMock:
        p = MagicMock()
        p.is_split_payment      = kwargs.get("is_split_payment", False)
        p.splits                = kwargs.get("splits", [])
        p.status                = kwargs.get("status", PaymentStatus.SUCCESS)
        p.reconciliation_status = kwargs.get("rec", ReconciliationStatus.OPEN)
        return p

    def test_no_flags_for_clean_payment(self):
        svc  = _svc()
        pay  = self._payment()
        inv  = _invoice(status=InvoiceStatus.PAID)
        assert svc._exception_flags(pay, inv) == []

    def test_failed_payment_adds_flag(self):
        svc  = _svc()
        pay  = self._payment(status=PaymentStatus.FAILED)
        inv  = _invoice()
        flags = svc._exception_flags(pay, inv)
        assert "PAYMENT_NOT_SETTLED" in flags

    def test_cancelled_invoice_adds_flag(self):
        svc  = _svc()
        pay  = self._payment()
        inv  = _invoice(status=InvoiceStatus.CANCELLED)
        flags = svc._exception_flags(pay, inv)
        assert "INVOICE_CANCELLED" in flags

    def test_post_close_collection_adds_flag(self):
        svc  = _svc()
        pay  = self._payment(rec=ReconciliationStatus.POST_CLOSE)
        inv  = _invoice()
        flags = svc._exception_flags(pay, inv)
        assert "POST_CLOSE_COLLECTION" in flags

    def test_split_count_mismatch_single_split_flagged(self):
        svc    = _svc()
        split  = MagicMock()
        split.payment_mode     = PaymentMode.CASH
        split.reference_number = ""
        pay    = self._payment(is_split_payment=True, splits=[split])
        inv    = _invoice()
        flags  = svc._exception_flags(pay, inv)
        assert "SPLIT_COUNT_MISMATCH" in flags

    def test_missing_reference_on_split_card_adds_flag(self):
        svc    = _svc()
        split  = MagicMock()
        split.payment_mode     = PaymentMode.CARD
        split.reference_number = ""
        pay    = self._payment(is_split_payment=False, splits=[split])
        inv    = _invoice()
        flags  = svc._exception_flags(pay, inv)
        assert "MISSING_REFERENCE" in flags


# ── D() helper ────────────────────────────────────────────────────────────────

class TestDecimalHelper:
    def test_int_input(self):
        assert D(100) == Decimal("100.00")

    def test_str_input(self):
        assert D("123.456") == Decimal("123.46")   # rounds half-up

    def test_none_input_gives_zero(self):
        assert D(None) == Decimal("0.00")

    def test_float_input_rounds_correctly(self):
        # 0.1 + 0.2 in float ≠ 0.3 — D() must fix this
        result = D(0.1) + D(0.2)
        assert result == Decimal("0.30")
