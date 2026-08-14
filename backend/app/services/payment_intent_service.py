"""
PaymentIntent service — P2-01 / P2-02.

Owns the lifecycle of a PaymentIntent and the handshake with the gateway
adapter. Persistence lives here; adapter calls live here; state transition
validation lives here. Callers (booking endpoint, invoice checkout endpoint,
webhook handler) invoke service methods — they do not touch the ORM or the
adapter directly.

All mutations pass through _transition, which enforces the VALID_TRANSITIONS
graph defined on the PaymentIntent model. An invalid transition raises
ValueError — the webhook handler catches these and logs them as anomalies.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.payment_intent import (
    VALID_TRANSITIONS,
    PaymentGatewayProvider,
    PaymentIntent,
    PaymentIntentPurpose,
    PaymentIntentStatus,
)
from app.events import EventName, publish_event           # S14
from app.integrations.payment_gateway import (
    PaymentGatewayAdapter,
    default_adapter,
)

logger = logging.getLogger(__name__)


class PaymentIntentError(Exception):
    """Base class for service-layer errors."""


class InvalidTransitionError(PaymentIntentError):
    """Attempted transition is not permitted by VALID_TRANSITIONS."""


class PaymentIntentService:
    def __init__(
        self,
        db: AsyncSession,
        adapter: PaymentGatewayAdapter | None = None,
    ) -> None:
        self.db = db
        self.adapter = adapter or default_adapter

    # ── Create ──────────────────────────────────────────────────────────────

    async def create_for_appointment_deposit(
        self,
        *,
        branch_id: UUID,
        appointment_id: UUID,
        customer_id: UUID | None,
        patient_id: UUID | None,
        amount: Decimal,
        receipt: str,
        idempotency_key: str | None = None,
    ) -> PaymentIntent:
        """
        Create (or return existing for same idempotency_key) a PaymentIntent
        for a deposit on a pending appointment, and create a Razorpay order
        for it. Returns the persisted intent with gateway_order_id set.

        The appointment MUST already exist in BOOKED state with
        deposit_paid=False. Caller is responsible for those preconditions.
        """
        if idempotency_key:
            existing = await self._find_by_idempotency_key(idempotency_key)
            if existing is not None:
                return existing

        intent = PaymentIntent(
            branch_id=branch_id,
            purpose=PaymentIntentPurpose.APPOINTMENT_DEPOSIT,
            appointment_id=appointment_id,
            customer_id=customer_id,
            patient_id=patient_id,
            amount=amount,
            amount_paise=int(
                (amount * Decimal("100")).quantize(Decimal("1"))
            ),
            currency="INR",
            gateway=PaymentGatewayProvider.RAZORPAY,
            receipt=receipt,
            status=PaymentIntentStatus.PENDING,
            idempotency_key=idempotency_key,
        )
        self.db.add(intent)
        await self.db.flush()

        # Create gateway order — if this fails, the INSERT above is rolled
        # back when the transaction aborts at the caller.
        order = self.adapter.create_order(
            amount=amount,
            currency="INR",
            receipt=receipt,
            notes={
                "intent_id":       str(intent.id),
                "purpose":         intent.purpose.value,
                "appointment_id":  str(appointment_id),
                "branch_id":       str(branch_id),
            },
        )
        intent.gateway_order_id = order["id"]
        intent.gateway_metadata = {"order": dict(order)}

        await self.db.flush()
        return intent

    async def create_for_invoice_checkout(
        self,
        *,
        branch_id: UUID,
        invoice_id: UUID,
        customer_id: UUID | None,
        patient_id: UUID | None,
        amount: Decimal,
        receipt: str,
        idempotency_key: str | None = None,
    ) -> PaymentIntent:
        """Sister constructor for invoice checkout (same mechanics)."""
        if idempotency_key:
            existing = await self._find_by_idempotency_key(idempotency_key)
            if existing is not None:
                return existing

        intent = PaymentIntent(
            branch_id=branch_id,
            purpose=PaymentIntentPurpose.INVOICE_CHECKOUT,
            invoice_id=invoice_id,
            customer_id=customer_id,
            patient_id=patient_id,
            amount=amount,
            amount_paise=int(
                (amount * Decimal("100")).quantize(Decimal("1"))
            ),
            currency="INR",
            gateway=PaymentGatewayProvider.RAZORPAY,
            receipt=receipt,
            status=PaymentIntentStatus.PENDING,
            idempotency_key=idempotency_key,
        )
        self.db.add(intent)
        await self.db.flush()

        order = self.adapter.create_order(
            amount=amount,
            currency="INR",
            receipt=receipt,
            notes={
                "intent_id":  str(intent.id),
                "purpose":    intent.purpose.value,
                "invoice_id": str(invoice_id),
                "branch_id":  str(branch_id),
            },
        )
        intent.gateway_order_id = order["id"]
        intent.gateway_metadata = {"order": dict(order)}

        await self.db.flush()
        return intent

    # ── S8: Quote payment intents ───────────────────────────────────────────

    async def create_for_quote(
        self,
        *,
        branch_id: UUID,
        quote_id: UUID,
        customer_id: UUID | None,
        patient_id: UUID | None,
        amount: Decimal,
        purpose: PaymentIntentPurpose,    # QUOTE_DEPOSIT | QUOTE_FULL
        receipt: str,
        idempotency_key: str | None = None,
        # EMI snapshot — captured at order time so the receipt has it
        # even if the customer changes their mind mid-checkout.
        is_emi: bool = False,
        emi_tenure_months: int | None = None,
        emi_monthly_amount: Decimal | None = None,
        emi_provider_plan_id: str | None = None,
    ) -> PaymentIntent:
        """
        Create a PaymentIntent for a quote payment (deposit or full),
        with optional EMI metadata captured at order time.

        Purpose must be QUOTE_DEPOSIT or QUOTE_FULL — caller decides
        based on the customer's choice on the accept page.

        Idempotent by idempotency_key. The customer can tap "Pay" twice
        in rapid succession and the same order gets returned both times.
        """
        if purpose not in (
            PaymentIntentPurpose.QUOTE_DEPOSIT,
            PaymentIntentPurpose.QUOTE_FULL,
        ):
            raise PaymentIntentError(
                f"Invalid purpose for quote payment: {purpose}",
            )

        if idempotency_key:
            existing = await self._find_by_idempotency_key(idempotency_key)
            if existing is not None:
                return existing

        intent = PaymentIntent(
            branch_id            = branch_id,
            purpose              = purpose,
            quote_id             = quote_id,
            customer_id          = customer_id,
            patient_id           = patient_id,
            amount               = amount,
            amount_paise         = int(
                (amount * Decimal("100")).quantize(Decimal("1"))
            ),
            currency             = "INR",
            gateway              = PaymentGatewayProvider.RAZORPAY,
            receipt              = receipt,
            status               = PaymentIntentStatus.PENDING,
            idempotency_key      = idempotency_key,
            is_emi               = is_emi,
            emi_tenure_months    = emi_tenure_months,
            emi_monthly_amount   = emi_monthly_amount,
            emi_provider_plan_id = emi_provider_plan_id,
        )
        self.db.add(intent)
        await self.db.flush()

        order = self.adapter.create_order(
            amount=amount,
            currency="INR",
            receipt=receipt,
            notes={
                "intent_id":  str(intent.id),
                "purpose":    intent.purpose.value,
                "quote_id":   str(quote_id),
                "branch_id":  str(branch_id),
                # Razorpay Checkout reads "method": "emi" from notes
                # for analytics; the real payment-method gating happens
                # in the Checkout config bag itself.
                "is_emi":     "1" if is_emi else "0",
            },
        )
        intent.gateway_order_id = order["id"]
        intent.gateway_metadata = {"order": dict(order)}

        await self.db.flush()
        return intent

    async def create_for_membership(
        self,
        *,
        branch_id: UUID,
        subscription_id: UUID,
        patient_id: UUID,
        amount: Decimal,
        receipt: str,
        idempotency_key: str | None = None,
    ) -> PaymentIntent:
        """
        Create a PaymentIntent for a membership subscription payment
        (S9-07). One-shot annual/quarterly upfront — no recurring
        mandate. The membership webhook handler flips the subscription
        PENDING → ACTIVE on capture.

        Note: subscription_id is recorded only in gateway_metadata.notes
        rather than a dedicated column. PaymentIntent already tracks
        quote_id/invoice_id/appointment_id; we keep memberships out of
        the column proliferation by tunnelling the link through notes
        and looking it up on the webhook side.
        """
        if idempotency_key:
            existing = await self._find_by_idempotency_key(idempotency_key)
            if existing is not None:
                return existing

        intent = PaymentIntent(
            branch_id    = branch_id,
            purpose      = PaymentIntentPurpose.MEMBERSHIP_SUBSCRIPTION,
            patient_id   = patient_id,
            amount       = amount,
            amount_paise = int(
                (amount * Decimal("100")).quantize(Decimal("1"))
            ),
            currency     = "INR",
            gateway      = PaymentGatewayProvider.RAZORPAY,
            receipt      = receipt,
            status       = PaymentIntentStatus.PENDING,
            idempotency_key = idempotency_key,
        )
        self.db.add(intent)
        await self.db.flush()

        order = self.adapter.create_order(
            amount=amount,
            currency="INR",
            receipt=receipt,
            notes={
                "intent_id":       str(intent.id),
                "purpose":         intent.purpose.value,
                "subscription_id": str(subscription_id),
                "branch_id":       str(branch_id),
            },
        )
        intent.gateway_order_id = order["id"]
        intent.gateway_metadata = {
            "order": dict(order),
            "subscription_id": str(subscription_id),
        }

        await self.db.flush()
        return intent

    # ── Transitions ─────────────────────────────────────────────────────────

    async def mark_captured(
        self,
        intent: PaymentIntent,
        *,
        gateway_payment_id: str,
        gateway_signature: str | None,
        gateway_metadata: dict[str, Any] | None = None,
    ) -> PaymentIntent:
        """
        Move PENDING → CAPTURED. Called by the webhook handler after signature
        verification succeeds.
        """
        self._require_transition(intent, PaymentIntentStatus.CAPTURED)
        intent.status = PaymentIntentStatus.CAPTURED
        intent.captured_at = datetime.now(timezone.utc)
        intent.gateway_payment_id = gateway_payment_id
        if gateway_signature:
            intent.gateway_signature = gateway_signature
        if gateway_metadata:
            intent.gateway_metadata = {
                **(intent.gateway_metadata or {}),
                "capture": gateway_metadata,
            }
        await self.db.flush()
        logger.info(
            "payment_intent.captured",
            extra={"intent_id": str(intent.id),
                   "gateway_payment_id": gateway_payment_id},
        )
        return intent

    async def mark_failed(
        self,
        intent: PaymentIntent,
        *,
        failure_code: str | None,
        failure_reason: str | None,
        gateway_metadata: dict[str, Any] | None = None,
    ) -> PaymentIntent:
        """Move PENDING → FAILED."""
        self._require_transition(intent, PaymentIntentStatus.FAILED)
        intent.status = PaymentIntentStatus.FAILED
        intent.failed_at = datetime.now(timezone.utc)
        intent.failure_code = failure_code
        intent.failure_reason = failure_reason
        if gateway_metadata:
            intent.gateway_metadata = {
                **(intent.gateway_metadata or {}),
                "failure": gateway_metadata,
            }
        await self.db.flush()
        logger.info(
            "payment_intent.failed",
            extra={"intent_id": str(intent.id),
                   "failure_code": failure_code},
        )
        return intent

    async def mark_refunded(
        self,
        intent: PaymentIntent,
        *,
        gateway_metadata: dict[str, Any] | None = None,
    ) -> PaymentIntent:
        """Move CAPTURED → REFUNDED."""
        self._require_transition(intent, PaymentIntentStatus.REFUNDED)
        intent.status = PaymentIntentStatus.REFUNDED
        if gateway_metadata:
            intent.gateway_metadata = {
                **(intent.gateway_metadata or {}),
                "refund": gateway_metadata,
            }
        await self.db.flush()
        logger.info(
            "payment_intent.refunded",
            extra={"intent_id": str(intent.id)},
        )

        # S14 — Publish INVOICE_REFUNDED so the staff-incentive engine can
        # reverse any accrued commission. We only publish when the intent
        # was tied to an invoice — refunds on standalone deposits, gift
        # card purchases, etc. do not generate INVOICE_REFUNDED events.
        if intent.invoice_id is not None:
            await publish_event(
                self.db,
                EventName.INVOICE_REFUNDED,
                branch_id   = intent.branch_id,
                entity_id   = intent.invoice_id,
                entity_type = "Invoice",
                payload     = {
                    "invoice_id":        str(intent.invoice_id),
                    "patient_id":        str(intent.patient_id) if intent.patient_id else None,
                    "branch_id":         str(intent.branch_id)  if intent.branch_id  else None,
                    "payment_intent_id": str(intent.id),
                    "refunded_at_iso":   datetime.now(timezone.utc).isoformat(),
                },
            )

        return intent

    # ── Lookups ─────────────────────────────────────────────────────────────

    async def get_by_gateway_order_id(
        self,
        gateway_order_id: str,
    ) -> PaymentIntent | None:
        result = await self.db.execute(
            select(PaymentIntent).where(
                PaymentIntent.gateway_order_id == gateway_order_id
            )
        )
        return result.scalars().first()

    async def get_by_gateway_payment_id(
        self,
        gateway_payment_id: str,
    ) -> PaymentIntent | None:
        result = await self.db.execute(
            select(PaymentIntent).where(
                PaymentIntent.gateway_payment_id == gateway_payment_id
            )
        )
        return result.scalars().first()

    # ── Internals ───────────────────────────────────────────────────────────

    async def _find_by_idempotency_key(
        self, idempotency_key: str,
    ) -> PaymentIntent | None:
        result = await self.db.execute(
            select(PaymentIntent).where(
                PaymentIntent.idempotency_key == idempotency_key
            )
        )
        return result.scalars().first()

    @staticmethod
    def _require_transition(
        intent: PaymentIntent,
        target: PaymentIntentStatus,
    ) -> None:
        allowed = VALID_TRANSITIONS[intent.status]
        if target not in allowed:
            raise InvalidTransitionError(
                f"PaymentIntent {intent.id}: cannot transition "
                f"{intent.status.value} → {target.value} "
                f"(allowed: {sorted(s.value for s in allowed) or 'none — terminal'})"
            )
