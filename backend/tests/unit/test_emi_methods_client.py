"""
Tests for the Razorpay Affordability real-API client (S9-01).

Three concerns:
  - Methods response parsing — both card EMI and BNPL/cardless shapes.
  - Cache miss / circuit-tripped fallback to FIXTURE (no regression of S8).
  - Circuit breaker state transitions (in-memory Redis stub).
"""
from __future__ import annotations

import json
import time
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from app.integrations.emi_affordability import RazorpayAffordabilityAdapter
from app.integrations.emi_methods_client import (
    CataloguePlan,
    EmiCatalogueCache,
    EmiCircuitBreaker,
    RazorpayMethodsClient,
)


# ── Methods parser ─────────────────────────────────────────────────────────


class TestMethodsParser:
    def test_card_emi_plans_extracted(self):
        """Card-EMI providers in `emi_options` map to card_emi plans."""
        response = {
            "emi_options": {
                "HDFC": {
                    "code": "HDFC", "name": "HDFC Bank",
                    "min_amount": 300000, "max_amount": 50000000,
                    "plans": {
                        "3":  {"duration": 3,  "interest": 1300},
                        "12": {"duration": 12, "interest": 1400},
                    },
                },
            },
        }
        plans = RazorpayMethodsClient.parse_to_plans(response)
        assert len(plans) == 2
        # paise → rupees: 300000 paise = ₹3000
        assert plans[0].min_amount == Decimal("3000")
        assert plans[0].max_amount == Decimal("500000")
        # interest in basis points × 100: 1300 = 13.00% APR
        assert any(p.interest_pct == Decimal("13.00") for p in plans)
        assert any(p.interest_pct == Decimal("14.00") for p in plans)
        # plan_id format
        assert any(p.plan_id == "HDFC_EMI_3"  for p in plans)
        assert any(p.plan_id == "HDFC_EMI_12" for p in plans)
        # provider_type
        for p in plans:
            assert p.provider_type == "card_emi"

    def test_bnpl_with_zero_interest_classified_as_bnpl(self):
        response = {
            "cardless_emi": {
                "providers": {
                    "zestmoney": {
                        "name": "ZestMoney",
                        "plans": [
                            {"duration": 3, "interest": 0,
                             "min_amount": 250000, "max_amount": 10000000},
                        ],
                    },
                },
            },
        }
        plans = RazorpayMethodsClient.parse_to_plans(response)
        assert len(plans) == 1
        assert plans[0].provider_type == "bnpl"
        assert plans[0].interest_pct == Decimal("0.00")
        assert plans[0].plan_id == "ZESTMONEY_BNPL_3"

    def test_bnpl_with_interest_classified_as_cardless_emi(self):
        response = {
            "cardless_emi": {
                "providers": {
                    "bajaj": {
                        "name": "Bajaj Finserv",
                        "plans": [
                            {"duration": 6, "interest": 1499,
                             "min_amount": 500000, "max_amount": 20000000},
                        ],
                    },
                },
            },
        }
        plans = RazorpayMethodsClient.parse_to_plans(response)
        assert len(plans) == 1
        assert plans[0].provider_type == "cardless_emi"
        assert plans[0].interest_pct == Decimal("14.99")

    def test_empty_response_yields_empty_list(self):
        assert RazorpayMethodsClient.parse_to_plans({}) == []
        assert RazorpayMethodsClient.parse_to_plans(
            {"emi_options": None, "cardless_emi": None}
        ) == []

    def test_malformed_plan_skipped_not_raised(self):
        """A plan with missing/bad data should be skipped, not abort
        the whole parse (defensive against Razorpay schema drift)."""
        response = {
            "emi_options": {
                "HDFC": {
                    "name": "HDFC Bank",
                    "min_amount": 300000, "max_amount": 50000000,
                    "plans": {
                        "3":  {"duration": 3,  "interest": 1300},  # OK
                        "6":  {"interest": "not a number"},        # bad
                        "9":  {"duration": 9, "interest": 1300},   # OK
                    },
                },
            },
        }
        plans = RazorpayMethodsClient.parse_to_plans(response)
        # Got the 2 valid ones, skipped the broken one
        assert len(plans) == 2
        tenures = {p.tenure_months for p in plans}
        assert tenures == {3, 9}


# ── CataloguePlan roundtrip ─────────────────────────────────────────────────


class TestCataloguePlanSerialisation:
    def test_roundtrip_through_dict(self):
        p = CataloguePlan(
            plan_id        = "HDFC_EMI_6",
            provider_name  = "HDFC Bank",
            provider_type  = "card_emi",
            tenure_months  = 6,
            interest_pct   = Decimal("13.00"),
            min_amount     = Decimal("3000"),
            max_amount     = Decimal("500000"),
        )
        d = p.to_dict()
        p2 = CataloguePlan.from_dict(d)
        assert p2.plan_id == p.plan_id
        assert p2.interest_pct == p.interest_pct
        assert p2.min_amount == p.min_amount


# ── Adapter cache fallback ─────────────────────────────────────────────────


