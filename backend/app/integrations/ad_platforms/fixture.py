"""
Fixture adapter — S6.

Deterministic, in-memory implementation of the AdPlatformAdapter
Protocol. Two use cases:

  1. Unit and integration tests. No HTTP mocks needed; everything is
     pure Python with a seeded RNG so test assertions can be exact.

  2. The Friday demo of S6 when real Meta / Google credentials are not
     yet provisioned. An ad_account with status=FIXTURE routes here and
     the rest of the system behaves identically — sync writes rows,
     analytics aggregates them, dashboards render.

Determinism
-----------
The fixture seeds an RNG with ``hash(external_account_id)`` so the same
fixture account always produces the same numbers. This matters for tests
(no flakes) and for demo continuity (the same campaign shows the same
trajectory across demo sessions).

Campaign catalogue
------------------
A small fixed set of three campaigns, chosen so the dashboard looks
realistic in screenshots:

  brand_awareness_2025         (high impressions, modest spend)
  laser_promo_summer_2025      (mid-range, good conversion intent)
  weight_loss_lookalike        (low volume, high spend per click)

The names match what a clinic's actual UTM strings would carry, so the
fixture-mode dashboard reconciles to leads created with matching utm_campaign.
"""
from __future__ import annotations

import datetime
import random
from decimal import Decimal

from . import (
    AdCampaignRow,
    AdPlatformAdapter,
    AdSpendRow,
)


# Three canonical fixture campaigns. The external IDs are stable so the
# unique constraint on (account, external_campaign_id) does not blow up
# on re-runs.
_FIXTURE_CAMPAIGNS: list[AdCampaignRow] = [
    AdCampaignRow(
        external_id="fixture-1001",
        name="brand_awareness_2025",
        status="ACTIVE",
        objective="REACH",
    ),
    AdCampaignRow(
        external_id="fixture-1002",
        name="laser_promo_summer_2025",
        status="ACTIVE",
        objective="LEAD_GENERATION",
    ),
    AdCampaignRow(
        external_id="fixture-1003",
        name="weight_loss_lookalike",
        status="ACTIVE",
        objective="CONVERSIONS",
    ),
]


# Per-campaign daily spend profile. These are MEAN values; the actual
# fixture rolls a small noise factor around them so a 30-day view does
# not look like a flat line.
_PROFILE: dict[str, dict[str, float]] = {
    "fixture-1001": {"spend_mean":  450.0, "impressions_per_rupee": 38, "ctr": 0.012},
    "fixture-1002": {"spend_mean": 1800.0, "impressions_per_rupee": 22, "ctr": 0.034},
    "fixture-1003": {"spend_mean":  920.0, "impressions_per_rupee": 14, "ctr": 0.021},
}


class FixtureAdapter:
    """In-memory fixture adapter. Honours the AdPlatformAdapter Protocol."""

    provider_name = "FIXTURE"

    def __init__(self, external_account_id: str) -> None:
        # Seed the RNG with the account ID so the same account always
        # produces the same numbers. We DO NOT seed at module import
        # time — that would couple every adapter instance to a global RNG.
        self._rng = random.Random(hash(external_account_id) & 0xFFFFFFFF)
        self._external_account_id = external_account_id

    # ── Protocol methods ─────────────────────────────────────────────────────

    def list_campaigns(self) -> list[AdCampaignRow]:
        return list(_FIXTURE_CAMPAIGNS)

    def fetch_spend(
        self,
        *,
        since: datetime.date,
        until: datetime.date,
    ) -> list[AdSpendRow]:
        if until < since:
            raise ValueError(f"until ({until}) precedes since ({since})")

        # Generate (campaign × day) rows.
        rows: list[AdSpendRow] = []
        day = since
        while day <= until:
            for campaign in _FIXTURE_CAMPAIGNS:
                profile = _PROFILE[campaign.external_id]
                # Noise: ±25% around the mean for the day.
                noise   = 1.0 + (self._rng.uniform(-0.25, 0.25))
                spend_f = profile["spend_mean"] * noise
                impressions = int(spend_f * profile["impressions_per_rupee"])
                clicks      = int(impressions * profile["ctr"])

                rows.append(AdSpendRow(
                    external_campaign_id=campaign.external_id,
                    spend_date=day,
                    impressions=impressions,
                    clicks=clicks,
                    spend=Decimal(f"{spend_f:.2f}"),
                    currency="INR",
                ))
            day += datetime.timedelta(days=1)
        return rows


# Quiet type check that this concrete class satisfies the Protocol.
_: AdPlatformAdapter = FixtureAdapter("smoke-test")   # type: ignore[assignment]
