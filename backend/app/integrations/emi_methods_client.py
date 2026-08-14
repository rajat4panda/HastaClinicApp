"""
Razorpay Affordability Methods client — S9-01.

Wraps the `/v1/methods` REST endpoint which returns the merchant's
enabled payment methods after KYC. The catalogue we want lives inside
the response under `emi_options.{providerCode}` (card EMI) and
`cardless_emi.providers` (BNPL / cardless).

We deliberately do NOT call Razorpay on every customer page-load:
  - The catalogue changes maybe once a quarter (when new banks come
    online or rates change). Per-request fetching wastes latency.
  - Razorpay rate-limits this endpoint generously but not infinitely.
  - One outage at Razorpay shouldn't take down our customer flow.

So: a daily Celery beat job (S9-02) refreshes the cache in Redis.
Per-request code does a Redis lookup and a local EMI math computation.

Circuit breaker behaviour:
  - Each failed HTTP fetch increments a Redis counter.
  - After CIRCUIT_TRIP_THRESHOLD consecutive failures the breaker
    trips: subsequent reads fall back to FIXTURE for
    CIRCUIT_COOLDOWN_SECONDS, regardless of EMI_PROVIDER_MODE.
  - One successful fetch resets the counter and closes the breaker.

Redis keys:
  emi:methods_catalogue        → JSON list of EmiOption dicts
  emi:methods_fetched_at       → ISO timestamp of last success
  emi:circuit:failure_count    → int
  emi:circuit:tripped_until    → epoch seconds (absent if closed)
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


# ── Constants ──────────────────────────────────────────────────────────────


# How many failed fetches in a row before the breaker trips
CIRCUIT_TRIP_THRESHOLD = 5
# How long the breaker stays open (during which we serve FIXTURE)
CIRCUIT_COOLDOWN_SECONDS = 300
# Catalogue TTL — refreshes overwrite the cache, but if Beat is delayed
# the cache lives this long.
CATALOGUE_TTL_SECONDS = 60 * 60 * 24 * 2  # 2 days


# Razorpay base URLs by environment
def _razorpay_base() -> str:
    if settings.EMI_PROVIDER_MODE == "LIVE":
        return "https://api.razorpay.com/v1"
    return "https://api.razorpay.com/v1"  # sandbox uses the same host;
                                          # only the keys differ


# ── Data class ─────────────────────────────────────────────────────────────


@dataclass
class CataloguePlan:
    """
    A single plan row as derived from the Razorpay Methods response.
    Maps onto the same shape our _FixturePlan uses so downstream
    eligibility logic doesn't need to branch on source.
    """
    plan_id:        str
    provider_name:  str
    provider_type:  str          # "card_emi" | "bnpl" | "cardless_emi"
    tenure_months:  int
    interest_pct:   Decimal
    min_amount:     Decimal
    max_amount:     Decimal

    def to_dict(self) -> dict:
        return {
            "plan_id":        self.plan_id,
            "provider_name":  self.provider_name,
            "provider_type":  self.provider_type,
            "tenure_months":  self.tenure_months,
            "interest_pct":   str(self.interest_pct),
            "min_amount":     str(self.min_amount),
            "max_amount":     str(self.max_amount),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "CataloguePlan":
        return cls(
            plan_id        = d["plan_id"],
            provider_name  = d["provider_name"],
            provider_type  = d["provider_type"],
            tenure_months  = int(d["tenure_months"]),
            interest_pct   = Decimal(d["interest_pct"]),
            min_amount     = Decimal(d["min_amount"]),
            max_amount     = Decimal(d["max_amount"]),
        )


# ── HTTP client ────────────────────────────────────────────────────────────


class RazorpayMethodsClient:
    """
    Synchronous wrapper around the `/v1/methods` endpoint.

    Synchronous because:
      - Called once a day by a Celery beat task, not from the request hot path.
      - Per-request code reads from Redis, never calls this directly.
      - Avoids httpx async-pool noise for a once-daily job.
    """

    TIMEOUT_SECONDS = 10.0

    def __init__(self) -> None:
        self.base    = _razorpay_base()
        self.key_id  = settings.RAZORPAY_KEY_ID
        self.secret  = settings.RAZORPAY_KEY_SECRET

    def fetch_methods(self) -> dict[str, Any]:
        """
        GET /v1/methods — returns the merchant's enabled methods.

        Razorpay accepts the key_id as a query param for this endpoint
        but Basic auth (key_id:secret) is the safer pattern; secret
        verification confirms the key actually belongs to us.

        Raises httpx.HTTPError on transport failure or non-2xx response.
        """
        url = f"{self.base}/methods"
        with httpx.Client(timeout=self.TIMEOUT_SECONDS) as client:
            resp = client.get(
                url,
                auth=(self.key_id, self.secret),
                params={"key_id": self.key_id},
            )
            resp.raise_for_status()
            return resp.json()

    @staticmethod
    def parse_to_plans(methods_response: dict[str, Any]) -> list[CataloguePlan]:
        """
        Translate the Razorpay Methods response into our internal
        CataloguePlan shape. The Methods response structure (as of
        Affordability v1, May 2026):

        ```
        {
          "emi_options": {                         ← card EMI
            "HDFC": {
              "code": "HDFC",
              "name": "HDFC Bank",
              "plans": {
                "3":  { "duration": 3,  "interest": 1300, ... },
                "6":  { "duration": 6,  "interest": 1300, ... },
                ...
              },
              "min_amount": 300000,                ← paise!
              ...
            },
            ...
          },
          "cardless_emi": {                        ← cardless / BNPL
            "providers": {
              "bajaj":  { "name": "Bajaj Finserv", ... },
              "zestmoney": { ... }
            }
          }
        }
        ```

        Two normalisations:
          - "interest" is in basis points × 100 (1300 = 13.00% APR).
          - "min_amount" is in paise — we convert to rupees Decimal.
        """
        plans: list[CataloguePlan] = []

        # ── Card EMI ──────────────────────────────────────────────────────
        for provider_code, provider_data in (
            methods_response.get("emi_options") or {}
        ).items():
            provider_name = provider_data.get("name") or provider_code
            min_amt = Decimal(provider_data.get("min_amount", 0)) / Decimal(100)
            max_amt = Decimal(provider_data.get("max_amount", 50000000)) / Decimal(100)
            for tenure_str, plan_data in (provider_data.get("plans") or {}).items():
                try:
                    tenure = int(plan_data.get("duration", tenure_str))
                    interest_bps = Decimal(plan_data.get("interest", 0))
                    # Razorpay sends interest as basis-points × 100
                    # e.g. 1300 → 13.00% APR. Divide by 100 to get %.
                    interest_pct = (interest_bps / Decimal(100)).quantize(
                        Decimal("0.01")
                    )
                    plans.append(CataloguePlan(
                        plan_id        = f"{provider_code}_EMI_{tenure}",
                        provider_name  = provider_name,
                        provider_type  = "card_emi",
                        tenure_months  = tenure,
                        interest_pct   = interest_pct,
                        min_amount     = min_amt,
                        max_amount     = max_amt,
                    ))
                except (KeyError, ValueError, TypeError, ArithmeticError) as e:
                    logger.warning(
                        "Skipping malformed EMI plan %s/%s: %s",
                        provider_code, tenure_str, e,
                    )

        # ── Cardless EMI / BNPL ──────────────────────────────────────────
        cardless = methods_response.get("cardless_emi") or {}
        for prov_code, prov_data in (cardless.get("providers") or {}).items():
            prov_name = prov_data.get("name") or prov_code
            # BNPL providers report tenures + rates inline; structure
            # varies a little by provider. Defensive parsing.
            for plan_data in (prov_data.get("plans") or []):
                try:
                    tenure = int(plan_data.get("duration", 0))
                    if tenure <= 0: continue
                    interest_bps = Decimal(plan_data.get("interest", 0))
                    interest_pct = (interest_bps / Decimal(100)).quantize(
                        Decimal("0.01")
                    )
                    min_amt = Decimal(plan_data.get("min_amount", 0)) / Decimal(100)
                    max_amt = (
                        Decimal(plan_data.get("max_amount", 5000000)) / Decimal(100)
                    )
                    plans.append(CataloguePlan(
                        plan_id        = f"{prov_code.upper()}_BNPL_{tenure}",
                        provider_name  = prov_name,
                        provider_type  = (
                            "bnpl" if interest_pct == 0 else "cardless_emi"
                        ),
                        tenure_months  = tenure,
                        interest_pct   = interest_pct,
                        min_amount     = min_amt,
                        max_amount     = max_amt,
                    ))
                except (KeyError, ValueError, TypeError, ArithmeticError) as e:
                    logger.warning(
                        "Skipping malformed BNPL plan %s: %s", prov_code, e,
                    )

        return plans


# ── Circuit breaker (Redis-backed) ─────────────────────────────────────────


class EmiCircuitBreaker:
    """
    Cross-process circuit breaker for the Razorpay Methods fetch.

    We don't use a fancy library because the only thing we're protecting
    is the daily refresh job — failure modes are limited. The breaker is
    *informational* for the customer path: when tripped, the API hands
    out cached/FIXTURE plans instead of trying to refresh mid-request.

    The actual breaker check happens BEFORE the network call — see
    `record_failure` / `record_success` / `is_tripped`.
    """
    KEY_FAILURES = "emi:circuit:failure_count"
    KEY_TRIPPED  = "emi:circuit:tripped_until"

    def __init__(self, redis_client) -> None:
        self.redis = redis_client

    async def is_tripped(self) -> bool:
        until = await self.redis.get(self.KEY_TRIPPED)
        if not until:
            return False
        try:
            return float(until) > time.time()
        except ValueError:
            return False

    async def record_success(self) -> None:
        # Reset the failure counter and clear any open breaker.
        await self.redis.delete(self.KEY_FAILURES)
        await self.redis.delete(self.KEY_TRIPPED)

    async def record_failure(self) -> int:
        """Returns the new failure count. Trips the breaker if threshold hit."""
        count_raw = await self.redis.incr(self.KEY_FAILURES)
        count = int(count_raw)
        if count >= CIRCUIT_TRIP_THRESHOLD:
            await self.redis.set(
                self.KEY_TRIPPED,
                str(time.time() + CIRCUIT_COOLDOWN_SECONDS),
                ex=CIRCUIT_COOLDOWN_SECONDS + 60,
            )
            logger.error(
                "EMI circuit tripped after %d consecutive failures. "
                "Cooldown %ds.",
                count, CIRCUIT_COOLDOWN_SECONDS,
            )
        return count

    async def health_snapshot(self) -> dict[str, Any]:
        """For the admin /emi/health endpoint."""
        failures = await self.redis.get(self.KEY_FAILURES)
        tripped  = await self.redis.get(self.KEY_TRIPPED)
        tripped_until = None
        if tripped:
            try:
                ts = float(tripped)
                if ts > time.time():
                    tripped_until = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
            except ValueError:
                pass
        return {
            "failure_count": int(failures) if failures else 0,
            "tripped":       tripped_until is not None,
            "tripped_until": tripped_until,
            "threshold":     CIRCUIT_TRIP_THRESHOLD,
            "cooldown_seconds": CIRCUIT_COOLDOWN_SECONDS,
        }


# ── Catalogue cache (Redis) ────────────────────────────────────────────────


class EmiCatalogueCache:
    """
    Redis cache of the Razorpay Methods catalogue.

    Stored as a single JSON document under one key. The list isn't huge
    (10-30 plans typically) and reading it whole on every request is
    cheaper than per-plan keys.
    """
    KEY_CATALOGUE = "emi:methods_catalogue"
    KEY_FETCHED   = "emi:methods_fetched_at"

    def __init__(self, redis_client) -> None:
        self.redis = redis_client

    async def get(self) -> list[CataloguePlan] | None:
        raw = await self.redis.get(self.KEY_CATALOGUE)
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return [CataloguePlan.from_dict(d) for d in data]
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            logger.warning("Corrupt EMI catalogue in Redis: %s", e)
            return None

    async def put(self, plans: list[CataloguePlan]) -> None:
        await self.redis.set(
            self.KEY_CATALOGUE,
            json.dumps([p.to_dict() for p in plans]),
            ex=CATALOGUE_TTL_SECONDS,
        )
        await self.redis.set(
            self.KEY_FETCHED,
            datetime.now(timezone.utc).isoformat(),
            ex=CATALOGUE_TTL_SECONDS,
        )
        logger.info("EMI catalogue cached: %d plans", len(plans))

    async def fetched_at(self) -> str | None:
        raw = await self.redis.get(self.KEY_FETCHED)
        if not raw:
            return None
        return raw.decode() if isinstance(raw, bytes) else raw
