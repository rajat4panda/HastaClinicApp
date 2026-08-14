"""
Customer auth routes — Step C1.

POST /api/v1/customer/auth/send-otp    → send OTP via Twilio SMS
POST /api/v1/customer/auth/verify-otp  → validate OTP, return tokens + profile
POST /api/v1/customer/auth/refresh     → rotate refresh token
POST /api/v1/customer/auth/logout      → revoke refresh token
GET  /api/v1/customer/auth/me          → current customer profile

Rate limits (P1-04):
  /send-otp    5/minute per IP   (SMS cost + phone-enumeration protection)
  /verify-otp  10/minute per IP  (allow legitimate mistypes, block brute force)
  /refresh     20/minute per IP  (same as staff)

Note: deliberately NOT using ``from __future__ import annotations`` here — see
the matching note in ``app/api/v1/auth.py``.
"""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.limiter import limiter
from app.core.redis_client import get_redis
from app.api.v1.customer.deps import get_current_customer
from app.db.models.customer import Customer
from app.schemas.customer_auth import (
    CustomerAuthResponse,
    CustomerProfile,
    CustomerTokenResponse,
    MessageResponse,
    RefreshTokenRequest,
    SendOTPRequest,
    VerifyOTPRequest,
)
from app.services.customer_auth_service import CustomerAuthService

router = APIRouter(prefix="/auth", tags=["Customer — Auth"])


def _svc(
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> CustomerAuthService:
    return CustomerAuthService(db, redis)


@router.post(
    "/send-otp",
    response_model=MessageResponse,
    summary="Send OTP to customer mobile number",
)
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def send_otp(
    request: Request,
    payload: SendOTPRequest,
    svc: CustomerAuthService = Depends(_svc),
) -> MessageResponse:
    result = await svc.send_otp(payload)
    return MessageResponse(message=result["message"])


@router.post(
    "/verify-otp",
    response_model=CustomerAuthResponse,
    summary="Verify OTP and receive access + refresh tokens",
)
@limiter.limit("10/minute")
async def verify_otp(
    request: Request,
    payload: VerifyOTPRequest,
    svc: CustomerAuthService = Depends(_svc),
) -> CustomerAuthResponse:
    return await svc.verify_otp(payload)


@router.post(
    "/refresh",
    response_model=CustomerTokenResponse,
    summary="Rotate refresh token and receive new access token",
)
@limiter.limit(settings.RATE_LIMIT_REFRESH)
async def refresh(
    request: Request,
    payload: RefreshTokenRequest,
    svc: CustomerAuthService = Depends(_svc),
) -> CustomerTokenResponse:
    return await svc.refresh(payload.refresh_token)


@router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Revoke refresh token",
)
async def logout(
    payload: RefreshTokenRequest,
    svc: CustomerAuthService = Depends(_svc),
) -> MessageResponse:
    await svc.logout(payload.refresh_token)
    return MessageResponse(message="Logged out successfully.")


@router.get(
    "/me",
    response_model=CustomerProfile,
    summary="Get current customer profile",
)
async def me(
    current_customer: Customer = Depends(get_current_customer),
) -> CustomerProfile:
    return CustomerProfile.model_validate(current_customer)
