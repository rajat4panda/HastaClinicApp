"""
Payment gateway adapter layer — P2-01.

Design intent
-------------
We deliberately decouple "talking to a gateway" from "running our business
logic" by routing every gateway call through a Protocol. This keeps two
properties true for the life of the codebase:

  1. Business code (services, tasks, webhook handlers) never imports
     the ``razorpay`` package directly. If we ever need to swap providers
     or run two in parallel (different branches, different countries),
     we add a new adapter class and leave the rest of the system alone.

  2. Unit tests can substitute a fake adapter without touching the network.
     The Razorpay SDK has its own wire-format quirks; we want to test our
     logic, not Razorpay's.

The adapter itself is intentionally thin. It does three jobs:

  * Create a Razorpay order (for a PaymentIntent we have already persisted).
  * Verify the HMAC-SHA256 signature that Razorpay returns on payment
    capture and on webhook deliveries.
  * Create a refund against a captured payment.

It explicitly does NOT:

  * Persist anything — callers hold the DB session, we hold the network.
  * Retry on failure — callers decide retry policy (Celery task vs
    interactive request have very different tolerances).
  * Transform gateway errors into HTTPExceptions — callers decide how to
    surface failures to the user.

Signature verification
----------------------
Razorpay uses two different HMAC schemes:

  * Checkout callback verify (order_id + "|" + payment_id, signed with KEY_SECRET)
  * Webhook verify           (raw request body,          signed with WEBHOOK_SECRET)

Both are HMAC-SHA256. ``verify_payment_signature`` handles the first;
``verify_webhook_signature`` handles the second. Do not confuse them —
using the wrong secret will silently reject legitimate traffic.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Protocol

import razorpay
from razorpay.errors import BadRequestError, ServerError, SignatureVerificationError

from app.core.config import settings

logger = logging.getLogger(__name__)


# ─── Public types ────────────────────────────────────────────────────────────

class GatewayOrder(dict):
    """Thin wrapper for clarity — keys: id, amount, currency, receipt, status."""


class GatewayRefund(dict):
    """Thin wrapper for clarity — keys: id, payment_id, amount, status."""


class PaymentGatewayAdapter(Protocol):
    """
    Interface every payment provider adapter must satisfy.

    amount is always in the adapter's major unit (rupees, dollars, etc) as
    a Decimal. The adapter is responsible for converting to minor units.
    """

    def create_order(
        self,
        amount: Decimal,
        currency: str,
        receipt: str,
        notes: dict[str, Any] | None = None,
    ) -> GatewayOrder: ...

    def verify_payment_signature(
        self,
        order_id: str,
        payment_id: str,
        signature: str,
    ) -> bool: ...

    def verify_webhook_signature(
        self,
        raw_body: bytes,
        signature: str,
    ) -> bool: ...

    def create_refund(
        self,
        payment_id: str,
        amount: Decimal | None = None,
        notes: dict[str, Any] | None = None,
    ) -> GatewayRefund: ...

    def fetch_payment(self, payment_id: str) -> dict[str, Any]: ...


# ─── Razorpay implementation ─────────────────────────────────────────────────

def _to_paise(amount: Decimal) -> int:
    """
    Convert rupees (Decimal) to paise (int).

    Razorpay rejects non-integer paise values. We quantize to 2 decimal
    places with HALF-UP rounding (standard financial rounding) before
    multiplying by 100. Using int() on a float here would introduce
    banker's-rounding surprises.
    """
    paise = (amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) * 100)
    return int(paise)


class RazorpayAdapter:
    """
    Live Razorpay client. Reads credentials from ``settings``.

    The ``webhook_secret`` parameter is optional because we do not need it
    to create orders or verify checkout callbacks — only to verify inbound
    webhooks. Production cutover will set ``RAZORPAY_WEBHOOK_SECRET`` in
    the environment once the webhook URL is registered at Razorpay.
    """

    def __init__(
        self,
        key_id: str | None = None,
        key_secret: str | None = None,
        webhook_secret: str | None = None,
    ) -> None:
        # Use explicit None checks — not `or` — so callers that pass an empty
        # string (e.g. tests constructing an unconfigured adapter) are not
        # silently promoted to the real env credentials.
        self.key_id     = key_id     if key_id     is not None else settings.RAZORPAY_KEY_ID
        self.key_secret = key_secret if key_secret is not None else settings.RAZORPAY_KEY_SECRET
        self.webhook_secret = (
            webhook_secret if webhook_secret is not None
            else getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "")
        )

        if not self.key_id or not self.key_secret:
            # We deliberately don't raise at construction time — tests may
            # want to construct adapters with empty credentials and inject
            # mocks. We raise at first use instead (see _client).
            self._client: razorpay.Client | None = None
        else:
            self._client = razorpay.Client(auth=(self.key_id, self.key_secret))

    # ─── Helpers ────────────────────────────────────────────────────────────

    def _require_client(self) -> razorpay.Client:
        if self._client is None:
            raise RuntimeError(
                "RazorpayAdapter is not configured: set RAZORPAY_KEY_ID and "
                "RAZORPAY_KEY_SECRET in the environment."
            )
        return self._client

    # ─── create_order ──────────────────────────────────────────────────────

    def create_order(
        self,
        amount: Decimal,
        currency: str,
        receipt: str,
        notes: dict[str, Any] | None = None,
    ) -> GatewayOrder:
        """
        Create a Razorpay Order. Returns a dict with at least 'id', 'amount'
        (paise, int), 'currency', 'receipt', 'status'.

        Raises RuntimeError on adapter misconfiguration.
        Raises razorpay.errors.BadRequestError / ServerError on gateway failure.
        """
        client = self._require_client()
        payload = {
            "amount":   _to_paise(amount),
            "currency": currency,
            "receipt":  receipt,
            # Razorpay rejects receipt > 40 chars with a cryptic error; we
            # truncate defensively so callers don't have to think about it.
            # (caller supplies <=40 in the receipt arg; we only truncate as
            # a last resort.)
            "notes":    notes or {},
            # payment_capture=1 → Razorpay auto-captures on successful
            # payment. We still listen for the webhook; this saves a
            # manual capture round-trip on the happy path.
            "payment_capture": 1,
        }
        if len(payload["receipt"]) > 40:
            payload["receipt"] = payload["receipt"][:40]

        try:
            order = client.order.create(data=payload)
        except (BadRequestError, ServerError) as exc:
            logger.error(
                "razorpay.order.create failed",
                extra={"receipt": receipt, "error": str(exc)},
            )
            raise

        logger.info(
            "razorpay.order.created",
            extra={
                "order_id": order["id"],
                "amount_paise": order["amount"],
                "receipt": receipt,
            },
        )
        return GatewayOrder(order)

    # ─── verify_payment_signature ──────────────────────────────────────────

    def verify_payment_signature(
        self,
        order_id: str,
        payment_id: str,
        signature: str,
    ) -> bool:
        """
        Verify the signature Razorpay returns on successful Checkout callback.

        Razorpay computes:
            signature = HMAC-SHA256(key = KEY_SECRET,
                                    msg = f"{order_id}|{payment_id}")

        Returns True on match, False on mismatch. Never raises for bad input
        — a failed verification must be observable (returns False) so the
        caller can decide whether to log it as fraud signal or transient
        error.
        """
        if not (order_id and payment_id and signature and self.key_secret):
            return False

        expected = hmac.new(
            key=self.key_secret.encode("utf-8"),
            msg=f"{order_id}|{payment_id}".encode("utf-8"),
            digestmod=hashlib.sha256,
        ).hexdigest()

        # Constant-time compare to prevent timing attacks.
        return hmac.compare_digest(expected, signature)

    # ─── verify_webhook_signature ──────────────────────────────────────────

    def verify_webhook_signature(
        self,
        raw_body: bytes,
        signature: str,
    ) -> bool:
        """
        Verify an inbound Razorpay webhook. Different secret from checkout.

            signature = HMAC-SHA256(key = WEBHOOK_SECRET, msg = raw_body)

        MUST be called with the raw request body (bytes), NOT a re-serialized
        dict — Razorpay signs the exact bytes they sent, whitespace included.
        """
        if not (raw_body and signature and self.webhook_secret):
            return False

        expected = hmac.new(
            key=self.webhook_secret.encode("utf-8"),
            msg=raw_body,
            digestmod=hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    # ─── create_refund ─────────────────────────────────────────────────────

    def create_refund(
        self,
        payment_id: str,
        amount: Decimal | None = None,
        notes: dict[str, Any] | None = None,
    ) -> GatewayRefund:
        """
        Create a refund against a captured payment.

        amount=None  → full refund of the original capture.
        amount=X     → partial refund of X rupees.
        """
        client = self._require_client()
        payload: dict[str, Any] = {"notes": notes or {}}
        if amount is not None:
            payload["amount"] = _to_paise(amount)

        try:
            refund = client.payment.refund(payment_id, payload)
        except (BadRequestError, ServerError) as exc:
            logger.error(
                "razorpay.payment.refund failed",
                extra={"payment_id": payment_id, "error": str(exc)},
            )
            raise

        logger.info(
            "razorpay.refund.created",
            extra={
                "refund_id":  refund.get("id"),
                "payment_id": payment_id,
                "amount_paise": refund.get("amount"),
            },
        )
        return GatewayRefund(refund)

    # ─── fetch_payment ─────────────────────────────────────────────────────

    def fetch_payment(self, payment_id: str) -> dict[str, Any]:
        """
        Pull a payment record from Razorpay. Useful as a reconciliation /
        fallback path when a webhook is missed or arrives out of order.
        """
        client = self._require_client()
        try:
            return dict(client.payment.fetch(payment_id))
        except (BadRequestError, ServerError) as exc:
            logger.error(
                "razorpay.payment.fetch failed",
                extra={"payment_id": payment_id, "error": str(exc)},
            )
            raise


# ─── Module-level default instance ───────────────────────────────────────────

# Callers that don't need to customize can import this directly.
# Tests should construct their own RazorpayAdapter or inject a fake.
default_adapter: PaymentGatewayAdapter = RazorpayAdapter()


__all__ = [
    "PaymentGatewayAdapter",
    "RazorpayAdapter",
    "GatewayOrder",
    "GatewayRefund",
    "default_adapter",
    "SignatureVerificationError",  # re-export for callers that catch it
]
