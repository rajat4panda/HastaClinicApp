"""Unit tests for ``app.tasks.refund_tasks._call_gateway_refund`` (P5-03).

Covers the gateway-error categorisation (permanent vs transient) that
the Celery retry policy relies on. The full task body is exercised by
the integration test (``test_no_show_e2e.py``) — these tests pin the
behaviours that must NOT change without a deliberate review:

1. ``BadRequestError`` → ``_PermanentRefundError`` (no retry).
2. ``ServerError`` → ``_TransientRefundError`` (retry).
3. Any other exception → ``_TransientRefundError`` (retry, log loud).
4. Success returns the gateway response dict.
"""
from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from app.tasks.refund_tasks import (
    _call_gateway_refund,
    _PermanentRefundError,
    _TransientRefundError,
)


@pytest.mark.asyncio
async def test_success_returns_gateway_response():
    fake_refund = {"id": "rfnd_test123", "amount": 25000, "status": "processed"}
    fake_adapter = MagicMock()
    fake_adapter.create_refund.return_value = fake_refund

    with patch("app.tasks.refund_tasks.default_adapter", fake_adapter, create=True):
        # Patch the import path; default_adapter lives in
        # app.integrations.payment_gateway. The function imports it
        # inside the inner _do_call. Use module-level patch:
        with patch(
            "app.integrations.payment_gateway.default_adapter", fake_adapter,
        ):
            result = await _call_gateway_refund(
                payment_id    = "pay_xyz",
                amount        = Decimal("250.00"),
                forfeiture_id = "00000000-0000-0000-0000-000000000001",
            )

    assert result == fake_refund
    fake_adapter.create_refund.assert_called_once()
    kwargs = fake_adapter.create_refund.call_args.kwargs
    assert kwargs["payment_id"] == "pay_xyz"
    assert kwargs["amount"]     == Decimal("250.00")
    assert kwargs["notes"]["purpose"] == "no_show_forfeiture_refund"


@pytest.mark.asyncio
async def test_bad_request_maps_to_permanent_error():
    """4xx from Razorpay (already-refunded, bad amount) — DO NOT retry."""
    # Razorpay's BadRequestError is the trigger. We can't import the real
    # one without razorpay installed, so we patch the import inside _do_call.
    fake_bre = type("BadRequestError", (Exception,), {})

    fake_adapter = MagicMock()
    fake_adapter.create_refund.side_effect = fake_bre("amount mismatch")

    with patch(
        "app.integrations.payment_gateway.default_adapter", fake_adapter,
    ), patch(
        "razorpay.errors.BadRequestError", fake_bre, create=True,
    ), patch(
        "razorpay.errors.ServerError", type("ServerError", (Exception,), {}),
        create=True,
    ):
        with pytest.raises(_PermanentRefundError) as exc:
            await _call_gateway_refund(
                payment_id="pay_xyz",
                amount=Decimal("100"),
                forfeiture_id="x",
            )
    assert "amount mismatch" in str(exc.value)


@pytest.mark.asyncio
async def test_server_error_maps_to_transient_error():
    """5xx from Razorpay — retry per Celery policy."""
    fake_se  = type("ServerError",     (Exception,), {})
    fake_bre = type("BadRequestError", (Exception,), {})

    fake_adapter = MagicMock()
    fake_adapter.create_refund.side_effect = fake_se("upstream timeout")

    with patch(
        "app.integrations.payment_gateway.default_adapter", fake_adapter,
    ), patch(
        "razorpay.errors.BadRequestError", fake_bre, create=True,
    ), patch(
        "razorpay.errors.ServerError", fake_se, create=True,
    ):
        with pytest.raises(_TransientRefundError) as exc:
            await _call_gateway_refund(
                payment_id="pay_xyz",
                amount=Decimal("100"),
                forfeiture_id="x",
            )
    assert "upstream timeout" in str(exc.value)


@pytest.mark.asyncio
async def test_unknown_error_maps_to_transient_error():
    """Anything we didn't categorise → retry, log type for ops."""
    fake_se  = type("ServerError",     (Exception,), {})
    fake_bre = type("BadRequestError", (Exception,), {})

    fake_adapter = MagicMock()
    fake_adapter.create_refund.side_effect = ConnectionError("network down")

    with patch(
        "app.integrations.payment_gateway.default_adapter", fake_adapter,
    ), patch(
        "razorpay.errors.BadRequestError", fake_bre, create=True,
    ), patch(
        "razorpay.errors.ServerError", fake_se, create=True,
    ):
        with pytest.raises(_TransientRefundError) as exc:
            await _call_gateway_refund(
                payment_id="pay_xyz",
                amount=Decimal("100"),
                forfeiture_id="x",
            )
    # Type name should appear in the wrapped message so logs can route on it.
    assert "ConnectionError" in str(exc.value)
    assert "network down"    in str(exc.value)
