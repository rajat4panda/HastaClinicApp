"""
app/zoho/client.py — Step 15

Zoho Books API client for India region.
Handles OAuth2 refresh-token flow, access token caching in Redis (55-min TTL),
and all API calls needed for contact/invoice/payment sync.

Docs: https://www.zoho.com/books/api/v3/
India endpoints: accounts.zoho.in + www.zohoapis.in
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

# Zoho Books India endpoints
_TOKEN_URL = "https://accounts.zoho.in/oauth/v2/token"
_API_BASE  = "https://www.zohoapis.in/books/v3"
_TOKEN_REDIS_KEY = "zoho:access_token"
_TOKEN_TTL_SEC   = 55 * 60   # 55 minutes (Zoho access tokens last 60 min)


@dataclass
class ZohoResponse:
    success:   bool
    data:      dict  = field(default_factory=dict)
    error_msg: str   = ""
    http_code: int   = 200


class ZohoClient:
    """
    Zoho Books REST API client.

    Token lifecycle:
      1. Check Redis for cached access token.
      2. If absent, call /oauth/v2/token with the stored refresh_token.
      3. Cache the new access token in Redis for 55 minutes.
      4. All requests include Authorization + organization_id.

    Graceful degradation:
      If client_id / refresh_token are empty, every method returns
      ZohoResponse(success=False, error_msg="Zoho not configured")
      without raising, so the app keeps running.
    """

    def __init__(self) -> None:
        from app.core.config import settings
        self._client_id     = settings.ZOHO_CLIENT_ID
        self._client_secret = settings.ZOHO_CLIENT_SECRET
        self._refresh_token = settings.ZOHO_REFRESH_TOKEN
        # Support both env var spellings
        self._org_id = (
            getattr(settings, "ZOHO_ORGANIZATION_ID", "")
            or getattr(settings, "ZOHO_ORG_ID", "")
        )
        self._ready = bool(
            self._client_id and self._client_secret
            and self._refresh_token
            and self._client_id != "REPLACE"
        )

    # ── Token management ──────────────────────────────────────────────────────

    async def _get_access_token(self) -> str | None:
        from app.core.redis_client import get_redis
        redis = await get_redis()
        cached = await redis.get(_TOKEN_REDIS_KEY)
        if cached:
            return cached.decode() if isinstance(cached, bytes) else cached

        # Refresh
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.post(_TOKEN_URL, data={
                    "refresh_token": self._refresh_token,
                    "client_id":     self._client_id,
                    "client_secret": self._client_secret,
                    "grant_type":    "refresh_token",
                })
            data = resp.json()
            token = data.get("access_token")
            if token:
                await redis.set(_TOKEN_REDIS_KEY, token, ex=_TOKEN_TTL_SEC)
                logger.info("Zoho: access token refreshed")
                return token
            else:
                logger.error("Zoho token refresh failed: %s", data)
                return None
        except Exception as exc:
            logger.exception("Zoho token refresh exception")
            return None

    async def _headers(self) -> dict[str, str] | None:
        token = await self._get_access_token()
        if not token:
            return None
        return {
            "Authorization": f"Zoho-oauthtoken {token}",
            "Content-Type":  "application/json",
        }

    def _url(self, path: str) -> str:
        return f"{_API_BASE}/{path}"

    def _params(self, extra: dict | None = None) -> dict:
        p = {"organization_id": self._org_id}
        if extra:
            p.update(extra)
        return p

    # ── Generic request helpers ───────────────────────────────────────────────

    async def _get(self, path: str, params: dict | None = None) -> ZohoResponse:
        if not self._ready:
            return ZohoResponse(False, error_msg="Zoho credentials not configured")
        headers = await self._headers()
        if not headers:
            return ZohoResponse(False, error_msg="Could not obtain Zoho access token")
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.get(
                    self._url(path),
                    headers=headers,
                    params=self._params(params),
                )
            data = resp.json()
            ok   = resp.status_code == 200 and data.get("code") == 0
            if not ok:
                logger.warning("Zoho GET %s → %s: %s", path, resp.status_code, data.get("message"))
            return ZohoResponse(
                success=ok, data=data,
                error_msg=data.get("message", "") if not ok else "",
                http_code=resp.status_code,
            )
        except Exception as exc:
            logger.exception("Zoho GET %s exception", path)
            return ZohoResponse(False, error_msg=str(exc))

    async def _post(self, path: str, payload: dict) -> ZohoResponse:
        if not self._ready:
            return ZohoResponse(False, error_msg="Zoho credentials not configured")
        headers = await self._headers()
        if not headers:
            return ZohoResponse(False, error_msg="Could not obtain Zoho access token")
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.post(
                    self._url(path),
                    headers=headers,
                    params=self._params(),
                    json=payload,
                )
            data = resp.json()
            ok   = resp.status_code in (200, 201) and data.get("code") == 0
            if not ok:
                logger.warning("Zoho POST %s → %s: %s", path, resp.status_code, data.get("message"))
            return ZohoResponse(
                success=ok, data=data,
                error_msg=data.get("message", "") if not ok else "",
                http_code=resp.status_code,
            )
        except Exception as exc:
            logger.exception("Zoho POST %s exception", path)
            return ZohoResponse(False, error_msg=str(exc))

    async def _put(self, path: str, payload: dict) -> ZohoResponse:
        if not self._ready:
            return ZohoResponse(False, error_msg="Zoho credentials not configured")
        headers = await self._headers()
        if not headers:
            return ZohoResponse(False, error_msg="Could not obtain Zoho access token")
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.put(
                    self._url(path),
                    headers=headers,
                    params=self._params(),
                    json=payload,
                )
            data = resp.json()
            ok   = resp.status_code == 200 and data.get("code") == 0
            return ZohoResponse(
                success=ok, data=data,
                error_msg=data.get("message", "") if not ok else "",
                http_code=resp.status_code,
            )
        except Exception as exc:
            logger.exception("Zoho PUT %s exception", path)
            return ZohoResponse(False, error_msg=str(exc))

    # ── Status check ──────────────────────────────────────────────────────────

    async def test_connection(self) -> ZohoResponse:
        """Ping Zoho to verify credentials are working."""
        return await self._get("organizations")

    def is_configured(self) -> bool:
        return self._ready

    # ── Contacts ──────────────────────────────────────────────────────────────

    async def find_contact_by_email(self, email: str) -> ZohoResponse:
        return await self._get("contacts", {"email": email})

    async def create_contact(self, payload: dict) -> ZohoResponse:
        return await self._post("contacts", {"contact": payload})

    async def update_contact(self, contact_id: str, payload: dict) -> ZohoResponse:
        return await self._put(f"contacts/{contact_id}", {"contact": payload})

    # ── Invoices ──────────────────────────────────────────────────────────────

    async def find_invoice_by_number(self, invoice_number: str) -> ZohoResponse:
        return await self._get("invoices", {"invoice_number": invoice_number})

    async def create_invoice(self, payload: dict) -> ZohoResponse:
        return await self._post("invoices", {"invoice": payload})

    async def update_invoice_status(self, zoho_invoice_id: str, status: str) -> ZohoResponse:
        """Mark invoice as sent, accepted, void, etc."""
        return await self._post(f"invoices/{zoho_invoice_id}/status/{status}", {})

    # ── Payments ──────────────────────────────────────────────────────────────

    async def record_payment(self, payload: dict) -> ZohoResponse:
        """Record a customer payment against a Zoho invoice."""
        return await self._post("customerpayments", {"payment": payload})

    # ── Payload hash utility ──────────────────────────────────────────────────

    @staticmethod
    def payload_hash(payload: dict) -> str:
        canonical = json.dumps(payload, sort_keys=True, default=str)
        return hashlib.sha256(canonical.encode()).hexdigest()
