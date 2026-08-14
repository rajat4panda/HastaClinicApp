"""
Unit tests for the pure commission rule engine (S14-02).

Pure-function tests, no DB. Verifies:
  * FLAT_BY_ROLE evaluation
  * SERVICE_CATEGORY_TIERED evaluation, including _default chains
  * Role lookup case-insensitivity
  * Reversal uses the original pct (not the current one)
  * Negative base on accrual raises RuleError
  * resolve_service_category prefix matching
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.services.commission_rules import (
    RuleError,
    RuleInput,
    evaluate,
    evaluate_reversal,
    resolve_service_category,
)


# ─── FLAT_BY_ROLE ──────────────────────────────────────────────────────────


FLAT_WEIGHTS = {
    "DOCTOR":      12,
    "FRONT_DESK":   0,
    "CASHIER":      0,
    "_default":     0,
}


def test_flat_by_role_doctor_earns_12_pct():
    result = evaluate(
        "FLAT_BY_ROLE",
        FLAT_WEIGHTS,
        RuleInput(staff_role="DOCTOR", service_category=None, base_amount=Decimal("1000.00")),
    )
    assert result.pct == Decimal("12.00")
    assert result.commission_amount == Decimal("120.00")


def test_flat_by_role_front_desk_earns_zero():
    result = evaluate(
        "FLAT_BY_ROLE",
        FLAT_WEIGHTS,
        RuleInput(staff_role="FRONT_DESK", service_category=None, base_amount=Decimal("1000.00")),
    )
    assert result.pct == Decimal("0.00")
    assert result.commission_amount == Decimal("0.00")


def test_flat_by_role_unknown_role_uses_default():
    result = evaluate(
        "FLAT_BY_ROLE",
        FLAT_WEIGHTS,
        RuleInput(staff_role="THERAPIST", service_category=None, base_amount=Decimal("500.00")),
    )
    assert result.pct == Decimal("0.00")


def test_flat_by_role_case_insensitive_lookup():
    # Engine forgives the common doctor vs DOCTOR mismatch at the seam.
    result = evaluate(
        "FLAT_BY_ROLE",
        FLAT_WEIGHTS,
        RuleInput(staff_role="doctor", service_category=None, base_amount=Decimal("100.00")),
    )
    assert result.commission_amount == Decimal("12.00")


def test_flat_by_role_amount_is_two_decimal_quantized():
    # 333 * 12% = 39.96 — make sure we don't get float drift.
    result = evaluate(
        "FLAT_BY_ROLE",
        FLAT_WEIGHTS,
        RuleInput(staff_role="DOCTOR", service_category=None, base_amount=Decimal("333.00")),
    )
    assert result.commission_amount == Decimal("39.96")


def test_flat_by_role_handles_float_pct_in_jsonb():
    # PostgreSQL JSONB may return int or float. Ensure float comes through cleanly.
    weights = {"DOCTOR": 8.5, "_default": 0}
    result = evaluate(
        "FLAT_BY_ROLE",
        weights,
        RuleInput(staff_role="DOCTOR", service_category=None, base_amount=Decimal("1000.00")),
    )
    assert result.pct == Decimal("8.50")
    assert result.commission_amount == Decimal("85.00")


# ─── SERVICE_CATEGORY_TIERED ───────────────────────────────────────────────


TIERED_WEIGHTS = {
    "DOCTOR": {
        "laser":     10,
        "facial":     8,
        "consult":    5,
        "injectable": 15,
        "_default":   6,
    },
    "FRONT_DESK": {
        "retail":   3,
        "_default": 0,
    },
    "_default": {
        "_default": 0,
    },
}


def test_tiered_doctor_laser_earns_10_pct():
    result = evaluate(
        "SERVICE_CATEGORY_TIERED",
        TIERED_WEIGHTS,
        RuleInput(staff_role="DOCTOR", service_category="laser", base_amount=Decimal("5000.00")),
    )
    assert result.pct == Decimal("10.00")
    assert result.commission_amount == Decimal("500.00")


def test_tiered_doctor_unknown_category_uses_role_default():
    # Category not in the doctor map -> falls to {"_default": 6}.
    result = evaluate(
        "SERVICE_CATEGORY_TIERED",
        TIERED_WEIGHTS,
        RuleInput(staff_role="DOCTOR", service_category="dermaplaning", base_amount=Decimal("1000.00")),
    )
    assert result.pct == Decimal("6.00")
    assert result.commission_amount == Decimal("60.00")


def test_tiered_doctor_no_category_uses_default():
    # service_category=None resolves to the "_default" key.
    result = evaluate(
        "SERVICE_CATEGORY_TIERED",
        TIERED_WEIGHTS,
        RuleInput(staff_role="DOCTOR", service_category=None, base_amount=Decimal("1000.00")),
    )
    assert result.pct == Decimal("6.00")


def test_tiered_unknown_role_uses_global_default():
    # Role not present -> uses weights["_default"] block -> 0%.
    result = evaluate(
        "SERVICE_CATEGORY_TIERED",
        TIERED_WEIGHTS,
        RuleInput(staff_role="JANITOR", service_category="laser", base_amount=Decimal("1000.00")),
    )
    assert result.pct == Decimal("0.00")
    assert result.commission_amount == Decimal("0.00")


def test_tiered_front_desk_earns_on_retail_only():
    retail = evaluate(
        "SERVICE_CATEGORY_TIERED",
        TIERED_WEIGHTS,
        RuleInput(staff_role="FRONT_DESK", service_category="retail", base_amount=Decimal("2000.00")),
    )
    assert retail.commission_amount == Decimal("60.00")

    laser = evaluate(
        "SERVICE_CATEGORY_TIERED",
        TIERED_WEIGHTS,
        RuleInput(staff_role="FRONT_DESK", service_category="laser", base_amount=Decimal("2000.00")),
    )
    assert laser.commission_amount == Decimal("0.00")


def test_tiered_malformed_role_weights_raises():
    bad_weights = {"DOCTOR": 10}  # should be a dict, not a number
    with pytest.raises(RuleError, match="must be a dict"):
        evaluate(
            "SERVICE_CATEGORY_TIERED",
            bad_weights,
            RuleInput(staff_role="DOCTOR", service_category="laser", base_amount=Decimal("100.00")),
        )


# ─── Edge cases ────────────────────────────────────────────────────────────


def test_unknown_rule_kind_raises():
    with pytest.raises(RuleError, match="unknown rule kind"):
        evaluate(
            "WACKY_KIND",
            {},
            RuleInput(staff_role="DOCTOR", service_category=None, base_amount=Decimal("100")),
        )


def test_negative_base_amount_raises_on_accrual():
    # Reversals use evaluate_reversal; direct negative is a bug.
    with pytest.raises(RuleError, match="base_amount must be non-negative"):
        evaluate(
            "FLAT_BY_ROLE",
            FLAT_WEIGHTS,
            RuleInput(staff_role="DOCTOR", service_category=None, base_amount=Decimal("-100")),
        )


def test_zero_base_amount_is_legal_and_zero_commission():
    result = evaluate(
        "FLAT_BY_ROLE",
        FLAT_WEIGHTS,
        RuleInput(staff_role="DOCTOR", service_category=None, base_amount=Decimal("0")),
    )
    assert result.commission_amount == Decimal("0.00")


# ─── Reversals ────────────────────────────────────────────────────────────


def test_reversal_uses_original_pct_not_current():
    # Original accrual was at 12%, now suppose someone edited the rule to 8%.
    # The reversal must use the ORIGINAL pct so accrual+reversal sums to 0.
    res = evaluate_reversal(
        original_pct    = Decimal("12.00"),
        refunded_amount = Decimal("1000.00"),
    )
    assert res.pct == Decimal("12.00")
    assert res.commission_amount == Decimal("-120.00")
    assert res.base_amount       == Decimal("-1000.00")


def test_accrual_plus_reversal_nets_to_zero():
    base = Decimal("1234.56")
    accrual = evaluate(
        "FLAT_BY_ROLE",
        FLAT_WEIGHTS,
        RuleInput(staff_role="DOCTOR", service_category=None, base_amount=base),
    )
    reversal = evaluate_reversal(
        original_pct    = accrual.pct,
        refunded_amount = base,
    )
    net = accrual.commission_amount + reversal.commission_amount
    assert net == Decimal("0.00")


def test_reversal_rejects_negative_refunded_amount():
    with pytest.raises(RuleError, match="must be non-negative"):
        evaluate_reversal(
            original_pct    = Decimal("10"),
            refunded_amount = Decimal("-100"),
        )


# ─── resolve_service_category ──────────────────────────────────────────────


def test_resolve_category_laser_prefix():
    assert resolve_service_category("SERVICE", "laser-hair-full-body") == "laser"
    assert resolve_service_category("SERVICE", "LHR-001") == "laser"
    assert resolve_service_category("SERVICE", "diode-laser") == "laser"


def test_resolve_category_facial_prefix():
    assert resolve_service_category("SERVICE", "facial-glow") == "facial"
    assert resolve_service_category("SERVICE", "skin-bright") == "facial"


def test_resolve_category_consult_prefix():
    assert resolve_service_category("SERVICE", "consult-initial") == "consult"
    assert resolve_service_category("SERVICE", "consultation") == "consult"


def test_resolve_category_injectable_prefix():
    assert resolve_service_category("SERVICE", "injectable-filler-lip") == "injectable"
    assert resolve_service_category("SERVICE", "filler-cheek") == "injectable"
    assert resolve_service_category("SERVICE", "botox-glabella") == "injectable"


def test_resolve_category_product_short_circuit():
    # item_type=PRODUCT trumps service_code prefix sniffing.
    assert resolve_service_category("PRODUCT", "laser-anything") == "retail"


def test_resolve_category_membership_redemption_label():
    # Audit-log label only; the service skips zero-amount lines anyway.
    assert resolve_service_category("MEMBERSHIP_REDEMPTION", "facial-glow") == "membership"


def test_resolve_category_unmatched_returns_none():
    # Unknown prefix falls through; rule engine uses _default.
    assert resolve_service_category("SERVICE", "random-thing") is None
    assert resolve_service_category("SERVICE", None) is None
    assert resolve_service_category("SERVICE", "") is None


# ─── End-to-end sanity ─────────────────────────────────────────────────────


def test_end_to_end_realistic_invoice_line():
    # Doctor performs a ₹5,000 laser session under the tiered rule -> ₹500 (10%).
    cat = resolve_service_category("SERVICE", "laser-hair-back")
    result = evaluate(
        "SERVICE_CATEGORY_TIERED",
        TIERED_WEIGHTS,
        RuleInput(staff_role="DOCTOR", service_category=cat, base_amount=Decimal("5000.00")),
    )
    assert cat == "laser"
    assert result.pct == Decimal("10.00")
    assert result.commission_amount == Decimal("500.00")


def test_end_to_end_unknown_category_falls_to_default():
    # PRP session (categorised as "hair") has no specific entry for DOCTOR -> _default 6%.
    cat = resolve_service_category("SERVICE", "prp-scalp")
    result = evaluate(
        "SERVICE_CATEGORY_TIERED",
        TIERED_WEIGHTS,
        RuleInput(staff_role="DOCTOR", service_category=cat, base_amount=Decimal("3000.00")),
    )
    assert cat == "hair"  # resolve maps prp-* to "hair"
    assert result.pct == Decimal("6.00")
    assert result.commission_amount == Decimal("180.00")