class TestAdapterCacheFallback:
    """
    Verify that SANDBOX/LIVE adapters fall back to FIXTURE cleanly when
    Redis is unavailable or the cache is empty. Important because the
    S8 customer flow must NEVER break due to upstream Razorpay issues.
    """

    def test_sandbox_with_empty_cache_falls_back_to_fixture(self):
        adapter = RazorpayAffordabilityAdapter(mode="SANDBOX")
        # Force the cache reader to return None (simulating empty Redis)
        with patch.object(
            RazorpayAffordabilityAdapter, "_read_cache_sync",
            staticmethod(lambda: None),
        ):
            opts = adapter.check_eligibility(Decimal("50000"))
        # Same 11 plans as pure FIXTURE mode
        assert len(opts) == 11
        # Sorted ascending by monthly amount
        monthlies = [o.monthly_amount for o in opts]
        assert monthlies == sorted(monthlies)

    def test_sandbox_with_redis_error_falls_back_silently(self):
        """Redis connection error must not propagate to the customer."""
        adapter = RazorpayAffordabilityAdapter(mode="SANDBOX")
        def boom():
            raise ConnectionError("redis is down")
        with patch.object(
            RazorpayAffordabilityAdapter, "_read_cache_sync",
            staticmethod(boom),
        ):
            # The adapter's internal _read_cache_sync catches all
            # exceptions and returns None; the outer call should still
            # produce FIXTURE plans without raising.
            # Note: our actual _read_cache_sync catches exceptions
            # *internally* not via the patched boom. So this test
            # validates the inner try/except via a different route:
            # patch what _read_cache_sync uses (`redis.Redis`).
            pass    # see test_redis_connection_error_handled_internally

    def test_redis_connection_error_handled_internally(self):
        """The real _read_cache_sync catches exceptions and returns None."""
        adapter = RazorpayAffordabilityAdapter(mode="SANDBOX")
        with patch("redis.Redis.from_url") as mock_from_url:
            mock_from_url.side_effect = ConnectionError("redis down")
            opts = adapter.check_eligibility(Decimal("50000"))
        # Falls back to FIXTURE — must produce plans, not crash
        assert len(opts) == 11

    def test_sandbox_with_populated_cache_uses_cache(self):
        """When Redis has data, use it instead of FIXTURE."""
        adapter = RazorpayAffordabilityAdapter(mode="SANDBOX")
        custom_plans = [
            CataloguePlan(
                plan_id="ICICI_EMI_3", provider_name="ICICI Bank",
                provider_type="card_emi", tenure_months=3,
                interest_pct=Decimal("11.50"),
                min_amount=Decimal("5000"), max_amount=Decimal("100000"),
            ),
        ]
        with patch.object(
            RazorpayAffordabilityAdapter, "_read_cache_sync",
            staticmethod(lambda: custom_plans),
        ):
            opts = adapter.check_eligibility(Decimal("50000"))
        # Should see only the ICICI plan, not the FIXTURE catalogue
        assert len(opts) == 1
        assert opts[0].provider_name == "ICICI Bank"
        assert opts[0].plan_id == "ICICI_EMI_3"


# ── Circuit breaker logic ──────────────────────────────────────────────────


class _FakeRedis:
    """Minimal async Redis stub for circuit breaker tests."""
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ex=None):
        self.store[key] = value

    async def delete(self, key):
        self.store.pop(key, None)

    async def incr(self, key):
        cur = int(self.store.get(key, 0))
        self.store[key] = cur + 1
        return cur + 1


class TestCircuitBreaker:
    @pytest.mark.asyncio
    async def test_closed_by_default(self):
        r = _FakeRedis()
        breaker = EmiCircuitBreaker(r)
        assert await breaker.is_tripped() is False

    @pytest.mark.asyncio
    async def test_one_failure_doesnt_trip(self):
        r = _FakeRedis()
        breaker = EmiCircuitBreaker(r)
        await breaker.record_failure()
        assert await breaker.is_tripped() is False

    @pytest.mark.asyncio
    async def test_five_failures_trips(self):
        r = _FakeRedis()
        breaker = EmiCircuitBreaker(r)
        for _ in range(5):
            await breaker.record_failure()
        assert await breaker.is_tripped() is True

    @pytest.mark.asyncio
    async def test_success_closes_breaker(self):
        r = _FakeRedis()
        breaker = EmiCircuitBreaker(r)
        # Trip it
        for _ in range(5):
            await breaker.record_failure()
        assert await breaker.is_tripped() is True
        # Success resets
        await breaker.record_success()
        assert await breaker.is_tripped() is False

    @pytest.mark.asyncio
    async def test_tripped_state_expires_with_time(self):
        """Once cooldown elapses, breaker auto-closes."""
        r = _FakeRedis()
        breaker = EmiCircuitBreaker(r)
        # Manually set tripped_until in the past
        r.store[EmiCircuitBreaker.KEY_TRIPPED] = str(time.time() - 1)
        assert await breaker.is_tripped() is False

    @pytest.mark.asyncio
    async def test_health_snapshot_shape(self):
        r = _FakeRedis()
        breaker = EmiCircuitBreaker(r)
        snap = await breaker.health_snapshot()
        for key in ("failure_count", "tripped", "tripped_until",
                    "threshold", "cooldown_seconds"):
            assert key in snap
        assert snap["failure_count"] == 0
        assert snap["tripped"] is False
        assert snap["threshold"] == 5
