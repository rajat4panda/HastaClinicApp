"""
Customer auth service — Step C1.

OTP flow:
  1. send_otp   → generate 6-digit OTP, store in Redis (TTL 5 min), send via Twilio
  2. verify_otp → validate OTP, upsert customer, issue access + refresh tokens
  3. refresh    → rotate refresh token
  4. logout     → revoke refresh token

Redis keys:
  customer:otp:{phone}           → {"otp": "123456", "attempts": 0}  TTL 300s
  customer:otp_cooldown:{phone}  → "1"  TTL 60s  (rate-limit: 1 OTP/min)
"""
from __future__ import annotations

import json
import random
import string
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from jose import JWTError
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.customer_security import (
    create_customer_access_token,
    create_customer_refresh_token,
    customer_token_fingerprint,
    decode_customer_token,
)
from app.db.models.customer_patient import CustomerPatient
from app.db.models.patient import Patient
from app.db.repositories.customer_repo import CustomerRefreshTokenRepository, CustomerRepository
from app.schemas.customer_auth import (
    CustomerAuthResponse,
    CustomerProfile,
    CustomerTokenResponse,
    SendOTPRequest,
    VerifyOTPRequest,
)

_OTP_TTL        = 300   # 5 minutes
_OTP_COOLDOWN   = 60    # 1 OTP per minute per phone
_MAX_ATTEMPTS   = 3     # lock OTP after 3 wrong tries


def _redis_otp_key(phone: str) -> str:
    return f"customer:otp:{phone}"


def _redis_cooldown_key(phone: str) -> str:
    return f"customer:otp_cooldown:{phone}"


def _generate_otp() -> str:
    return "".join(random.choices(string.digits, k=6))


