"""
Google Ads API adapter — S6.

Pulls campaigns and daily spend via Google Ads REST API v17. We use the
REST endpoint (``googleads.googleapis.com/v17/...``) with GAQL rather than
the ``google-ads-python`` SDK, for the same reasons as the Meta adapter:
the SDK is heavy, has frequent breaking releases, and we only need two
queries.

Auth model (different from Meta)
--------------------------------
Google Ads requires three secrets, not one:

  developer_token        — issued per developer account (one per business)
  refresh_token          — OAuth2, issued per Google Ads account
  customer_id            — the account being queried (the
                           ``external_account_id`` on AdAccount)

We exchange the refresh token for an access token on every adapter use
because access tokens are short-lived (1 hour). The exchange itself is
one HTTP call to ``oauth2.googleapis.com/token``.

If a clinic manages multiple Google Ads accounts through a Manager
(MCC), the adapter also needs ``login_customer_id`` set to the MCC's
ID. We pass it through ``extra_credentials_json`` so the AdAccount row
can carry it without schema churn.

GAQL queries we run
-------------------
list_campaigns:
    SELECT campaign.id, campaign.name, campaign.status,
           campaign.advertising_channel_type
    FROM campaign
    WHERE campaign.status IN ('ENABLED', 'PAUSED')

fetch_spend (per day, per campaign):
    SELECT campaign.id, segments.date, metrics.impressions,
           metrics.clicks, metrics.cost_micros
    FROM campaign
    WHERE segments.date BETWEEN '{since}' AND '{until}'

Note the cost_micros unit
-------------------------
Google reports cost in micros (one millionth of the account currency).
We divide by 1,000,000 to get the rupee value. Using Decimal throughout
prevents the float rounding that would otherwise drop sub-paise digits.

OAuth client credentials
------------------------
Each clinic that connects a Google Ads account also supplies the
``client_id`` and ``client_secret`` for the OAuth app they created in
Google Cloud Console. We persist these in ``extra_credentials_json`` as
JSON; the adapter unpacks them.
"""
from __future__ import annotations

import datetime
import json
import logging
from decimal import Decimal
from typing import Any

import httpx

from . import (
    AdAuthError,
    AdCampaignRow,
    AdPlatformAdapter,
    AdPlatformError,
    AdSpendRow,
)

logger = logging.getLogger(__name__)

_ADS_API_BASE  = "https://googleads.googleapis.com/v17"
_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
_HTTP_TIMEOUT  = 30.0
_MICROS_PER_UNIT = Decimal(1_000_000)


