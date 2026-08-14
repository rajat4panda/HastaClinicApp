"""Unit tests for ``app.automation.no_show_fee.handle_no_show`` (P5-03).

The handler has three responsibilities. Each is tested independently:

1. **Bad input is logged and skipped** — missing or malformed
   appointment_id should not raise (would kill the dispatcher).
2. **Refund task is enqueued only when refund_status is PENDING** —
   the handler must not enqueue a refund for NOT_REQUIRED rows
   (no deposit captured, or 100% forfeit).
3. **Rebook message is always enqueued** — independent of money.
   The PRD's no-show recovery loop runs regardless of deposit.
"""
from __future__ import annotations

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from app.automation.no_show_fee import handle_no_show, register
from app.db.models.appointment_deposit_forfeiture import (
    ForfeiturePolicySource,
    ForfeitureRefundStatus,
)
from app.events.types import EventName
from app.services.no_show_fee_service import NoShowDecision


# ── Helpers ─────────────────────────────────────────────────────────────────

def _envelope(appointment_id: str | None = None) -> dict:
    return {
        "event_id":    str(uuid4()),
        "event_name":  EventName.APPOINTMENT_NO_SHOW.value,
        "branch_id":   str(uuid4()),
        "entity_id":   appointment_id or str(uuid4()),
        "entity_type": "Appointment",
        "payload": {
            "appointment_id": appointment_id or str(uuid4()),
            "patient_id":     str(uuid4()),
            "branch_id":      str(uuid4()),
        },
    }


def _decision(
    *,
    is_new: bool = True,
    deposit_paid: bool = True,
    forfeited: Decimal = Decimal("250.00"),
    refundable: Decimal = Decimal("250.00"),
    refund_status: ForfeitureRefundStatus = ForfeitureRefundStatus.PENDING,
) -> NoShowDecision:
    return NoShowDecision(
        forfeiture_id       = uuid4(),
        is_new              = is_new,
        deposit_paid        = deposit_paid,
        deposit_amount      = forfeited + refundable,
        forfeited_amount    = forfeited,
        refundable_amount   = refundable,
        forfeit_pct_applied = Decimal("50.00"),
        policy_source       = ForfeiturePolicySource.BUILTIN,
        refund_status       = refund_status,
        payment_intent_id   = uuid4() if deposit_paid else None,
    )


# ── 1. Bad input handling ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_handle_no_show_skips_envelope_without_appointment_id():
    envelope = {"event_name": "appointment.no_show", "payload": {}}
    factory  = MagicMock()
    # Should NOT raise; should NOT call the service.
    with patch("app.automation.no_show_fee._create_forfeiture") as create_mock:
        await handle_no_show(envelope, factory)
        create_mock.assert_not_called()


@pytest.mark.asyncio
async def test_handle_no_show_skips_malformed_appointment_id():
    envelope = {
        "event_name": "appointment.no_show",
        "payload":    {"appointment_id": "not-a-uuid"},
    }
    factory = MagicMock()
    with patch("app.automation.no_show_fee._create_forfeiture") as create_mock:
        await handle_no_show(envelope, factory)
        create_mock.assert_not_called()


# ── 2. Refund-enqueue branching ────────────────────────────────────────────

@pytest.mark.asyncio
async def test_refund_task_enqueued_for_pending_status():
    """Pending refund (deposit captured + refundable > 0) → task enqueued."""
    decision = _decision(refund_status=ForfeitureRefundStatus.PENDING)

    with patch(
        "app.automation.no_show_fee._create_forfeiture",
        new=AsyncMock(return_value=decision),
    ), patch(
        "app.automation.no_show_fee._enqueue_refund_task"
    ) as refund_mock, patch(
        "app.automation.no_show_fee._enqueue_rebook_message"
    ) as rebook_mock:
        await handle_no_show(_envelope(), MagicMock())

    refund_mock.assert_called_once()
    rebook_mock.assert_called_once()


@pytest.mark.asyncio
async def test_refund_task_NOT_enqueued_when_no_deposit():
    """No deposit captured → refund_status NOT_REQUIRED → no refund task."""
    decision = _decision(
        deposit_paid  = False,
        forfeited     = Decimal("0.00"),
        refundable    = Decimal("0.00"),
        refund_status = ForfeitureRefundStatus.NOT_REQUIRED,
    )

    with patch(
        "app.automation.no_show_fee._create_forfeiture",
        new=AsyncMock(return_value=decision),
    ), patch(
        "app.automation.no_show_fee._enqueue_refund_task"
    ) as refund_mock, patch(
        "app.automation.no_show_fee._enqueue_rebook_message"
    ) as rebook_mock:
        await handle_no_show(_envelope(), MagicMock())

    refund_mock.assert_not_called()
    # But rebook still fires — the no-show recovery loop is independent of money.
    rebook_mock.assert_called_once()


@pytest.mark.asyncio
async def test_refund_task_NOT_enqueued_for_full_forfeit():
    """100% forfeit policy → refundable=0 → status NOT_REQUIRED → no refund."""
    decision = _decision(
        deposit_paid  = True,
        forfeited     = Decimal("500.00"),
        refundable    = Decimal("0.00"),
        refund_status = ForfeitureRefundStatus.NOT_REQUIRED,
    )

    with patch(
        "app.automation.no_show_fee._create_forfeiture",
        new=AsyncMock(return_value=decision),
    ), patch(
        "app.automation.no_show_fee._enqueue_refund_task"
    ) as refund_mock, patch(
        "app.automation.no_show_fee._enqueue_rebook_message"
    ) as rebook_mock:
        await handle_no_show(_envelope(), MagicMock())

    refund_mock.assert_not_called()
    rebook_mock.assert_called_once()


# ── 3. Rebook message — always sent ────────────────────────────────────────

@pytest.mark.asyncio
async def test_rebook_message_sent_even_when_forfeiture_idempotent():
    """Idempotent return (is_new=False) — handler still notifies the patient."""
    decision = _decision(is_new=False)

    with patch(
        "app.automation.no_show_fee._create_forfeiture",
        new=AsyncMock(return_value=decision),
    ), patch(
        "app.automation.no_show_fee._enqueue_refund_task"
    ) as refund_mock, patch(
        "app.automation.no_show_fee._enqueue_rebook_message"
    ) as rebook_mock:
        await handle_no_show(_envelope(), MagicMock())

    # Both still called even on idempotent path. Reason: the first
    # processing may have crashed before its rebook send. Re-firing
    # the message is preferable to losing the recovery touch-point;
    # downstream comms layer dedups via WhatsApp message IDs anyway.
    refund_mock.assert_called_once()
    rebook_mock.assert_called_once()


# ── 4. register() ──────────────────────────────────────────────────────────

def test_register_subscribes_to_no_show_event():
    dispatcher = MagicMock()
    register(dispatcher)

    dispatcher.subscribe.assert_called_once()
    call_args = dispatcher.subscribe.call_args
    assert call_args.args[0] == EventName.APPOINTMENT_NO_SHOW
    assert callable(call_args.args[1])
    assert call_args.args[1].__name__ == "handle_no_show"