def _send_sms(to_phone: str, otp: str) -> None:
    """Send OTP via Twilio. Raises HTTPException on failure."""
    if not settings.TWILIO_ACCOUNT_SID or not settings.TWILIO_AUTH_TOKEN:
        # Dev mode: skip real send, log to console
        print(f"[DEV] OTP for +91{to_phone}: {otp}")
        return
    try:
        from twilio.rest import Client as TwilioClient  # lazy import
        client = TwilioClient(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        client.messages.create(
            to=f"+91{to_phone}",
            from_=settings.TWILIO_FROM_NUMBER,
            body=f"Your HASTA verification code is {otp}. Valid for 5 minutes. Do not share this with anyone.",
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Failed to send OTP: {str(e)}",
        )


class CustomerAuthService:
    def __init__(self, db: AsyncSession, redis: Redis) -> None:
        self.db = db
        self.redis = redis
        self.customer_repo = CustomerRepository(db)
        self.token_repo = CustomerRefreshTokenRepository(db)

    # ── Send OTP ───────────────────────────────────────────────────────────────

    async def send_otp(self, payload: SendOTPRequest) -> dict:
        phone = payload.phone

        # Rate-limit: one OTP per minute
        if await self.redis.exists(_redis_cooldown_key(phone)):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Please wait 60 seconds before requesting another OTP.",
            )

        otp = _generate_otp()

        # Store OTP in Redis with TTL
        await self.redis.setex(
            _redis_otp_key(phone),
            _OTP_TTL,
            json.dumps({"otp": otp, "attempts": 0}),
        )

        # Set cooldown
        await self.redis.setex(_redis_cooldown_key(phone), _OTP_COOLDOWN, "1")

        # Send SMS
        _send_sms(phone, otp)

        return {"message": f"OTP sent to +91{phone}. Valid for 5 minutes."}

    # ── Verify OTP ─────────────────────────────────────────────────────────────

    async def verify_otp(self, payload: VerifyOTPRequest) -> CustomerAuthResponse:
        phone = payload.phone
        otp_key = _redis_otp_key(phone)

        # Fetch OTP record from Redis
        raw = await self.redis.get(otp_key)
        if not raw:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="OTP expired or not found. Please request a new one.",
            )

        record = json.loads(raw)

        # Check attempts
        if record["attempts"] >= _MAX_ATTEMPTS:
            await self.redis.delete(otp_key)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Too many incorrect attempts. Please request a new OTP.",
            )

        # Validate OTP
        if record["otp"] != payload.otp:
            record["attempts"] += 1
            ttl = await self.redis.ttl(otp_key)
            await self.redis.setex(otp_key, max(ttl, 1), json.dumps(record))
            remaining = _MAX_ATTEMPTS - record["attempts"]
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Incorrect OTP. {remaining} attempt(s) remaining.",
            )

        # OTP valid — delete it immediately
        await self.redis.delete(otp_key)

        # Upsert customer
        customer = await self.customer_repo.get_by_phone(phone)
        is_new = customer is None
        if is_new:
            customer = await self.customer_repo.create(
                phone=phone,
                country_code=payload.country_code if hasattr(payload, "country_code") else "+91",
                is_verified=True,
            )
        elif not customer.is_verified:
            customer = await self.customer_repo.update(customer, is_verified=True)

        # ── Reconcile customer ↔ patient links (P1-07) ───────────────────────
        # The customer's phone may match patient records created by staff as
        # walk-ins (possibly at multiple branches). Create a link row for
        # each match that isn't already linked. This is what makes the
        # customer's GET /appointments and GET /invoices surface the
        # pre-signup history they actually expect to see.
        #
        # Idempotent: on subsequent logins, only net-new patient rows get
        # linked — the exists-check filters out already-linked pairs.
        patients_q = select(Patient.id).where(Patient.phone == phone)
        patient_id_rows = (await self.db.execute(patients_q)).all()
        for (p_id,) in patient_id_rows:
            exists_q = select(CustomerPatient).where(
                CustomerPatient.customer_id == customer.id,
                CustomerPatient.patient_id  == p_id,
            )
            if (await self.db.execute(exists_q)).scalars().first() is None:
                self.db.add(CustomerPatient(
                    customer_id=customer.id,
                    patient_id=p_id,
                    link_source="otp_verification",
                ))

        await self.db.commit()

        # Issue tokens
        access_token  = create_customer_access_token(str(customer.id), customer.phone)
        refresh_token = create_customer_refresh_token(str(customer.id))

        # Persist hashed refresh token
        await self.token_repo.create(
            customer_id=customer.id,
            token_hash=customer_token_fingerprint(refresh_token),
            device_info=payload.device_info,
            expires_at=datetime.now(timezone.utc) + timedelta(days=settings.CUSTOMER_REFRESH_TOKEN_EXPIRE_DAYS),
        )
        await self.db.commit()

        return CustomerAuthResponse(
            tokens=CustomerTokenResponse(
                access_token=access_token,
                refresh_token=refresh_token,
                expires_in=settings.CUSTOMER_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            ),
            customer=CustomerProfile.model_validate(customer),
            is_new=is_new,
        )

    # ── Refresh ────────────────────────────────────────────────────────────────

    async def refresh(self, refresh_token: str) -> CustomerTokenResponse:
        exc = HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        )
        try:
            payload = decode_customer_token(refresh_token)
        except JWTError:
            raise exc

        if payload.get("type") != "customer_refresh":
            raise exc

        token_hash = customer_token_fingerprint(refresh_token)
        token_record = await self.token_repo.get_active_by_hash(token_hash)
        if not token_record:
            raise exc

        customer = await self.customer_repo.get_by_id(token_record.customer_id)
        if not customer or not customer.is_active:
            raise exc

        # Revoke old token
        await self.token_repo.update(token_record, is_revoked=True)

        # Issue new pair
        new_access  = create_customer_access_token(str(customer.id), customer.phone)
        new_refresh = create_customer_refresh_token(str(customer.id))

        await self.token_repo.create(
            customer_id=customer.id,
            token_hash=customer_token_fingerprint(new_refresh),
            device_info=token_record.device_info,
            expires_at=datetime.now(timezone.utc) + timedelta(days=settings.CUSTOMER_REFRESH_TOKEN_EXPIRE_DAYS),
        )
        await self.db.commit()

        return CustomerTokenResponse(
            access_token=new_access,
            refresh_token=new_refresh,
            expires_in=settings.CUSTOMER_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )

    # ── Logout ─────────────────────────────────────────────────────────────────

    async def logout(self, refresh_token: str) -> None:
        token_hash = customer_token_fingerprint(refresh_token)
        token_record = await self.token_repo.get_active_by_hash(token_hash)
        if token_record:
            await self.token_repo.update(token_record, is_revoked=True)
            await self.db.commit()
