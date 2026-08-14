"""Unit tests for the Razorpay adapter — P2-01.

Scope: signature verification (checkout + webhook), paise conversion,
order creation roundtrip against a mocked client, refund creation, and
misconfiguration handling. No network calls are made.
"""
from __future__ import annotations

import hashlib
import hmac
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from app.integrations.payment_gateway import (
    RazorpayAdapter,
    _to_paise,
)


# ─── _to_paise ───────────────────────────────────────────────────────────────

class TestToPaise:
    def test_whole_rupees(self):
        assert _to_paise(Decimal("100")) == 10000

    def test_paise_precision(self):
        assert _to_paise(Decimal("123.45")) == 12345

    def test_rounds_half_up(self):
        # ₹1.005 → 100.5 paise → rounds to 101 paise (HALF_UP)
        assert _to_paise(Decimal("1.005")) == 101

    def test_rounds_down_when_below_half(self):
        # ₹1.004 → 100.4 paise → rounds to 100 paise
        assert _to_paise(Decimal("1.004")) == 100

    def test_rejects_no_float_precision_loss(self):
        # Decimal("0.1") + Decimal("0.2") == Decimal("0.3") exactly.
        # Float math would give 0.30000000000000004.
        amt = Decimal("0.1") + Decimal("0.2")
        assert _to_paise(amt) == 30


# ─── verify_payment_signature (checkout callback) ────────────────────────────

class TestVerifyPaymentSignature:
    """Checkout callback: HMAC(KEY_SECRET, order_id + '|' + payment_id)."""

    KEY_SECRET = "test_key_secret_abc123"

    def _make_signature(self, order_id: str, payment_id: str) -> str:
        return hmac.new(
            key=self.KEY_SECRET.encode(),
            msg=f"{order_id}|{payment_id}".encode(),
            digestmod=hashlib.sha256,
        ).hexdigest()

    def test_valid_signature_accepted(self):
        adapter = RazorpayAdapter(key_id="rzp_test_x", key_secret=self.KEY_SECRET)
        sig = self._make_signature("order_123", "pay_456")
        assert adapter.verify_payment_signature("order_123", "pay_456", sig) is True

    def test_tampered_signature_rejected(self):
        adapter = RazorpayAdapter(key_id="rzp_test_x", key_secret=self.KEY_SECRET)
        sig = self._make_signature("order_123", "pay_456")
        # Flip one character
        bad_sig = ("a" if sig[0] != "a" else "b") + sig[1:]
        assert adapter.verify_payment_signature("order_123", "pay_456", bad_sig) is False

    def test_wrong_order_id_rejected(self):
        adapter = RazorpayAdapter(key_id="rzp_test_x", key_secret=self.KEY_SECRET)
        sig = self._make_signature("order_123", "pay_456")
        # Right signature, wrong order — must fail
        assert adapter.verify_payment_signature("order_999", "pay_456", sig) is False

    def test_wrong_payment_id_rejected(self):
        adapter = RazorpayAdapter(key_id="rzp_test_x", key_secret=self.KEY_SECRET)
        sig = self._make_signature("order_123", "pay_456")
        assert adapter.verify_payment_signature("order_123", "pay_999", sig) is False

    def test_empty_inputs_rejected(self):
        adapter = RazorpayAdapter(key_id="rzp_test_x", key_secret=self.KEY_SECRET)
        assert adapter.verify_payment_signature("", "pay_456", "sig") is False
        assert adapter.verify_payment_signature("order_123", "", "sig") is False
        assert adapter.verify_payment_signature("order_123", "pay_456", "") is False

    def test_empty_secret_rejected(self):
        adapter = RazorpayAdapter(key_id="rzp_test_x", key_secret="")
        sig = self._make_signature("order_123", "pay_456")
        assert adapter.verify_payment_signature("order_123", "pay_456", sig) is False

    def test_uses_constant_time_compare(self):
        """
        Not a strict timing test (unreliable in CI). We just verify the
        adapter delegates to hmac.compare_digest, which is the Python
        stdlib's constant-time helper.
        """
        adapter = RazorpayAdapter(key_id="rzp_test_x", key_secret=self.KEY_SECRET)
        sig = self._make_signature("order_123", "pay_456")
        with patch(
            "app.integrations.payment_gateway.hmac.compare_digest",
            wraps=hmac.compare_digest,
        ) as spy:
            adapter.verify_payment_signature("order_123", "pay_456", sig)
            assert spy.called


# ─── verify_webhook_signature (webhook) ──────────────────────────────────────

