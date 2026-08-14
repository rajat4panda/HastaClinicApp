"""
Customer JWT security — Step C1.
Uses CUSTOMER_JWT_SECRET (separate from staff SECRET_KEY) so customer
tokens can never be accepted by staff-only endpoints and vice-versa.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt

from app.core.config import settings

_ALGO = "HS256"


# ── Token creation ─────────────────────────────────────────────────────────────

def create_customer_access_token(customer_id: str, phone: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.CUSTOMER_ACCESS_TOKEN_EXPIRE_MINUTES
    )
    return jwt.encode(
        {
            "sub":   customer_id,
            "phone": phone,
            "type":  "customer_access",
            "exp":   expire,
            "iat":   datetime.now(timezone.utc),
        },
        settings.CUSTOMER_JWT_SECRET,
        algorithm=_ALGO,
    )


def create_customer_refresh_token(customer_id: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        days=settings.CUSTOMER_REFRESH_TOKEN_EXPIRE_DAYS
    )
    return jwt.encode(
        {
            "sub":  customer_id,
            "type": "customer_refresh",
            "exp":  expire,
            "iat":  datetime.now(timezone.utc),
        },
        settings.CUSTOMER_JWT_SECRET,
        algorithm=_ALGO,
    )


# ── Token verification ─────────────────────────────────────────────────────────

def decode_customer_token(token: str) -> dict[str, Any]:
    """Raises JWTError on invalid/expired tokens."""
    return jwt.decode(token, settings.CUSTOMER_JWT_SECRET, algorithms=[_ALGO])


def customer_token_fingerprint(token: str) -> str:
    """SHA-256 of the raw token — used as DB storage key for refresh tokens."""
    return hashlib.sha256(token.encode()).hexdigest()