class GoogleAdsAdapter:
    """Google Ads REST adapter. Honours the AdPlatformAdapter Protocol."""

    provider_name = "GOOGLE"

    def __init__(
        self,
        *,
        external_account_id: str,
        developer_token: str,
        refresh_token: str,
        client_id: str,
        client_secret: str,
        login_customer_id: str | None = None,
        timeout: float = _HTTP_TIMEOUT,
    ) -> None:
        # Customer IDs are sometimes hyphen-formatted (123-456-7890) in
        # the Google Ads UI; the API wants the digits only.
        self._customer_id = external_account_id.replace("-", "")
        self._developer_token = developer_token
        self._refresh_token   = refresh_token
        self._client_id       = client_id
        self._client_secret   = client_secret
        self._login_customer_id = (
            login_customer_id.replace("-", "") if login_customer_id else None
        )
        self._timeout = timeout

        # Cached access token for the life of this adapter instance.
        # The sync task constructs a new adapter per sync run, so we
        # never hold a token longer than one run anyway.
        self._access_token: str | None = None

    @classmethod
    def from_account(cls, account, *, decrypted_extras: dict) -> "GoogleAdsAdapter":
        """Convenience: hydrate from an AdAccount row + the decrypted
        ``extra_credentials_json`` dict. Keeps the credential layout
        defined in one place rather than scattered across callers."""
        return cls(
            external_account_id = account.external_account_id,
            developer_token = account.developer_token or "",
            refresh_token   = account.refresh_token   or "",
            client_id       = decrypted_extras.get("client_id", ""),
            client_secret   = decrypted_extras.get("client_secret", ""),
            login_customer_id = decrypted_extras.get("login_customer_id"),
        )

    # ── Protocol methods ─────────────────────────────────────────────────────

    def list_campaigns(self) -> list[AdCampaignRow]:
        query = (
            "SELECT campaign.id, campaign.name, campaign.status, "
            "campaign.advertising_channel_type "
            "FROM campaign "
            "WHERE campaign.status IN ('ENABLED', 'PAUSED')"
        )
        rows: list[AdCampaignRow] = []
        for batch in self._search_stream(query):
            for result in batch.get("results", []):
                camp = result.get("campaign", {})
                rows.append(AdCampaignRow(
                    external_id=str(camp.get("id", "")),
                    name=camp.get("name", "(unnamed)"),
                    status=camp.get("status"),
                    objective=camp.get("advertisingChannelType"),
                ))
        return rows

    def fetch_spend(
        self,
        *,
        since: datetime.date,
        until: datetime.date,
    ) -> list[AdSpendRow]:
        if until < since:
            raise ValueError(f"until ({until}) precedes since ({since})")

        query = (
            "SELECT campaign.id, segments.date, "
            "metrics.impressions, metrics.clicks, metrics.cost_micros "
            "FROM campaign "
            f"WHERE segments.date BETWEEN '{since.isoformat()}' "
            f"AND '{until.isoformat()}'"
        )
        rows: list[AdSpendRow] = []
        for batch in self._search_stream(query):
            for result in batch.get("results", []):
                campaign = result.get("campaign", {})
                segments = result.get("segments", {})
                metrics  = result.get("metrics",  {})
                raw_date = segments.get("date")
                if not raw_date:
                    continue
                try:
                    spend_date = datetime.date.fromisoformat(raw_date)
                except ValueError:
                    logger.warning("google ads: malformed date %r", raw_date)
                    continue

                cost_micros = int(metrics.get("costMicros") or 0)
                rupees = Decimal(cost_micros) / _MICROS_PER_UNIT

                rows.append(AdSpendRow(
                    external_campaign_id=str(campaign.get("id", "")),
                    spend_date=spend_date,
                    impressions=int(metrics.get("impressions") or 0),
                    clicks=int(metrics.get("clicks") or 0),
                    spend=rupees.quantize(Decimal("0.01")),
                    currency="INR",
                ))
        return rows

    # ── HTTP plumbing ────────────────────────────────────────────────────────

    def _ensure_access_token(self, client: httpx.Client) -> str:
        if self._access_token:
            return self._access_token

        resp = client.post(
            _OAUTH_TOKEN_URL,
            data={
                "client_id":     self._client_id,
                "client_secret": self._client_secret,
                "refresh_token": self._refresh_token,
                "grant_type":    "refresh_token",
            },
            timeout=self._timeout,
        )
        if resp.status_code != 200:
            raise AdAuthError(
                f"Google OAuth refresh failed: HTTP {resp.status_code} "
                f"body={resp.text[:500]!r}"
            )
        token = resp.json().get("access_token")
        if not token:
            raise AdAuthError("Google OAuth refresh returned no access_token")
        self._access_token = token
        return token

    def _search_stream(self, query: str):
        """
        Yield each batch from a Google Ads searchStream call.

        searchStream returns newline-delimited JSON objects, each of
        which is a complete results batch. We consume them one at a time
        so we can yield without holding the whole response.
        """
        url = (
            f"{_ADS_API_BASE}/customers/{self._customer_id}"
            f"/googleAds:searchStream"
        )
        with httpx.Client(timeout=self._timeout) as client:
            access_token = self._ensure_access_token(client)
            headers = {
                "Authorization":   f"Bearer {access_token}",
                "developer-token": self._developer_token,
                "Content-Type":    "application/json",
            }
            if self._login_customer_id:
                headers["login-customer-id"] = self._login_customer_id

            resp = client.post(url, headers=headers, json={"query": query})
            self._raise_for_status(resp)

            # The response is either a JSON array of batches OR
            # newline-separated JSON. httpx gives us .text either way;
            # we parse defensively.
            text = resp.text.strip()
            if not text:
                return
            # Try the array form first (the documented shape).
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    yield from parsed
                    return
                if isinstance(parsed, dict):
                    yield parsed
                    return
            except json.JSONDecodeError:
                pass
            # Fall back to newline-separated JSON.
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                yield json.loads(line)

    def _raise_for_status(self, resp: httpx.Response) -> None:
        if resp.status_code == 200:
            return
        body = resp.text[:500]
        if resp.status_code in (401, 403):
            raise AdAuthError(
                f"Google Ads auth failed: HTTP {resp.status_code} body={body!r}"
            )
        raise AdPlatformError(
            f"Google Ads API error: HTTP {resp.status_code} body={body!r}"
        )


# Protocol conformance check (compile-time hint to type checkers).
_: AdPlatformAdapter = GoogleAdsAdapter(   # type: ignore[assignment]
    external_account_id="0",
    developer_token="x",
    refresh_token="x",
    client_id="x",
    client_secret="x",
)
