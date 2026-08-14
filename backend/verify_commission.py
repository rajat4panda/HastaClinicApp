"""
S14 verification harness — confirms commission math without app context.

Run from the backend dir:
    python verify_commission.py

No DB, no FastAPI, no sessions. Just imports the pure rule engine and
exercises every interesting code path with realistic numbers. Mirrors
verify_detection.py (S11) and verify_scoring.py (S12).

Each line either passes silently or prints a ❌ with the failing values.
Exits 1 on any failure so CI can spot regressions before they ship.
"""
from __future__ import annotations

import sys
from decimal import Decimal

# Make app importable when run from /backend
sys.path.insert(0, ".")

from app.services.commission_rules import (
    RuleError,
    RuleInput,
    evaluate,
    evaluate_reversal,
    resolve_service_category,
)


failures: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        failures.append(f"  ❌ {label}: got {got!r}, want {want!r}")
    else:
        print(f"  ✓ {label}")


def section(name: str) -> None:
    print(f"\n── {name} {'─' * (66 - len(name))}")


# ─── FLAT_BY_ROLE ──────────────────────────────────────────────────────────

section("FLAT_BY_ROLE")
flat = {"DOCTOR": 12, "FRONT_DESK": 0, "_default": 0}

r = evaluate("FLAT_BY_ROLE", flat,
             RuleInput(staff_role="DOCTOR", service_category=None,
                       base_amount=Decimal("1000")))
check("Doctor 12% of ₹1000",          r.commission_amount, Decimal("120.00"))
check("Doctor pct exposed",           r.pct,               Decimal("12.00"))

r = evaluate("FLAT_BY_ROLE", flat,
             RuleInput(staff_role="FRONT_DESK", service_category=None,
                       base_amount=Decimal("1000")))
check("Front desk earns zero",        r.commission_amount, Decimal("0.00"))

r = evaluate("FLAT_BY_ROLE", flat,
             RuleInput(staff_role="UNKNOWN", service_category=None,
                       base_amount=Decimal("500")))
check("Unknown role uses default",    r.pct,               Decimal("0.00"))

r = evaluate("FLAT_BY_ROLE", flat,
             RuleInput(staff_role="doctor", service_category=None,
                       base_amount=Decimal("100")))
check("Case-insensitive lookup",      r.commission_amount, Decimal("12.00"))

# Float in JSONB
r = evaluate("FLAT_BY_ROLE", {"DOCTOR": 8.5, "_default": 0},
             RuleInput(staff_role="DOCTOR", service_category=None,
                       base_amount=Decimal("1000")))
check("Float pct from JSONB",         r.commission_amount, Decimal("85.00"))


# ─── SERVICE_CATEGORY_TIERED ───────────────────────────────────────────────

section("SERVICE_CATEGORY_TIERED")
tiered = {
    "DOCTOR": {
        "laser": 10, "facial": 8, "consult": 5, "injectable": 15, "_default": 6,
    },
    "FRONT_DESK": {"retail": 3, "_default": 0},
    "_default":   {"_default": 0},
}

r = evaluate("SERVICE_CATEGORY_TIERED", tiered,
             RuleInput(staff_role="DOCTOR", service_category="laser",
                       base_amount=Decimal("5000")))
check("Doctor laser 10% of ₹5000",    r.commission_amount, Decimal("500.00"))

r = evaluate("SERVICE_CATEGORY_TIERED", tiered,
             RuleInput(staff_role="DOCTOR", service_category="facial",
                       base_amount=Decimal("2500")))
check("Doctor facial 8% of ₹2500",    r.commission_amount, Decimal("200.00"))

r = evaluate("SERVICE_CATEGORY_TIERED", tiered,
             RuleInput(staff_role="DOCTOR", service_category="unknown_cat",
                       base_amount=Decimal("1000")))
check("Doctor unknown cat -> _default 6%", r.commission_amount, Decimal("60.00"))

r = evaluate("SERVICE_CATEGORY_TIERED", tiered,
             RuleInput(staff_role="DOCTOR", service_category=None,
                       base_amount=Decimal("1000")))
check("Doctor no category -> _default", r.commission_amount, Decimal("60.00"))

r = evaluate("SERVICE_CATEGORY_TIERED", tiered,
             RuleInput(staff_role="JANITOR", service_category="laser",
                       base_amount=Decimal("1000")))
check("Unknown role -> global default 0%", r.commission_amount, Decimal("0.00"))

r = evaluate("SERVICE_CATEGORY_TIERED", tiered,
             RuleInput(staff_role="FRONT_DESK", service_category="retail",
                       base_amount=Decimal("2000")))
check("Front desk retail 3%",         r.commission_amount, Decimal("60.00"))