class TestVerifyWebhookSignature:
    """Webhook: HMAC(WEBHOOK_SECRET, raw_body)."""

    WEBHOOK_SECRET = "whsec_test_xyz"

    def _sign(self, body: bytes) -> str:
        return hmac.new(
            key=self.WEBHOOK_SECRET.encode(),
            msg=body,
            digestmod=hashlib.sha256,
        ).hexdigest()

    def test_valid_webhook_signature_accepted(self):
        adapter = RazorpayAdapter(
            key_id="rzp_test_x", key_secret="k",
            webhook_secret=self.WEBHOOK_SECRET,
        )
        body = b'{"event":"payment.captured"}'
        assert adapter.verify_webhook_signature(body, self._sign(body)) is True

    def test_byte_level_tamper_rejected(self):
        """
        Reserializing payload changes whitespace even if semantics match.
        Razorpay signs EXACT BYTES. Verify that byte-equivalent-but-different
        content fails.
        """
        adapter = RazorpayAdapter(
            key_id="rzp_test_x", key_secret="k",
            webhook_secret=self.WEBHOOK_SECRET,
        )
        body      = b'{"event":"payment.captured"}'
        tampered  = b'{"event": "payment.captured"}'  # extra space
        sig = self._sign(body)
        assert adapter.verify_webhook_signature(tampered, sig) is False

    def test_empty_secret_rejected(self):
        adapter = RazorpayAdapter(
            key_id="rzp_test_x", key_secret="k", webhook_secret="",
        )
        body = b"{}"
        assert adapter.verify_webhook_signature(body, "any_sig") is False

    def test_empty_body_rejected(self):
        adapter = RazorpayAdapter(
            key_id="rzp_test_x", key_secret="k",
            webhook_secret=self.WEBHOOK_SECRET,
        )
        assert adapter.verify_webhook_signature(b"", "sig") is False


# ─── create_order ────────────────────────────────────────────────────────────

class TestCreateOrder:
    def test_order_payload_uses_paise(self):
        fake_client = MagicMock()
        fake_client.order.create.return_value = {
            "id":       "order_test_abc",
            "amount":   50000,
            "currency": "INR",
            "receipt":  "appt_123_deposit",
            "status":   "created",
        }
        adapter = RazorpayAdapter(key_id="rzp_test_x", key_secret="secret")
        adapter._client = fake_client  # inject

        result = adapter.create_order(
            amount=Decimal("500.00"),
            currency="INR",
            receipt="appt_123_deposit",
        )

        assert result["id"] == "order_test_abc"
        kwargs = fake_client.order.create.call_args.kwargs
        payload = kwargs["data"]
        assert payload["amount"] == 50000
        assert payload["currency"] == "INR"
        assert payload["receipt"] == "appt_123_deposit"
        assert payload["payment_capture"] == 1

    def test_order_receipt_truncated_to_40(self):
        fake_client = MagicMock()
        fake_client.order.create.return_value = {
            "id": "order_x", "amount": 10000, "currency": "INR",
            "receipt": "x", "status": "created",
        }
        adapter = RazorpayAdapter(key_id="rzp_test_x", key_secret="secret")
        adapter._client = fake_client

        long_receipt = "r" * 80
        adapter.create_order(
            amount=Decimal("100"), currency="INR", receipt=long_receipt,
        )

        sent_receipt = fake_client.order.create.call_args.kwargs["data"]["receipt"]
        assert len(sent_receipt) == 40

    def test_order_notes_passed_through(self):
        fake_client = MagicMock()
        fake_client.order.create.return_value = {
            "id": "order_x", "amount": 10000, "currency": "INR",
            "receipt": "r", "status": "created",
        }
        adapter = RazorpayAdapter(key_id="rzp_test_x", key_secret="secret")
        adapter._client = fake_client

        adapter.create_order(
            amount=Decimal("100"), currency="INR", receipt="r",
            notes={"intent_id": "uuid-1", "purpose": "APPOINTMENT_DEPOSIT"},
        )

        sent_notes = fake_client.order.create.call_args.kwargs["data"]["notes"]
        assert sent_notes["intent_id"] == "uuid-1"
        assert sent_notes["purpose"] == "APPOINTMENT_DEPOSIT"

    def test_unconfigured_adapter_raises(self):
        adapter = RazorpayAdapter(key_id="", key_secret="")
        with pytest.raises(RuntimeError, match="not configured"):
            adapter.create_order(
                amount=Decimal("100"), currency="INR", receipt="r",
            )


# ─── create_refund ───────────────────────────────────────────────────────────

class TestCreateRefund:
    def test_full_refund_omits_amount(self):
        fake_client = MagicMock()
        fake_client.payment.refund.return_value = {
            "id": "rfnd_1", "payment_id": "pay_1", "amount": 10000,
            "status": "processed",
        }
        adapter = RazorpayAdapter(key_id="rzp_test_x", key_secret="secret")
        adapter._client = fake_client

        adapter.create_refund(payment_id="pay_1")

        args = fake_client.payment.refund.call_args.args
        assert args[0] == "pay_1"
        payload = args[1]
        # No 'amount' in payload → full refund to Razorpay
        assert "amount" not in payload

    def test_partial_refund_includes_paise(self):
        fake_client = MagicMock()
        fake_client.payment.refund.return_value = {
            "id": "rfnd_1", "payment_id": "pay_1", "amount": 2500,
            "status": "processed",
        }
        adapter = RazorpayAdapter(key_id="rzp_test_x", key_secret="secret")
        adapter._client = fake_client

        adapter.create_refund(payment_id="pay_1", amount=Decimal("25.00"))

        payload = fake_client.payment.refund.call_args.args[1]
        assert payload["amount"] == 2500
