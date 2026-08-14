"""
HGPP (HASTA Growth & Performance Plan) — pure calculation module. S31-01.

Transcribes the "HGPP_HASTA-Incentive-FullYear" workbook's formulas into
pure Python. No ORM imports — unit-testable without a database (per the
pure-modules-for-logic convention used by scorers/matchers/pickers).

Formula provenance (workbook → here)
------------------------------------
Doctor sheet, per month row:

  Base salary        M  = 'Rate Card'!B5                     → participant.base_salary
  Revenue bonus      N  = IFERROR(LOOKUP(collected, slabs),0)→ slab_lookup(collected, revenue_slabs)
  Conversion bonus   O  = IF(consults < gate, 0,
                              IFERROR(LOOKUP(conv%, slabs),0))
  Package incentive  P  = packages_done  × rate.per_package
  Procedure inc.     Q  = procedures_done× rate.per_procedure
  Repeat inc.        R  = repeat_pts     × rate.per_repeat_patient
  Reviews inc.       S  = reviews        × rate.per_google_review
  Social / videos    T  = videos         × rate.per_video
  Camps inc.         U  = camps          × rate.per_corporate_camp
  Quality bonus      V  = IF(responses < gate, 0,
                              IFERROR(LOOKUP(satisfaction%, slabs),0))
  TOTAL take-home    W  = SUM(M:V)
  Incentive only     X  = W − M

Excel LOOKUP semantics (vector form, ascending thresholds):
  returns the bonus of the LARGEST threshold ≤ value;
  value below the first threshold → #N/A → IFERROR → 0.
`slab_lookup` reproduces this exactly, including tolerance of an
unsorted slab list (we sort defensively — Excel requires sorted input
and silently mis-looks-up otherwise; we do not reproduce the bug).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Optional

ZERO = Decimal("0")


def _d(v: Any) -> Decimal:
    """Coerce int/float/str/Decimal/None to Decimal safely."""
    if v is None:
        return ZERO
    if isinstance(v, Decimal):
        return v
    return Decimal(str(v))


# ─── Config dataclasses (mirror the Rate Card sheet) ───────────────────────

@dataclass(frozen=True)
class Slab:
    """One row of a bonus slab table: ``threshold`` → ``bonus``."""
    threshold: Decimal
    bonus: Decimal


@dataclass(frozen=True)
class RateCardConfig:
    """The tuneable scheme — everything blue on the Rate Card sheet."""
    per_package: Decimal = Decimal("350")
    per_procedure: Decimal = Decimal("250")
    per_repeat_patient: Decimal = Decimal("90")
    per_google_review: Decimal = Decimal("100")
    per_video: Decimal = Decimal("500")
    per_corporate_camp: Decimal = Decimal("5000")

    revenue_slabs: tuple[Slab, ...] = ()
    conversion_slabs: tuple[Slab, ...] = ()
    quality_slabs: tuple[Slab, ...] = ()

    min_consults_for_conversion: Decimal = Decimal("30")
    min_responses_for_quality: Decimal = Decimal("10")

    @staticmethod
    def from_jsonb(cfg: dict[str, Any]) -> "RateCardConfig":
        """Build from the JSONB shape stored on HgppRateCard.config.

        Expected shape (all keys optional; sane defaults from the
        workbook apply)::

            {
              "unit_rates": {"per_package": 350, "per_procedure": 250,
                             "per_repeat_patient": 90, "per_google_review": 100,
                             "per_video": 500, "per_corporate_camp": 5000},
              "revenue_slabs":    [{"threshold": 500000, "bonus": 5000}, ...],
              "conversion_slabs": [{"threshold": 0.5,    "bonus": 3000}, ...],
              "quality_slabs":    [{"threshold": 0.8,    "bonus": 2500}, ...],
              "gates": {"min_consults_for_conversion": 30,
                        "min_responses_for_quality": 10}
            }
        """
        unit = cfg.get("unit_rates") or {}
        gates = cfg.get("gates") or {}

        def slabs(key: str) -> tuple[Slab, ...]:
            rows = cfg.get(key) or []
            return tuple(
                Slab(threshold=_d(r.get("threshold")), bonus=_d(r.get("bonus")))
                for r in rows
            )

        base = RateCardConfig()
        return RateCardConfig(
            per_package=_d(unit.get("per_package", base.per_package)),
            per_procedure=_d(unit.get("per_procedure", base.per_procedure)),
            per_repeat_patient=_d(unit.get("per_repeat_patient", base.per_repeat_patient)),
            per_google_review=_d(unit.get("per_google_review", base.per_google_review)),
            per_video=_d(unit.get("per_video", base.per_video)),
            per_corporate_camp=_d(unit.get("per_corporate_camp", base.per_corporate_camp)),
            revenue_slabs=slabs("revenue_slabs"),
            conversion_slabs=slabs("conversion_slabs"),
            quality_slabs=slabs("quality_slabs"),
            min_consults_for_conversion=_d(
                gates.get("min_consults_for_conversion", base.min_consults_for_conversion)),
            min_responses_for_quality=_d(
                gates.get("min_responses_for_quality", base.min_responses_for_quality)),
        )


def default_rate_card_jsonb() -> dict[str, Any]:
    """The workbook's Rate Card values, as the JSONB template offered to
    a branch that has never configured HGPP."""
    return {
        "unit_rates": {
            "per_package": 350, "per_procedure": 250, "per_repeat_patient": 90,
            "per_google_review": 100, "per_video": 500, "per_corporate_camp": 5000,
        },
        "revenue_slabs": [
            {"threshold": 500000, "bonus": 5000},
            {"threshold": 700000, "bonus": 15000},
            {"threshold": 1000000, "bonus": 25000},
            {"threshold": 1300000, "bonus": 30000},
            {"threshold": 1600000, "bonus": 35000},
        ],
        "conversion_slabs": [
            {"threshold": 0.5, "bonus": 3000},
            {"threshold": 0.6, "bonus": 5000},
            {"threshold": 0.7, "bonus": 8000},
            {"threshold": 0.8, "bonus": 10000},
        ],
        "quality_slabs": [
            {"threshold": 0.8, "bonus": 2500},
            {"threshold": 0.9, "bonus": 5000},
        ],
        "gates": {
            "min_consults_for_conversion": 30,
            "min_responses_for_quality": 10,
        },
    }


# ─── Inputs ─────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class MonthFacts:
    """Everything a month's computation needs, per doctor.

    ``collected`` / ``packages_done`` / ``procedures_done`` come FROM THE
    LEDGER (cash basis, derived by hgpp_service). The rest are the
    MONTHLY INPUTS columns — manual entries.
    """
    collected: Decimal = ZERO
    packages_done: int = 0
    procedures_done: int = 0

    consults_seen: int = 0
    conversion_pct: Decimal = ZERO          # 0..1, as in the sheet
    repeat_patients: int = 0
    google_reviews: int = 0
    videos: int = 0
    camps: int = 0
    satisfaction_pct: Decimal = ZERO        # 0..1
    responses: int = 0


@dataclass(frozen=True)
class MonthEarnings:
    """The EARNINGS block — one value per workbook column M..X."""
    base_salary: Decimal = ZERO
    revenue_bonus: Decimal = ZERO
    conversion_bonus: Decimal = ZERO
    package_incentive: Decimal = ZERO
    procedure_incentive: Decimal = ZERO
    repeat_incentive: Decimal = ZERO
    reviews_incentive: Decimal = ZERO
    videos_incentive: Decimal = ZERO
    camps_incentive: Decimal = ZERO
    quality_bonus: Decimal = ZERO
    total_take_home: Decimal = ZERO
    incentive_only: Decimal = ZERO

    def as_dict(self) -> dict[str, str]:
        """JSON-safe breakdown for snapshotting into a statement row."""
        return {
            "base_salary": str(self.base_salary),
            "revenue_bonus": str(self.revenue_bonus),
            "conversion_bonus": str(self.conversion_bonus),
            "package_incentive": str(self.package_incentive),
            "procedure_incentive": str(self.procedure_incentive),
            "repeat_incentive": str(self.repeat_incentive),
            "reviews_incentive": str(self.reviews_incentive),
            "videos_incentive": str(self.videos_incentive),
            "camps_incentive": str(self.camps_incentive),
            "quality_bonus": str(self.quality_bonus),
            "total_take_home": str(self.total_take_home),
            "incentive_only": str(self.incentive_only),
        }


# ─── Core primitives ────────────────────────────────────────────────────────

def slab_lookup(value: Decimal, slabs: tuple[Slab, ...]) -> Decimal:
    """Excel ``IFERROR(LOOKUP(value, thresholds, bonuses), 0)``.

    Ascending step function: bonus of the largest threshold ≤ value,
    0 when value is below the lowest threshold or the table is empty.
    """
    best = ZERO
    matched = False
    for slab in sorted(slabs, key=lambda s: s.threshold):
        if value >= slab.threshold:
            best = slab.bonus
            matched = True
        else:
            break
    return best if matched else ZERO


def gated_slab_lookup(
    value: Decimal, slabs: tuple[Slab, ...],
    gate_value: Decimal, gate_min: Decimal,
) -> Decimal:
    """``IF(gate_value < gate_min, 0, LOOKUP(...))`` — conversion & quality."""
    if gate_value < gate_min:
        return ZERO
    return slab_lookup(value, slabs)


# ─── The month computation (Doctor sheet row) ──────────────────────────────

def compute_month(
    facts: MonthFacts,
    base_salary: Decimal,
    cfg: RateCardConfig,
) -> MonthEarnings:
    """One Doctor-sheet row: MonthFacts + salary + Rate Card → earnings."""
    revenue_bonus = slab_lookup(_d(facts.collected), cfg.revenue_slabs)
    conversion_bonus = gated_slab_lookup(
        _d(facts.conversion_pct), cfg.conversion_slabs,
        _d(facts.consults_seen), cfg.min_consults_for_conversion,
    )
    quality_bonus = gated_slab_lookup(
        _d(facts.satisfaction_pct), cfg.quality_slabs,
        _d(facts.responses), cfg.min_responses_for_quality,
    )
    package_incentive = _d(facts.packages_done) * cfg.per_package
    procedure_incentive = _d(facts.procedures_done) * cfg.per_procedure
    repeat_incentive = _d(facts.repeat_patients) * cfg.per_repeat_patient
    reviews_incentive = _d(facts.google_reviews) * cfg.per_google_review
    videos_incentive = _d(facts.videos) * cfg.per_video
    camps_incentive = _d(facts.camps) * cfg.per_corporate_camp

    base = _d(base_salary)
    total = (
        base + revenue_bonus + conversion_bonus + package_incentive
        + procedure_incentive + repeat_incentive + reviews_incentive
        + videos_incentive + camps_incentive + quality_bonus
    )
    return MonthEarnings(
        base_salary=base,
        revenue_bonus=revenue_bonus,
        conversion_bonus=conversion_bonus,
        package_incentive=package_incentive,
        procedure_incentive=procedure_incentive,
        repeat_incentive=repeat_incentive,
        reviews_incentive=reviews_incentive,
        videos_incentive=videos_incentive,
        camps_incentive=camps_incentive,
        quality_bonus=quality_bonus,
        total_take_home=total,
        incentive_only=total - base,
    )
