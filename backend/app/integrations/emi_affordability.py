"""
Razorpay Affordability adapter — S8.

The Affordability suite is Razorpay's product line for EMI, BNPL, and
cardless EMI. It exposes two relevant REST surfaces:

  GET  /v1/payments/affordability/{order_id}
       → eligibility check for a created order; returns available
         payment methods (cards-with-EMI, BNPL providers, etc.)

  GET  /v1/methods?key_id=...
       → catalogue of providers + plan_ids the merchant is enabled for.

For S8 we deliberately stop short of production:
  - The sandbox catalogue is hardcoded as a deterministic fallback
    (FixturePlans), letting the entire customer-facing flow be
    demonstrated end-to-end without waiting on Razorpay's KYC.
  - Real Affordability API calls are gated behind EMI_PROVIDER_MODE.
    The mode defaults to FIXTURE in dev and FIXTURE in prod until the
    KYC clears (then we flip to SANDBOX, then LIVE after a pilot week).

What we get from this adapter:
  - check_eligibility(amount_paise) -> list[EmiOption]
    A list of available tenures + monthly amounts + provider names for
    a given amount. We compute monthly amount client-side using the
    bank's nominal rate (sandbox = uniform 12% APR; LIVE = bank-specific
    rates from the Razorpay catalogue).
  - format_for_checkout(emi_option) -> dict
    Razorpay Checkout config bag — the field shapes are precise and
    documented at https://razorpay.com/docs/payments/payment-methods/
        emi/integration/standard/
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

logger = logging.getLogger(__name__)


# ── Mode resolution ─────────────────────────────────────────────────────────


EmiMode = Literal["FIXTURE", "SANDBOX", "LIVE", "DISABLED"]


def _resolve_mode() -> EmiMode:
    """
    EMI_PROVIDER_MODE env var drives behaviour:
      FIXTURE   — deterministic local plans, no Razorpay call. (dev default)
      SANDBOX   — call Affordability test endpoints.
      LIVE      — call Affordability production endpoints.
      DISABLED  — short-circuit; check_eligibility returns [].

    EMI_ENABLED=false short-circuits to DISABLED regardless of mode.
    """
    if os.getenv("EMI_ENABLED", "true").lower() not in ("true", "1", "yes"):
        return "DISABLED"
    mode = os.getenv("EMI_PROVIDER_MODE", "FIXTURE").upper()
    if mode not in ("FIXTURE", "SANDBOX", "LIVE", "DISABLED"):
        logger.warning("Unknown EMI_PROVIDER_MODE=%s, defaulting to FIXTURE", mode)
        return "FIXTURE"
    return mode  # type: ignore[return-value]


# ── Data classes ────────────────────────────────────────────────────────────


@dataclass
class EmiOption:
    """One row the customer sees on the accept page."""
    plan_id:           str
    provider_name:     str         # "HDFC Bank", "Bajaj Finserv", etc.
    provider_type:     str         # "card_emi" | "bnpl" | "cardless_emi"
    tenure_months:     int
    interest_pct:      Decimal     # nominal APR
    monthly_amount:    Decimal     # ₹ per month
    total_payable:     Decimal     # tenure × monthly_amount
    extra_cost:        Decimal     # total_payable - principal
    min_amount:        Decimal     # principal floor for eligibility
    max_amount:        Decimal     # principal ceiling

    def as_dict(self) -> dict:
        return {
            "plan_id":        self.plan_id,
            "provider_name":  self.provider_name,
            "provider_type":  self.provider_type,
            "tenure_months":  self.tenure_months,
            "interest_pct":   str(self.interest_pct),
            "monthly_amount": str(self.monthly_amount),
            "total_payable":  str(self.total_payable),
            "extra_cost":     str(self.extra_cost),
            "min_amount":     str(self.min_amount),
            "max_amount":     str(self.max_amount),
        }


# ── EMI math ────────────────────────────────────────────────────────────────


def _emi_monthly(principal: Decimal, rate_pct: Decimal,
                  tenure_months: int) -> Decimal:
    """
    Standard EMI formula:
        EMI = P × r × (1 + r)^n / ((1 + r)^n − 1)

    where r is the monthly interest rate (annual / 12 / 100) and n is
    the tenure in months.

    Returns the monthly amount, quantized to 2 dp HALF_UP.

    Edge case: when interest is 0 (no-cost EMI), this reduces to
    EMI = P / n exactly.
    """
    if tenure_months <= 0:
        raise ValueError("tenure_months must be positive")
    if rate_pct == 0:
        monthly = principal / Decimal(tenure_months)
    else:
        r = rate_pct / Decimal(12) / Decimal(100)
        # (1+r)^n done in Decimal-friendly way via repeated multiply for
        # small n (we never exceed 24 months in practice).
        compound = Decimal(1)
        for _ in range(tenure_months):
            compound = compound * (Decimal(1) + r)
        numerator = principal * r * compound
        denominator = compound - Decimal(1)
        monthly = numerator / denominator
    return monthly.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# ── Fixture plan catalogue (sandbox-grade deterministic source) ─────────────
#
# Mirrors a realistic Indian card-EMI offering across major issuers. Each
# row says: this provider supports this tenure at this APR for principals
# between min and max. The customer sees one row per tenure per eligible
# provider; for S8 we surface up to 3 best-monthly rows.


@dataclass
class _FixturePlan:
    plan_id:        str
    provider_name:  str
    provider_type:  str
    tenure_months:  int
    interest_pct:   Decimal
    min_amount:     Decimal
    max_amount:     Decimal


_FIXTURE_PLANS: list[_FixturePlan] = [
    # HDFC card EMI — classic 3/6/9/12 month
    _FixturePlan("HDFC_EMI_3",  "HDFC Bank",   "card_emi",  3,  Decimal("12.00"),
                 Decimal("3000"),   Decimal("500000")),
    _FixturePlan("HDFC_EMI_6",  "HDFC Bank",   "card_emi",  6,  Decimal("12.00"),
                 Decimal("3000"),   Decimal("500000")),
    _FixturePlan("HDFC_EMI_9",  "HDFC Bank",   "card_emi",  9,  Decimal("13.00"),
                 Decimal("5000"),   Decimal("500000")),
    _FixturePlan("HDFC_EMI_12", "HDFC Bank",   "card_emi", 12,  Decimal("13.00"),
                 Decimal("5000"),   Decimal("500000")),
    # SBI EMI
    _FixturePlan("SBI_EMI_3",   "SBI Cards",   "card_emi",  3,  Decimal("13.50"),
                 Decimal("3000"),   Decimal("300000")),
    _FixturePlan("SBI_EMI_6",   "SBI Cards",   "card_emi",  6,  Decimal("13.50"),
                 Decimal("3000"),   Decimal("300000")),
    _FixturePlan("SBI_EMI_12",  "SBI Cards",   "card_emi", 12,  Decimal("14.00"),
                 Decimal("5000"),   Decimal("300000")),
    # Bajaj Finserv cardless EMI
    _FixturePlan("BAJAJ_3",     "Bajaj Finserv", "cardless_emi", 3,  Decimal("14.99"),
                 Decimal("5000"),   Decimal("200000")),
    _FixturePlan("BAJAJ_6",     "Bajaj Finserv", "cardless_emi", 6,  Decimal("14.99"),
                 Decimal("5000"),   Decimal("200000")),
    _FixturePlan("BAJAJ_12",    "Bajaj Finserv", "cardless_emi", 12, Decimal("15.99"),
                 Decimal("5000"),   Decimal("200000")),
    # Zest BNPL — short tenure, no interest
    _FixturePlan("ZEST_BNPL_3", "ZestMoney",   "bnpl",      3,  Decimal("0"),
                 Decimal("2500"),   Decimal("100000")),
]


# ── Adapter ─────────────────────────────────────────────────────────────────


class RazorpayAffordabilityAdapter:
    """
    Affordability adapter with three modes. Public methods are pure
    (no network) when mode=FIXTURE, making them safe for unit tests.
    """

    def __init__(self, mode: EmiMode | None = None) -> None:
        self.mode: EmiMode = mode or _resolve_mode()
        logger.info("EMI adapter initialised in %s mode", self.mode)

    @property
    def enabled(self) -> bool:
        return self.mode != "DISABLED"

    def check_eligibility(self, amount: Decimal) -> list[EmiOption]:
        """
        Return the EMI options available for a given principal amount.

        Strategy depends on mode:

          FIXTURE  — pure local computation from _FIXTURE_PLANS.

          SANDBOX  — Redis-cached catalogue if available, FIXTURE
          LIVE       fallback if Redis empty or the circuit breaker
                     is open. Refresh is owned by a Celery beat job
                     (see app/tasks/emi_tasks.py), NOT by this hot
                     path — we never call Razorpay during a customer
                     request.

          DISABLED — empty list, EMI UI hides itself.
        """
        if self.mode == "DISABLED":
            return []

        if self.mode in ("SANDBOX", "LIVE"):
            cached_plans = self._read_cache_sync()
            if cached_plans is not None:
                return self._compute_options(cached_plans, amount)
            # Cache miss — log once per process and fall through to
            # FIXTURE. The Beat task will populate the cache.
            logger.warning(
                "EMI catalogue cache miss (mode=%s). Serving FIXTURE "
                "until Celery beat job populates the cache.",
                self.mode,
            )

        return self._fixture_options(amount)

    @staticmethod
    def _read_cache_sync() -> list | None:
        """
        Synchronous Redis read for the hot path. We use the sync Redis
        client here because check_eligibility is called from the public
        endpoint handler which is async, but the cache read happens
        inside a sync function for testability + simplicity.

        Returns a list of CataloguePlan-shaped objects, or None on miss.
        """
        try:
            from app.integrations.emi_methods_client import CataloguePlan
            from app.core.config import settings
            import redis, json
            r = redis.Redis.from_url(
                settings.REDIS_URL or "redis://redis:6379/0",
                decode_responses=True,
            )
            raw = r.get("emi:methods_catalogue")
            if not raw:
                return None
            return [CataloguePlan.from_dict(d) for d in json.loads(raw)]
        except Exception as e:
            logger.warning("EMI cache read failed: %s — using FIXTURE", e)
            return None

    @staticmethod
    def _compute_options(plans, amount: Decimal) -> list[EmiOption]:
        """
        Apply min/max filters + EMI math against a plan list.

        Shared between FIXTURE and SANDBOX/LIVE paths — the plan
        shape is identical (CataloguePlan and _FixturePlan have the
        same field set).
        """
        out: list[EmiOption] = []
        for p in plans:
            if amount < p.min_amount or amount > p.max_amount:
                continue
            monthly = _emi_monthly(amount, p.interest_pct, p.tenure_months)
            total   = (monthly * Decimal(p.tenure_months)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP,
            )
            if p.interest_pct == 0:
                total = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                extra = Decimal("0.00")
            else:
                extra = (total - amount).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP,
                )
            out.append(EmiOption(
                plan_id        = p.plan_id,
                provider_name  = p.provider_name,
                provider_type  = p.provider_type,
                tenure_months  = p.tenure_months,
                interest_pct   = p.interest_pct,
                monthly_amount = monthly,
                total_payable  = total,
                extra_cost     = extra,
                min_amount     = p.min_amount,
                max_amount     = p.max_amount,
            ))
        out.sort(key=lambda o: (o.monthly_amount, o.tenure_months))
        return out

    @classmethod
    def _fixture_options(cls, amount: Decimal) -> list[EmiOption]:
        """Apply min/max filters + EMI math to the bundled fixture catalogue."""
        return cls._compute_options(_FIXTURE_PLANS, amount)

    def find_plan(self, plan_id: str, amount: Decimal) -> EmiOption | None:
        """Re-derive a specific plan for verification on POST."""
        for opt in self.check_eligibility(amount):
            if opt.plan_id == plan_id:
                return opt
        return None


# Module-level default instance — services import this rather than
# constructing their own, so a process-wide mode switch via env var
# Just Works.
default_emi_adapter = RazorpayAffordabilityAdapter()
