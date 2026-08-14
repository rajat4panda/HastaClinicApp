"""
Commission rule engine — pure functions (S14-02).

Given a rule + an attribution context (staff role, service category, base
amount), return the percent and the resulting amount. No DB writes; no
imports from app.services.* — this module is unit-testable in isolation
with a handful of dict fixtures.

Why pure
--------
The accrual service calls this from one path (invoice finalize). The
reversal service calls it from another (refund). A future "what-if"
admin UI ("if we change laser to 12%, what would last month's payout
look like?") will call it without persisting anything. Three call
sites, one source of truth, no DB coupling.

Why the rule data shape is JSONB instead of a typed schema
----------------------------------------------------------
The clinic universe will invent service categories we can't enumerate
("aesthetic injectables", "PRP", "hair restoration", "skincare retail").
Encoding categories in the rule's JSONB means adding one is a data
change, not a schema migration. The engine looks up by key with a
"_default" fallback that catches the long tail.

Rule shape reference
--------------------

FLAT_BY_ROLE — one number per role:

    {
        "DOCTOR":     12,
        "FRONT_DESK": 0,
        "_default":   0
    }

SERVICE_CATEGORY_TIERED — nested map keyed first by role, then by
service_category, with a "_default" fallback at the inner level:

    {
        "DOCTOR": {
            "laser":   10,
            "consult":  5,
            "_default": 8
        },
        "_default": {
            "_default": 0
        }
    }
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional


class RuleError(Exception):
    """Domain-level rule evaluation error."""


# ─── Inputs / outputs ──────────────────────────────────────────────────────


class RuleInput:
    """Everything the engine needs to compute one commission line."""
    __slots__ = ("staff_role", "service_category", "base_amount")

    def __init__(
        self,
        *,
        staff_role:        str,
        service_category:  Optional[str],
        base_amount:       Decimal,
    ) -> None:
        self.staff_role       = staff_role
        self.service_category = service_category
        self.base_amount      = base_amount


class RuleResult:
    """Outcome of one evaluation.

    ``base_amount`` echoes the input for accruals; for reversals it's
    negative (the negated refund amount). Callers writing to
    ``commission_events.base_amount`` use this field as-is.
    """
    __slots__ = ("pct", "commission_amount", "base_amount")

    def __init__(
        self,
        pct: Decimal,
        commission_amount: Decimal,
        base_amount: Decimal = Decimal("0.00"),
    ) -> None:
        self.pct = pct
        self.commission_amount = commission_amount
        self.base_amount = base_amount


# ─── Engine ────────────────────────────────────────────────────────────────


def evaluate(rule_kind: str, weights: dict[str, Any], inp: RuleInput) -> RuleResult:
    """Return (pct, commission_amount) for the input.

    A staff_role / service_category combo not present in ``weights`` falls
    back through the "_default" chain. If no default is found anywhere, the
    pct is 0 (zero commission, not an error — many roles intentionally don't
    earn commission).
    """
    if inp.base_amount < 0:
        # Refunds and reversals call into ``evaluate_reversal``; this guard
        # catches a bug where a caller passes a negative base directly.
        raise RuleError("base_amount must be non-negative; use evaluate_reversal for refunds")

    pct = _resolve_pct(rule_kind, weights, inp)
    # Convert pct to a Decimal regardless of whether the JSON gave us int or
    # float (Postgres JSONB returns either). Use a clean quantize so we
    # never get pennies of float drift in the audit log.
    pct_d = Decimal(str(pct)).quantize(Decimal("0.01"))
    amt = (inp.base_amount * pct_d / Decimal(100)).quantize(Decimal("0.01"))
    return RuleResult(pct=pct_d, commission_amount=amt, base_amount=inp.base_amount)


def evaluate_reversal(original_pct: Decimal, refunded_amount: Decimal) -> RuleResult:
    """Compute the negative event that pairs with an ACCRUAL.

    We deliberately reuse the *original* pct (not whatever the current rule
    would now produce). This keeps the audit invariant
    "accrual + reversal == 0" even if the rule was edited between the
    invoice finalize and the refund.
    """
    if refunded_amount < 0:
        raise RuleError("refunded_amount must be non-negative")
    pct = Decimal(str(original_pct)).quantize(Decimal("0.01"))
    # commission_amount: explicitly negate the product so the result is
    # negative regardless of how Decimal quantize handles -0.
    amt = -((refunded_amount * pct / Decimal(100)).quantize(Decimal("0.01")))
    base = -(refunded_amount.quantize(Decimal("0.01")))
    return RuleResult(pct=pct, commission_amount=amt, base_amount=base)


# ─── Resolution internals ──────────────────────────────────────────────────


def _resolve_pct(rule_kind: str, weights: dict[str, Any], inp: RuleInput) -> Any:
    if rule_kind == "FLAT_BY_ROLE":
        # weights = {"DOCTOR": 12, "_default": 0, ...}
        return _lookup(weights, inp.staff_role, 0)

    if rule_kind == "SERVICE_CATEGORY_TIERED":
        # weights = {"DOCTOR": {"laser": 10, "_default": 8}, "_default": {"_default": 0}}
        role_weights = _lookup(weights, inp.staff_role, None)
        if role_weights is None:
            # No entry for this role at all → look at the global default block
            role_weights = weights.get("_default", {"_default": 0})
        if not isinstance(role_weights, dict):
            raise RuleError(
                f"weights[{inp.staff_role}] must be a dict for SERVICE_CATEGORY_TIERED "
                f"(got {type(role_weights).__name__})"
            )
        cat = inp.service_category or "_default"
        return _lookup(role_weights, cat, role_weights.get("_default", 0))

    raise RuleError(f"unknown rule kind: {rule_kind}")


def _lookup(d: dict[str, Any], key: str, fallback: Any) -> Any:
    """Dict get with a sentinel fallback. Case-insensitive on the role key
    to forgive the common 'doctor' vs 'DOCTOR' bug at the seam between the
    enum and the JSONB."""
    if key in d:
        return d[key]
    if key.upper() in d:
        return d[key.upper()]
    if key.lower() in d:
        return d[key.lower()]
    return fallback


# ─── Service category resolution ───────────────────────────────────────────


def resolve_service_category(
    item_type: str,
    service_code: Optional[str],
) -> Optional[str]:
    """Best-effort mapping from invoice-item attributes to a category key.

    The clinic catalogue is a separate concern (Services page). For v1 we
    do a coarse mapping by item_type and a small set of service-code
    prefixes that we know about. Anything not matched falls through to None
    and the rule engine uses the "_default" weight.

    A proper service_category column on services is S14.5 — this function
    is the shim until then.
    """
    if item_type == "PRODUCT":
        return "retail"
    if item_type == "MEMBERSHIP_REDEMPTION":
        # Redemptions are zero-amount lines and never commissionable;
        # the service skips them outright. Returning a label is fine
        # for the audit log even though no commission is computed.
        return "membership"

    code = (service_code or "").lower()
    if not code:
        return None
    # Pragmatic prefix sniffing. Easy to extend; trivial to override
    # by setting the rule's _default to whatever the clinic wants.
    if code.startswith(("laser", "lhr", "diode")):           return "laser"
    if code.startswith(("facial", "skin", "glow")):          return "facial"
    if code.startswith(("consult", "cons-", "consultation")): return "consult"
    if code.startswith(("injectable", "filler", "botox")):   return "injectable"
    if code.startswith(("hair", "trans", "prp")):            return "hair"
    return None