# ─── Reversals (accrual + reversal = 0) ───────────────────────────────────

section("Reversals — must net to zero")

# Realistic case: ₹1234.56 was accrued at 12%, the source line was refunded.
base = Decimal("1234.56")
acc = evaluate("FLAT_BY_ROLE", flat,
               RuleInput(staff_role="DOCTOR", service_category=None,
                         base_amount=base))
rev = evaluate_reversal(original_pct=acc.pct, refunded_amount=base)
net = acc.commission_amount + rev.commission_amount
check("Accrual + reversal sums to 0", net, Decimal("0.00"))

# The reversal uses the ORIGINAL pct, not the current one.
# Even if the rule is edited to 8% between accrual and refund,
# the reversal still uses 12%.
rev2 = evaluate_reversal(original_pct=Decimal("12.00"), refunded_amount=Decimal("1000"))
check("Reversal uses original pct",   rev2.commission_amount, Decimal("-120.00"))
check("Reversal base is negative",    rev2.base_amount,       Decimal("-1000.00"))


# ─── Category resolution ──────────────────────────────────────────────────

section("Service category resolution")

check("laser-hair-back",              resolve_service_category("SERVICE", "laser-hair-back"),  "laser")
check("LHR-001",                      resolve_service_category("SERVICE", "LHR-001"),          "laser")
check("diode-laser",                  resolve_service_category("SERVICE", "diode-laser"),      "laser")
check("facial-glow",                  resolve_service_category("SERVICE", "facial-glow"),      "facial")
check("skin-bright",                  resolve_service_category("SERVICE", "skin-bright"),      "facial")
check("consult-initial",              resolve_service_category("SERVICE", "consult-initial"),  "consult")
check("consultation",                 resolve_service_category("SERVICE", "consultation"),     "consult")
check("injectable-filler",            resolve_service_category("SERVICE", "injectable-filler"), "injectable")
check("filler-cheek",                 resolve_service_category("SERVICE", "filler-cheek"),     "injectable")
check("botox-glabella",               resolve_service_category("SERVICE", "botox-glabella"),   "injectable")
check("prp-scalp -> hair",            resolve_service_category("SERVICE", "prp-scalp"),        "hair")
check("PRODUCT short-circuits",       resolve_service_category("PRODUCT", "laser-anything"),   "retail")
check("MEMBERSHIP label",             resolve_service_category("MEMBERSHIP_REDEMPTION", "x"),  "membership")
check("Unmatched returns None",       resolve_service_category("SERVICE", "random-thing"),     None)
check("Empty code returns None",      resolve_service_category("SERVICE", None),               None)


# ─── Guard rails ──────────────────────────────────────────────────────────

section("Guard rails — errors")

try:
    evaluate("WACKY", {}, RuleInput(staff_role="DOCTOR", service_category=None,
                                    base_amount=Decimal("100")))
    failures.append("  ❌ Unknown rule kind did not raise")
except RuleError:
    print("  ✓ Unknown rule kind raises RuleError")

try:
    evaluate("FLAT_BY_ROLE", flat,
             RuleInput(staff_role="DOCTOR", service_category=None,
                       base_amount=Decimal("-100")))
    failures.append("  ❌ Negative base on accrual did not raise")
except RuleError:
    print("  ✓ Negative base on accrual raises RuleError")

try:
    evaluate_reversal(original_pct=Decimal("10"), refunded_amount=Decimal("-1"))
    failures.append("  ❌ Negative refund amount did not raise")
except RuleError:
    print("  ✓ Negative refund amount raises RuleError")


# ─── End-to-end realistic scenarios ───────────────────────────────────────

section("End-to-end")

# Realistic invoice line: ₹5000 laser session by a Doctor, tiered rules.
cat = resolve_service_category("SERVICE", "laser-hair-back")
r = evaluate("SERVICE_CATEGORY_TIERED", tiered,
             RuleInput(staff_role="DOCTOR", service_category=cat,
                       base_amount=Decimal("5000")))
check("E2E laser session",            r.commission_amount, Decimal("500.00"))

# PRP session: code "prp-scalp" maps to "hair" category, which isn't
# in the doctor map -> falls to doctor's _default (6%).
cat = resolve_service_category("SERVICE", "prp-scalp")
r = evaluate("SERVICE_CATEGORY_TIERED", tiered,
             RuleInput(staff_role="DOCTOR", service_category=cat,
                       base_amount=Decimal("3000")))
check("E2E PRP -> doctor _default",   r.commission_amount, Decimal("180.00"))


# ─── Report ───────────────────────────────────────────────────────────────

print()
if failures:
    print("FAIL:")
    for f in failures:
        print(f)
    sys.exit(1)
else:
    print("All checks passed ✓")
