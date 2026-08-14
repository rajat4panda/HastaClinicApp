"""
Ad platform adapter — S6.

Mirrors the design of ``app/integrations/payment_gateway.py``: a Protocol
that every provider implements, so the rest of the codebase never imports
a provider SDK directly.

Two responsibilities only:

  list_campaigns()    — pull the current set of campaigns from the provider.
                        We refresh this on each sync so the dashboard names
                        match the provider, not stale snapshots.

  fetch_spend()       — fetch (impressions, clicks, spend) per campaign
                        for a date range, returning one row per
                        (campaign, day).

What the adapter explicitly DOES NOT do
---------------------------------------
- Persist anything. Callers (the sync service) hold the DB session.
- Retry on failure. The Celery task layer owns retry policy.
- Translate spend into INR. We persist the provider's native currency
  and convert at query time if anyone ever needs a cross-currency view.
- Touch the lead table. Click-attribution lives on the Lead row from
  the public intake; the adapter never reads it.

Why list_campaigns is separate from fetch_spend
-----------------------------------------------
Spend rows reference a campaign ID. If we joined the two into a single
endpoint, a new campaign's first day of spend would race against the
campaign metadata write — and we would store spend that points to a
campaign row that does not exist yet (FK violation) or, worse, would
need transactions spanning two providers' API calls. Keeping them
separate lets us write the campaigns row first, then the spend.

Why we model "FixtureProvider" as a real adapter
------------------------------------------------
The Friday demo of S6 might happen before Meta Business app review
completes. A FixtureAdapter is the difference between "demo runs fine
on seeded data" and "demo can't happen". It also makes unit tests
trivial — no network mocks needed.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class AdCampaignRow:
    """One row of campaign metadata returned by an adapter."""
    external_id: str
    name:        str
    status:      str | None = None
    objective:   str | None = None
    adset_id:    str | None = None
    ad_id:       str | None = None


@dataclass(frozen=True)
class AdSpendRow:
    """One row of daily spend returned by an adapter.

    impressions, clicks and spend are all "as the provider reports them"
    for that day. Spend is in the provider's native currency. Decimal,
    not float — we hand this straight to a NUMERIC column.
    """
    external_campaign_id: str
    spend_date:           datetime.date
    impressions:          int
    clicks:               int
    spend:                Decimal
    currency:             str = "INR"


class AdPlatformError(Exception):
    """Raised by adapters on any non-retryable failure. The sync service
    catches this and stores the message into ad_accounts.last_error."""


class AdAuthError(AdPlatformError):
    """Raised when the provider returns 401/403. The sync service uses
    this to flip the account status to AUTH_FAILED so the UI can prompt
    for re-auth without continuing to retry."""


class AdPlatformAdapter(Protocol):
    """
    Interface every ad-platform adapter must satisfy.

    Instances are constructed per-account: an account row plus its
    decrypted credentials are passed to the adapter's factory. The
    adapter holds no DB session and no other state.
    """

    provider_name: str   # "META" | "GOOGLE" | "FIXTURE"

    def list_campaigns(self) -> list[AdCampaignRow]:
        """Return current set of campaigns the account owns. Order is
        not significant. May be empty for a fresh account."""

    def fetch_spend(
        self,
        *,
        since: datetime.date,
        until: datetime.date,
    ) -> list[AdSpendRow]:
        """Return one spend row per (campaign, day) in the inclusive
        range [since, until]. Days with zero spend may be omitted by
        the provider; the sync service treats absence as zero.

        The range is inclusive on both ends. since == until means one
        day. Adapters should refuse a backwards range with a ValueError.
        """
