"""
S15 verification harness — confirms recommendation engine math without
app context.

Run from the backend dir:
    python verify_recommendations.py

No DB, no FastAPI. Imports the pure rule + CF + blender modules and
exercises every code path with realistic numbers. Mirrors
verify_commission.py (S14), verify_detection.py (S11), verify_scoring.py (S12).

Each line either passes silently or prints a ❌ with the failing values.
Exits 1 on any failure so CI can spot regressions before they ship.
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

# Make app importable when run from /backend
sys.path.insert(0, ".")

from app.services.recommendation_cf import (
    CfPair,
    blend_rule_and_cf,
    reason_for_cf_candidate,
    score_for_patient as cf_score,
    score_for_patient_blended,        # S15.9
)
from app.services.recommendation_rules import (
    AppointmentSummary,
    GoalAchievedContext,
    PackageContext,
    PatientContext,
    ProgressAlertContext,
    confidence_for,
    rule_birthday_window,
    rule_goal_achieved_recently,
    rule_lapsed_patient,
    rule_package_near_completion,
    rule_package_recently_completed,
    rule_plateau_alert_open,
    rule_post_consult_window,
    score_for_patient as rule_score,
)


NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
failures: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        failures.append(f"  ❌ {label}: got {got!r}, want {want!r}")
    else:
        print(f"  ✓ {label}")


def check_truthy(label: str, got) -> None:
    if not got:
        failures.append(f"  ❌ {label}: got {got!r}, want truthy")
    else:
        print(f"  ✓ {label}")


def section(name: str) -> None:
    print(f"\n── {name} {'─' * max(0, 66 - len(name))}")


def _ctx(**overrides) -> PatientContext:
    base = dict(
        patient_id=uuid4(), branch_id=uuid4(),
        full_name="Test Patient", dob=date(1990, 1, 1),
        completed_appointments=[], last_appointment_at=None,
        days_since_last_appointment=None,
        open_alerts=[], recent_goals_achieved=[],
        has_any_progress_measurement=True,
        packages=[], available_services=[], now=NOW,
    )
    base.update(overrides)
    return PatientContext(**base)


# ─── Confidence buckets ────────────────────────────────────────────────────

section("Confidence buckets")
check("HIGH at 0.70",   confidence_for(Decimal("0.70")), "HIGH")
check("HIGH at 0.99",   confidence_for(Decimal("0.99")), "HIGH")
check("MEDIUM at 0.40", confidence_for(Decimal("0.40")), "MEDIUM")
check("MEDIUM at 0.69", confidence_for(Decimal("0.69")), "MEDIUM")
check("LOW at 0.00",    confidence_for(Decimal("0.00")), "LOW")
check("LOW at 0.39",    confidence_for(Decimal("0.39")), "LOW")


# ─── package_near_completion ──────────────────────────────────────────────

section("Rule: package_near_completion")
recs = rule_package_near_completion(_ctx(packages=[PackageContext(
    patient_package_id=uuid4(), package_id=uuid4(),
    package_name="Laser × 10", sessions_total=10, sessions_used=7,
    status="ACTIVE", started_at=None, completed_at=None,
)]))
check("Fires at 70%",                    len(recs), 1)
check("Score at 70% is 0.650",           recs[0].score, Decimal("0.650"))
check("Type is NEXT_PACKAGE",            recs[0].recommendation_type, "NEXT_PACKAGE")

# Cap at 100% → 0.90
recs = rule_package_near_completion(_ctx(packages=[PackageContext(
    patient_package_id=uuid4(), package_id=uuid4(),
    package_name="X", sessions_total=10, sessions_used=10,
    status="ACTIVE", started_at=None, completed_at=None,
)]))
check("Score caps at 0.900 (100% used)", recs[0].score, Decimal("0.900"))

# Silent below 70%
recs = rule_package_near_completion(_ctx(packages=[PackageContext(
    patient_package_id=uuid4(), package_id=uuid4(),
    package_name="X", sessions_total=10, sessions_used=6,
    status="ACTIVE", started_at=None, completed_at=None,
)]))
check("Silent below 70%",                recs, [])

# Silent for COMPLETED packages (other rule handles these)
recs = rule_package_near_completion(_ctx(packages=[PackageContext(
    patient_package_id=uuid4(), package_id=uuid4(),
    package_name="X", sessions_total=10, sessions_used=10,
    status="COMPLETED", started_at=None, completed_at=NOW,
)]))
check("Silent for COMPLETED package",    recs, [])


# ─── package_recently_completed ───────────────────────────────────────────

section("Rule: package_recently_completed")
recs = rule_package_recently_completed(_ctx(packages=[PackageContext(
    patient_package_id=uuid4(), package_id=uuid4(),
    package_name="Skin Glow", sessions_total=6, sessions_used=6,
    status="COMPLETED", started_at=None,
    completed_at=NOW - timedelta(days=5),
)]))
check("Fires in 21d window",             len(recs), 1)
check_truthy("Reason mentions days",     "5 days ago" in recs[0].reason)

recs = rule_package_recently_completed(_ctx(packages=[PackageContext(
    patient_package_id=uuid4(), package_id=uuid4(),
    package_name="X", sessions_total=6, sessions_used=6,
    status="COMPLETED", started_at=None,
    completed_at=NOW - timedelta(days=30),
)]))
check("Silent past 21d",                 recs, [])


# ─── plateau_alert_open ───────────────────────────────────────────────────

section("Rule: plateau_alert_open")
recs = rule_plateau_alert_open(_ctx(open_alerts=[ProgressAlertContext(
    alert_id=uuid4(), alert_type="PLATEAU",
    created_at=NOW - timedelta(days=2),
)]))
check("Fires on PLATEAU alert",          len(recs), 1)
check("Score is 0.75 (HIGH)",            recs[0].score, Decimal("0.75"))
check("Type is PLATEAU_RESPONSE",        recs[0].recommendation_type, "PLATEAU_RESPONSE")

recs = rule_plateau_alert_open(_ctx(open_alerts=[ProgressAlertContext(
    alert_id=uuid4(), alert_type="RAPID_LOSS",   # unrelated
    created_at=NOW,
)]))
check("Silent for non-plateau alerts",   recs, [])


# ─── goal_achieved_recently ───────────────────────────────────────────────

section("Rule: goal_achieved_recently")
recs = rule_goal_achieved_recently(_ctx(recent_goals_achieved=[GoalAchievedContext(
    goal_id=uuid4(), closed_at=NOW - timedelta(days=5),
    description="bridal weight loss",
)]))
check("Fires in 14d window",             len(recs), 1)
check("Type is GOAL_REACHED_UPSELL",     recs[0].recommendation_type, "GOAL_REACHED_UPSELL")

recs = rule_goal_achieved_recently(_ctx(recent_goals_achieved=[GoalAchievedContext(
    goal_id=uuid4(), closed_at=NOW - timedelta(days=30), description=None,
)]))
check("Silent past 14d",                 recs, [])


# ─── post_consult_window ──────────────────────────────────────────────────

section("Rule: post_consult_window")
recs = rule_post_consult_window(_ctx(completed_appointments=[AppointmentSummary(
    appointment_id=uuid4(), service_id=uuid4(), service_code=None,
    service_category_id=uuid4(), service_category_name="Consultation",
    completed_at=NOW - timedelta(days=14),
)]))
check("Fires at day 14",                 len(recs), 1)

recs = rule_post_consult_window(_ctx(completed_appointments=[AppointmentSummary(
    appointment_id=uuid4(), service_id=uuid4(), service_code=None,
    service_category_id=uuid4(), service_category_name="Consult",
    completed_at=NOW - timedelta(days=5),
)]))
check("Silent too-recent",               recs, [])

# Has follow-up: silent
consult_id = uuid4()
recs = rule_post_consult_window(_ctx(completed_appointments=[
    AppointmentSummary(
        appointment_id=consult_id, service_id=uuid4(), service_code=None,
        service_category_id=uuid4(), service_category_name="Consult",
        completed_at=NOW - timedelta(days=14),
    ),
    AppointmentSummary(
        appointment_id=uuid4(), service_id=uuid4(), service_code=None,
        service_category_id=uuid4(), service_category_name="Laser",
        completed_at=NOW - timedelta(days=3),
    ),
]))
check("Silent if follow-up exists",      recs, [])


# ─── lapsed_patient ───────────────────────────────────────────────────────

section("Rule: lapsed_patient")
recs = rule_lapsed_patient(_ctx(days_since_last_appointment=90))
check("Fires at 90 days",                len(recs), 1)
check("Type is REENGAGEMENT",            recs[0].recommendation_type, "REENGAGEMENT")

recs = rule_lapsed_patient(_ctx(days_since_last_appointment=60))
check("Silent below 90 days",            recs, [])

s90  = rule_lapsed_patient(_ctx(days_since_last_appointment=90 ))[0].score
s120 = rule_lapsed_patient(_ctx(days_since_last_appointment=120))[0].score
s240 = rule_lapsed_patient(_ctx(days_since_last_appointment=240))[0].score
s400 = rule_lapsed_patient(_ctx(days_since_last_appointment=400))[0].score
check_truthy("Score rises 90→120",        s120 > s90)
check("Score plateaus 120↔240",          s120, s240)
check_truthy("Score decays past 240",     s400 < s240)


# ─── birthday_window ──────────────────────────────────────────────────────

section("Rule: birthday_window")
bday = (NOW + timedelta(days=5)).date()
recs = rule_birthday_window(_ctx(dob=date(1990, bday.month, bday.day)))
check("Fires for birthday in 5d",        len(recs), 1)
check("Score is 0.700 inside week",      recs[0].score, Decimal("0.700"))

bday_far = (NOW + timedelta(days=60)).date()
recs = rule_birthday_window(_ctx(dob=date(1990, bday_far.month, bday_far.day)))
check("Silent outside 14d window",       recs, [])

recs = rule_birthday_window(_ctx(dob=None))
check("Silent without DOB",              recs, [])

# Leap-day DOB in a non-leap year — must not crash
leap_now = datetime(2026, 2, 24, 12, 0, 0, tzinfo=timezone.utc)
try:
    rule_birthday_window(_ctx(dob=date(1988, 2, 29), now=leap_now))
    print("  ✓ Leap-day DOB does not crash")
except Exception as exc:
    failures.append(f"  ❌ Leap-day DOB raised: {exc}")


# ─── CF scorer ────────────────────────────────────────────────────────────

section("CF scorer")
laser, facial, skin, consult = uuid4(), uuid4(), uuid4(), uuid4()
consumed = [(laser, "service"), (facial, "service")]
pairs = [
    CfPair(item_a_id=laser,  item_a_kind="service",
           item_b_id=skin,   item_b_kind="service", similarity=Decimal("0.6")),
    CfPair(item_a_id=facial, item_a_kind="service",
           item_b_id=skin,   item_b_kind="service", similarity=Decimal("0.4")),
    CfPair(item_a_id=laser,  item_a_kind="service",
           item_b_id=consult, item_b_kind="service", similarity=Decimal("0.3")),
]
candidates = cf_score(consumed_items=consumed, pairs=pairs)
by_id = {c.item_id: c for c in candidates}
check("skin candidate score is 0.500",   by_id[skin].score,    Decimal("0.500"))
check("consult candidate score is 0.300", by_id[consult].score, Decimal("0.300"))
check("skin ranks first",                 candidates[0].item_id, skin)

# Consumed items must not appear
check("Consumed items excluded",          laser in {c.item_id for c in candidates}, False)

# Below noise floor: dropped
nf_candidates = cf_score(
    consumed_items=[(uuid4(), "service")],
    pairs=[CfPair(item_a_id=consumed[0][0], item_a_kind="service",
                  item_b_id=uuid4(), item_b_kind="service",
                  similarity=Decimal("0.04"))],
)
check("Below 0.05 noise floor dropped",  nf_candidates, [])

# Exclude set honoured
excluded = uuid4()
ec_candidates = cf_score(
    consumed_items=[(laser, "service")],
    pairs=[CfPair(item_a_id=laser, item_a_kind="service",
                  item_b_id=excluded, item_b_kind="service",
                  similarity=Decimal("0.5"))],
    exclude={excluded},
)
check("Exclude set drops candidate",     ec_candidates, [])

# Empty inputs
check("Empty consumed+pairs returns []", cf_score(consumed_items=[], pairs=[]), [])


# ─── Blender ──────────────────────────────────────────────────────────────

section("Score blender")
check("Rule wins ties",                  blend_rule_and_cf(Decimal("0.6"), Decimal("0.6")), Decimal("0.6"))
check("CF can win when much higher",     blend_rule_and_cf(Decimal("0.4"), Decimal("0.9")), Decimal("0.765"))
check("Zero rule + zero CF = 0",         blend_rule_and_cf(Decimal("0"),   Decimal("0")),   Decimal("0"))
check("Only rule scores → rule wins",    blend_rule_and_cf(Decimal("0.5"), Decimal("0")),   Decimal("0.5"))
check("Only CF scores → discounted",     blend_rule_and_cf(Decimal("0"),   Decimal("0.5")), Decimal("0.425"))


# ─── Reason templates ────────────────────────────────────────────────────

section("Reason templates")
msg = reason_for_cf_candidate("Hydra Facial", ["laser", "facial"])
check_truthy("CF reason names the service",  "Hydra Facial" in msg)
msg2 = reason_for_cf_candidate("Hydra Facial", None)
check_truthy("CF reason works without cats", "Hydra Facial" in msg2)


# ─── Composite — orchestrator pass ────────────────────────────────────────

section("Composite: score_for_patient")
big_ctx = _ctx(
    days_since_last_appointment=100,
    open_alerts=[ProgressAlertContext(
        alert_id=uuid4(), alert_type="PLATEAU",
        created_at=NOW - timedelta(days=2),
    )],
    packages=[PackageContext(
        patient_package_id=uuid4(), package_id=uuid4(),
        package_name="Laser", sessions_total=10, sessions_used=8,
        status="ACTIVE", started_at=None, completed_at=None,
    )],
)
all_recs = rule_score(big_ctx)
types = {r.recommendation_type for r in all_recs}
check_truthy("REENGAGEMENT fires",     "REENGAGEMENT"     in types)
check_truthy("PLATEAU_RESPONSE fires", "PLATEAU_RESPONSE" in types)
check_truthy("NEXT_PACKAGE fires",     "NEXT_PACKAGE"     in types)

# Empty context yields no recs (and no crashes)
check("Empty context returns []",      rule_score(_ctx()), [])


# ─── S15.9 — Category-blended CF ──────────────────────────────────────────

section("S15.9 — Category-blended CF scorer")

# Setup: patient consumed service s_a (category c_a). The catalogue has
# s_b in category c_b. service_pairs say s_a–s_b are similar (0.80).
# category_pairs say c_a–c_b are similar (0.50).
s_a, s_b = uuid4(), uuid4()
c_a, c_b = uuid4(), uuid4()
blended = score_for_patient_blended(
    consumed_items=[(s_a, "service")],
    consumed_categories=[c_a],
    service_pairs=[CfPair(item_a_id=s_a, item_a_kind="service",
                          item_b_id=s_b, item_b_kind="service",
                          similarity=Decimal("0.80"))],
    category_pairs=[CfPair(item_a_id=c_a, item_a_kind="category",
                           item_b_id=c_b, item_b_kind="category",
                           similarity=Decimal("0.50"))],
    candidate_category_by_service={s_b: c_b},
)
check_truthy("Blended scorer returns a candidate when both layers fire", len(blended) == 1)
# Expected score: 0.70 * 0.80 + 0.30 * 0.50 = 0.71
check("Blended score is 0.710",  blended[0].score, Decimal("0.710"))
check("Source is cf_blended",    blended[0].factors.get("source"), "cf_blended")

# Cold-start sharpening: no service-layer pair, but a category match
# pulls in a new candidate.
new_svc = uuid4()
cold_start = score_for_patient_blended(
    consumed_items=[(s_a, "service")],
    consumed_categories=[c_a],
    service_pairs=[],
    category_pairs=[CfPair(item_a_id=c_a, item_a_kind="category",
                           item_b_id=c_b, item_b_kind="category",
                           similarity=Decimal("0.90"))],
    candidate_category_by_service={new_svc: c_b},
)
check_truthy("Category-only signal still surfaces a candidate", len(cold_start) == 1)
check("Cold-start score is 0.270 (0.3*0.9)",     cold_start[0].score, Decimal("0.270"))
check("Cold-start source is cf_category_only",   cold_start[0].factors.get("source"), "cf_category_only")

# No-history fallback
empty_blend = score_for_patient_blended(
    consumed_items=[], consumed_categories=[],
    service_pairs=[], category_pairs=[],
    candidate_category_by_service={},
)
check("Empty blended context returns []", empty_blend, [])


# ─── Report ───────────────────────────────────────────────────────────────

print()
if failures:
    print("FAIL:")
    for f in failures:
        print(f)
    sys.exit(1)
else:
    print("All checks passed ✓")
