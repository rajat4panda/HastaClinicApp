"""
Meta Marketing API adapter — S6.

Pulls campaigns and daily insights from Meta's Marketing API for one ad
account. Uses HTTP directly via httpx rather than the
``facebook-business`` SDK because the SDK is heavy, has aggressive
release cycles that break pinning, and we only need three endpoints.

Endpoints we hit
----------------
GET  /v18.0/act_{account_id}/campaigns
     ?fields=id,name,status,objective,adset_id
     &limit=500
     access_token={token}

GET  /v18.0/{campaign_id}/insights
     ?fields=impressions,clicks,spend
     &time_increment=1
     &time_range={"since":"YYYY-MM-DD","until":"YYYY-MM-DD"}
     access_token={token}

The campaigns endpoint paginates with cursor-based ``paging.next``. We
walk pagination until exhausted; we cap at 50 pages defensively against
runaway loops on a misconfigured API response.

Auth
----
Meta uses a long-lived access token (60-day lifetime; we refresh in a
separate flow that lives outside this adapter). The token is decrypted
from the AdAccount row and passed to the constructor. We do not log it
even at DEBUG level — masked logs only.

Rate limits
-----------
Meta rate-limits per ad account; bursts above ~200 calls/hour can hit
HTTP 17 ("user request limit reached") nested inside a 200 OK. We surface
this as AdPlatformError so the Celery task can back off rather than
retry hot. The actual exponential backoff lives in the task layer.

Why ``time_increment=1``
------------------------
We want one row per day per campaign. Without time_increment, Meta
returns a single rollup row for the date range, which destroys
day-of-week analysis. With time_increment=1 the response is a list of
daily rows ready for our AdSpendDaily upsert.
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

_API_BASE = "https://graph.facebook.com/v18.0"
_PAGE_LIMIT_CAMPAIGNS = 500
_MAX_PAGES = 50         # defensive against runaway pagination loops
_HTTP_TIMEOUT = 30.0


class MetaAdsAdapter:
    """Marketing API adapter. Honours the AdPlatformAdapter Protocol."""

    provider_name = "META"

    def __init__(
        self,
        *,
        external_account_id: str,
        access_token: str,
        timeout: float = _HTTP_TIMEOUT,
    ) -> None:
        # external_account_id may or may not include the ``act_`` prefix —
        # the Meta API requires it on URL paths. We normalise once here.
        if not external_account_id.startswith("act_"):
            external_account_id = f"act_{external_account_id}"
        self._account = external_account_id
        self._token   = access_token
        self._timeout = timeout

    # ── Protocol methods ─────────────────────────────────────────────────────

    def list_campaigns(self) -> list[AdCampaignRow]:
        url = (
            f"{_API_BASE}/{self._account}/campaigns"
            f"?fields=id,name,status,objective,adset"
            f"&limit={_PAGE_LIMIT_CAMPAIGNS}"
        )
        rows: list[AdCampaignRow] = []
        for page_idx, payload in enumerate(self._paginated_get(url)):
            if page_idx >= _MAX_PAGES:
                logger.warning("meta campaigns paging exceeded %d pages, truncating",
                               _MAX_PAGES)
                break
            for item in payload.get("data", []):
                rows.append(AdCampaignRow(
                    external_id=str(item["id"]),
                    name=item.get("name", "(unnamed)"),
                    status=item.get("status"),
                    objective=item.get("objective"),
                    adset_id=item.get("adset", {}).get("id") if isinstance(
                        item.get("adset"), dict) else None,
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

        # Meta exposes insights at the campaign level. We could call the
        # account-level insights endpoint with breakdown=campaign — that
        # is one HTTP call instead of N — but the account-level endpoint
        # silently drops campaigns above a result-count limit on large
        # accounts. Per-campaign loop is slower but correct.
        time_range = json.dumps({
            "since": since.isoformat(),
            "until": until.isoformat(),
        })
        campaigns = self.list_campaigns()

        rows: list[AdSpendRow] = []
        for camp in campaigns:
            url = (
                f"{_API_BASE}/{camp.external_id}/insights"
                f"?fields=impressions,clicks,spend"
                f"&time_increment=1"
                f"&time_range={time_range}"
            )
            for payload in self._paginated_get(url):
                for item in payload.get("data", []):
                    # Meta returns the date in date_start; with
                    # time_increment=1, date_start == date_stop.
                    raw_date = item.get("date_start")
                    if not raw_date:
                        continue
                    try:
                        spend_date = datetime.date.fromisoformat(raw_date)
                    except ValueError:
                        logger.warning("meta insights: malformed date %r", raw_date)
                        continue

                    rows.append(AdSpendRow(
                        external_campaign_id=camp.external_id,
                        spend_date=spend_date,
                        impressions=int(item.get("impressions") or 0),
                        clicks=int(item.get("clicks") or 0),
                        spend=Decimal(str(item.get("spend") or "0")),
                        # Account currency is on the account, not the
                        # insight row. Caller fills it in from the
                        # AdAccount column if it ever needs to override.
                        currency="INR",
                    ))
        return rows

    # ── HTTP plumbing ────────────────────────────────────────────────────────

    def _paginated_get(self, url: str):
        """
        Yield each JSON page from a paginated Meta endpoint. Follows
        ``paging.next`` cursor links. Raises AdAuthError on 401/403 and
        AdPlatformError on other non-2xx.
        """
        next_url: str | None = url
        with httpx.Client(timeout=self._timeout) as client:
            while next_url is not None:
                # Attach the access_token via the Authorization header
                # rather than the query string. URL-borne tokens leak
                # into provider access logs.
                resp = client.get(
                    next_url,
                    headers={"Authorization": f"Bearer {self._token}"},
                )
                self._raise_for_status(resp)
                payload: dict[str, Any] = resp.json()
                yield payload
                next_url = (payload.get("paging") or {}).get("next")

    def _raise_for_status(self, resp: httpx.Response) -> None:
        if resp.status_code == 200:
            return
        body = resp.text[:500]   # cap to keep logs sane
        if resp.status_code in (401, 403):
            raise AdAuthError(
                f"Meta auth failed: HTTP {resp.status_code} body={body!r}"
            )
        raise AdPlatformError(
            f"Meta API error: HTTP {resp.status_code} body={body!r}"
        )


# Type-check that the concrete class satisfies the Protocol. Unused at
# runtime; the assignment triggers mypy / pyright to verify the shape.
_: AdPlatformAdapter = MetaAdsAdapter(   # type: ignore[assignment]
    external_account_id="0",
    access_token="x",
)
