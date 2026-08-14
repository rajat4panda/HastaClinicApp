"""Unit tests for PaymentIntentService state machine — P2-02.

Covers:
  * Valid transitions: PENDING → CAPTURED → REFUNDED
  * Valid transition: PENDING → FAILED
  * Invalid transitions raise InvalidTransitionError
  * Terminal states (FAILED, REFUNDED) cannot transition further
  * Side effects (captured_at, failed_at, gateway_payment_id) are set
"""
from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.db.models.payment_intent import (
    PaymentIntent,
    PaymentIntentPurpose,
    PaymentIntentStatus,
    PaymentGatewayProvider,
)
from app.services.payment_intent_service import (
    InvalidTransitionError,
    PaymentIntentService,
)


def make_intent(status: PaymentIntentStatus = PaymentIntentStatus.PENDING) -> PaymentIntent:
    intent = PaymentIntent()
    intent.id            = "00000000-0000-0000-0000-000000000001"
    intent.status        = status
    intent.purpose       = PaymentIntentPurpose.APPOINTMENT_DEPOSIT
    intent.gateway       = PaymentGatewayProvider.RAZORPAY
    intent.gateway_metadata = None
    return intent


@pytest.fixture
def service() -> PaymentIntentService:
    db = AsyncMock()
    svc = PaymentIntentService(db=db, adapter=MagicMock())
    return svc


# ─── Valid transitions ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pending_to_captured_sets_fields(service):
    intent = make_intent(PaymentIntentStatus.PENDING)
    await service.mark_captured(
        intent,
        gateway_payment_id="pay_abc123",
        gateway_signature="sig_xyz",
        gateway_metadata={"method": "upi"},
    )
    assert intent.status == PaymentIntentStatus.CAPTURED
    assert intent.gateway_payment_id == "pay_abc123"
    assert intent.gateway_signature == "sig_xyz"
    assert intent.captured_at is not None
    assert isinstance(intent.captured_at, datetime)
    assert intent.gateway_metadata["capture"] == {"method": "upi"}


@pytest.mark.asyncio
async def test_pending_to_failed_sets_fields(service):
    intent = make_intent(PaymentIntentStatus.PENDING)
    await service.mark_failed(
        intent,
        failure_code="BAD_REQUEST_ERROR",
        failure_reason="Payment failed due to insufficient balance",
        gateway_metadata={"acquirer": "test"},
    )
    assert intent.status == PaymentIntentStatus.FAILED
    assert intent.failure_code == "BAD_REQUEST_ERROR"
    assert intent.failure_reason == "Payment failed due to insufficient balance"
    assert intent.failed_at is not None


@pytest.mark.asyncio
async def test_captured_to_refunded_allowed(service):
    intent = make_intent(PaymentIntentStatus.CAPTURED)
    await service.mark_refunded(intent, gateway_metadata={"refund_id": "rfnd_1"})
    assert intent.status == PaymentIntentStatus.REFUNDED
    assert intent.gateway_metadata["refund"] == {"refund_id": "rfnd_1"}


# ─── Invalid transitions ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_failed_cannot_transition_further(service):
    intent = make_intent(PaymentIntentStatus.FAILED)
    with pytest.raises(InvalidTransitionError):
        await service.mark_captured(
            intent, gateway_payment_id="pay_1", gateway_signature=None,
        )
    with pytest.raises(InvalidTransitionError):
        await service.mark_refunded(intent)


@pytest.mark.asyncio
async def test_refunded_is_terminal(service):
    intent = make_intent(PaymentIntentStatus.REFUNDED)
    with pytest.raises(InvalidTransitionError):
        await service.mark_captured(
            intent, gateway_payment_id="pay_1", gateway_signature=None,
        )
    with pytest.raises(InvalidTransitionError):
        await service.mark_failed(
            intent, failure_code=None, failure_reason=None,
        )


@pytest.mark.asyncio
async def test_pending_cannot_go_directly_to_refunded(service):
    """A refund must be preceded by a capture — no skipping."""
    intent = make_intent(PaymentIntentStatus.PENDING)
    with pytest.raises(InvalidTransitionError):
        await service.mark_refunded(intent)


@pytest.mark.asyncio
async def test_captured_cannot_go_back_to_pending_or_failed(service):
    intent = make_intent(PaymentIntentStatus.CAPTURED)
    with pytest.raises(InvalidTransitionError):
        await service.mark_failed(
            intent, failure_code="X", failure_reason="Y",
        )
