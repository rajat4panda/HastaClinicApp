"""Unit tests for OTP flow — P1-10."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.schemas.customer_auth import SendOTPRequest, VerifyOTPRequest
from app.services.customer_auth_service import (
    CustomerAuthService,
    _MAX_ATTEMPTS,
    _OTP_COOLDOWN,
    _OTP_TTL,
)


@pytest.fixture
def redis() -> AsyncMock:
    r = AsyncMock()
    r.exists.return_value = 0
    r.ttl.return_value = 250
    return r


@pytest.fixture
def svc(redis: AsyncMock) -> CustomerAuthService:
    service = CustomerAuthService(db=AsyncMock(), redis=redis)
    service.customer_repo = AsyncMock()
    service.token_repo = AsyncMock()
    return service


@pytest.mark.asyncio
async def test_send_otp_stores_record_with_5min_ttl(svc, redis):
    await svc.send_otp(SendOTPRequest(phone="9876543210"))
    calls = redis.setex.await_args_list
    assert len(calls) == 2
    otp_key, otp_ttl, otp_payload = calls[0].args
    assert otp_key == "customer:otp:9876543210"
    assert otp_ttl == _OTP_TTL == 300
    record = json.loads(otp_payload)
    assert record["attempts"] == 0
    assert record["otp"].isdigit() and len(record["otp"]) == 6


@pytest.mark.asyncio
async def test_send_otp_sets_60s_cooldown(svc, redis):
    await svc.send_otp(SendOTPRequest(phone="9876543210"))
    cooldown_call = redis.setex.await_args_list[1]
    cd_key, cd_ttl, cd_value = cooldown_call.args
    assert cd_key == "customer:otp_cooldown:9876543210"
    assert cd_ttl == _OTP_COOLDOWN == 60


@pytest.mark.asyncio
async def test_send_otp_blocked_during_cooldown(svc, redis):
    redis.exists.return_value = 1
    with pytest.raises(HTTPException) as exc:
        await svc.send_otp(SendOTPRequest(phone="9876543210"))
    assert exc.value.status_code == 429
    redis.setex.assert_not_awaited()


@pytest.mark.asyncio
async def test_verify_otp_rejects_expired_or_missing(svc, redis):
    redis.get.return_value = None
    with pytest.raises(HTTPException) as exc:
        await svc.verify_otp(VerifyOTPRequest(phone="9876543210", otp="123456"))
    assert exc.value.status_code == 400
    assert "expired" in exc.value.detail.lower() or "not found" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_verify_otp_locks_after_max_attempts(svc, redis):
    redis.get.return_value = json.dumps({"otp": "000000", "attempts": _MAX_ATTEMPTS})
    with pytest.raises(HTTPException) as exc:
        await svc.verify_otp(VerifyOTPRequest(phone="9876543210", otp="111111"))
    assert exc.value.status_code == 400
    assert "too many" in exc.value.detail.lower()
    redis.delete.assert_awaited_with("customer:otp:9876543210")


@pytest.mark.asyncio
async def test_verify_otp_increments_attempts_on_wrong_guess(svc, redis):
    redis.get.return_value = json.dumps({"otp": "000000", "attempts": 0})
    redis.ttl.return_value = 250
    with pytest.raises(HTTPException) as exc:
        await svc.verify_otp(VerifyOTPRequest(phone="9876543210", otp="111111"))
    assert exc.value.status_code == 400
    last = redis.setex.await_args_list[-1]
    key, ttl, payload = last.args
    assert key == "customer:otp:9876543210"
    assert ttl == 250
    record = json.loads(payload)
    assert record["attempts"] == 1


@pytest.mark.asyncio
async def test_verify_otp_deletes_on_success(svc, redis):
    redis.get.return_value = json.dumps({"otp": "123456", "attempts": 0})
    customer = MagicMock()
    customer.id = "00000000-0000-0000-0000-000000000001"
    customer.phone = "9876543210"
    customer.is_verified = True
    customer.is_active = True
    svc.customer_repo.get_by_phone.return_value = customer

    result_mock = MagicMock()
    result_mock.all.return_value = []
    svc.db.execute.return_value = result_mock

    try:
        await svc.verify_otp(VerifyOTPRequest(phone="9876543210", otp="123456"))
    except Exception:
        pass

    redis.delete.assert_any_await("customer:otp:9876543210")
