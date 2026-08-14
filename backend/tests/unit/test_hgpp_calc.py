"""
Unit tests for hgpp_calc — S31.

The gold values come from the actual workbook
(HGPP_HASTA-Incentive-FullYear-2026-27 V1.0). Two rows in the shipped
file had real data; both are reproduced here as regression anchors:

  Dr Akshara, Apr-2026: consults 60, conv 55%, repeats 25, reviews 15,
    videos 2 → base 10,000 + conv 3,000 + repeat 2,250 + reviews 1,500
    + videos 1,000 = 17,750 take-home / 7,750 incentive.
  Dr Sooraj, Jul-2026: collected 40,072 (below first revenue slab),
    5 procedures → base 35,000 + 1,250 = 36,250 / 1,250.
"""
from decimal import Decimal

import pytest

from app.services.hgpp_calc import (
    MonthFacts,
    RateCardConfig,
    Slab,
    compute_month,
    default_rate_card_jsonb,
    gated_slab_lookup,
    slab_lookup,
)

D = Decimal
CFG = RateCardConfig.from_jsonb(default_rate_card_jsonb())


# ─── slab_lookup: Excel LOOKUP semantics ────────────────────────────────────

class TestSlabLookup:
    SLABS = (
        Slab(D("500000"), D("5000")),
        Slab(D("700000"), D("15000")),
        Slab(D("1000000"), D("25000")),
        Slab(D("1300000"), D("30000")),
        Slab(D("1600000"), D("35000")),
    )

    def test_below_first_threshold_is_zero(self):
        # Excel: LOOKUP → #N/A → IFERROR → 0
        assert slab_lookup(D("499999.99"), self.SLABS) == 0
        assert slab_lookup(D("0"), self.SLABS) == 0
        assert slab_lookup(D("40072"), self.SLABS) == 0  # Dr Sooraj Jul-26

    def test_exact_threshold_hits_that_slab(self):
        assert slab_lookup(D("500000"), self.SLABS) == D("5000")
        assert slab_lookup(D("1600000"), self.SLABS) == D("35000")

    def test_between_thresholds_takes_lower(self):
        assert slab_lookup(D("699999"), self.SLABS) == D("5000")
        assert slab_lookup(D("999999"), self.SLABS) == D("15000")

    def test_above_top_threshold_takes_top(self):
        assert slab_lookup(D("99999999"), self.SLABS) == D("35000")

    def test_empty_table_is_zero(self):
        assert slab_lookup(D("1000000"), ()) == 0

    def test_unsorted_input_is_sorted_defensively(self):
        shuffled = (self.SLABS[3], self.SLABS[0], self.SLABS[4],
                    self.SLABS[1], self.SLABS[2])
        assert slab_lookup(D("800000"), shuffled) == D("15000")


# ─── Gates ──────────────────────────────────────────────────────────────────

class TestGates:
    CONV = (Slab(D("0.5"), D("3000")), Slab(D("0.6"), D("5000")),
            Slab(D("0.7"), D("8000")), Slab(D("0.8"), D("10000")))

    def test_gate_not_met_zeroes_even_top_slab(self):
        # 29 consults < 30 → 0 even at 90% conversion
        assert gated_slab_lookup(D("0.9"), self.CONV, D("29"), D("30")) == 0

    def test_gate_exactly_met_pays(self):
        assert gated_slab_lookup(D("0.9"), self.CONV, D("30"), D("30")) == D("10000")

    def test_gate_met_but_value_below_first_slab(self):
        assert gated_slab_lookup(D("0.49"), self.CONV, D("100"), D("30")) == 0


# ─── compute_month: full rows against the workbook ─────────────────────────

class TestComputeMonthWorkbookGold:
    def test_dr_akshara_apr_2026(self):
        facts = MonthFacts(
            collected=D("0"), packages_done=0, procedures_done=0,
            consults_seen=60, conversion_pct=D("0.55"), repeat_patients=25,
            google_reviews=15, videos=2, camps=0,
            satisfaction_pct=D("0"), responses=0,
        )
        e = compute_month(facts, D("10000"), CFG)
        assert e.conversion_bonus == D("3000")   # 0.55 → 0.5 slab
        assert e.repeat_incentive == D("2250")   # 25 × 90
        assert e.reviews_incentive == D("1500")  # 15 × 100
        assert e.videos_incentive == D("1000")   # 2 × 500
        assert e.quality_bonus == 0              # responses 0 < 10 gate
        assert e.total_take_home == D("17750")
        assert e.incentive_only == D("7750")

    def test_dr_sooraj_jul_2026(self):
        facts = MonthFacts(collected=D("40072"), procedures_done=5)
        e = compute_month(facts, D("35000"), CFG)
        assert e.revenue_bonus == 0              # below ₹5L slab
        assert e.procedure_incentive == D("1250")
        assert e.total_take_home == D("36250")
        assert e.incentive_only == D("1250")

    def test_all_components_together(self):
        facts = MonthFacts(
            collected=D("1050000"), packages_done=3, procedures_done=10,
            consults_seen=40, conversion_pct=D("0.72"), repeat_patients=8,
            google_reviews=6, videos=4, camps=1,
            satisfaction_pct=D("0.93"), responses=12,
        )
        e = compute_month(facts, D("35000"), CFG)
        assert e.revenue_bonus == D("25000")      # ≥ 10L slab
        assert e.conversion_bonus == D("8000")    # 0.72 → 0.7 slab, gate met
        assert e.package_incentive == D("1050")
        assert e.procedure_incentive == D("2500")
        assert e.repeat_incentive == D("720")
        assert e.reviews_incentive == D("600")
        assert e.videos_incentive == D("2000")
        assert e.camps_incentive == D("5000")
        assert e.quality_bonus == D("5000")       # 0.93 → 0.9 slab, gate met
        assert e.total_take_home == D("35000") + D("49870")
        assert e.incentive_only == D("49870")

    def test_zero_month_is_base_only(self):
        e = compute_month(MonthFacts(), D("35000"), CFG)
        assert e.total_take_home == D("35000")
        assert e.incentive_only == 0


# ─── Config round-trip ──────────────────────────────────────────────────────

class TestConfigParsing:
    def test_default_template_parses(self):
        cfg = RateCardConfig.from_jsonb(default_rate_card_jsonb())
        assert cfg.per_package == D("350")
        assert len(cfg.revenue_slabs) == 5
        assert cfg.min_consults_for_conversion == D("30")

    def test_partial_config_falls_back_to_defaults(self):
        cfg = RateCardConfig.from_jsonb({"unit_rates": {"per_procedure": 400}})
        assert cfg.per_procedure == D("400")
        assert cfg.per_package == D("350")       # default kept
        assert cfg.revenue_slabs == ()           # no slabs → all lookups 0

    def test_empty_config_is_all_defaults(self):
        cfg = RateCardConfig.from_jsonb({})
        assert cfg.per_video == D("500")
