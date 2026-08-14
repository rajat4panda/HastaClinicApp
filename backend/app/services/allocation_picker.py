"""
Allocation picker — S17-A pure logic.

Criteria matching + assignee selection, separated from the SQLAlchemy
orchestration (allocation_service.py) so the rotation math and matching
semantics are unit-testable without a DB in the import chain — same
pattern as recommendation_rules / cf_similarity_math / commission_rules.

Inputs are plain dicts/lists; UUIDs are treated as opaque hashables.

Matching semantics
------------------
criteria = {} or all-empty keys           → matches every lead
criteria["sources"] = [...]               → lead.source must be in list
criteria["service_category_ids"] = [...]  → intersection with the lead's
                                            interested categories non-empty
criteria["min_score"] = N                 → lead score >= N

Selection semantics
-------------------
A user is ELIGIBLE if open_counts.get(user, 0) < cap (cap None = ∞).

ROUND_ROBIN   — next pool member AFTER last_assigned (pool order, wraps),
                skipping ineligible members. last_assigned not in pool
                (removed from rule) → start from pool[0].
LOAD_BALANCED — eligible member with the FEWEST open leads; ties break
                by pool order (deterministic, no random).
FIXED         — first eligible member in pool order. The "overflow"
                pattern: primary counselor, spill to second when capped.

All strategies return None when every pool member is at cap — the
caller leaves the lead unowned rather than violating the cap.
"""
from __future__ import annotations

from typing import Any, Hashable, Mapping, Sequence

ROUND_ROBIN   = "ROUND_ROBIN"
LOAD_BALANCED = "LOAD_BALANCED"
FIXED         = "FIXED"

STRATEGIES = {ROUND_ROBIN, LOAD_BALANCED, FIXED}


# ─── Criteria matching ───────────────────────────────────────────────────────


def rule_matches(
    criteria: Mapping[str, Any] | None,
    *,
    source: str,
    interested_category_ids: Sequence[str],
    score: int,
) -> bool:
    """True when the lead satisfies every present, non-empty criterion.

    Category IDs are compared as strings on both sides — the service layer
    stringifies UUIDs before calling so JSONB-stored strings and Python
    UUIDs never mismatch on type.
    """
    if not criteria:
        return True

    sources = criteria.get("sources") or []
    if sources and source not in sources:
        return False

    want_cats = criteria.get("service_category_ids") or []
    if want_cats:
        have = {str(c) for c in interested_category_ids}
        if not have.intersection(str(c) for c in want_cats):
            return False

    min_score = criteria.get("min_score")
    if min_score is not None and score < int(min_score):
        return False

    return True


# ─── Assignee selection ──────────────────────────────────────────────────────


def _eligible(user: Hashable, open_counts: Mapping[Hashable, int], cap: int | None) -> bool:
    return cap is None or open_counts.get(user, 0) < cap


def pick_assignee(
    strategy: str,
    pool: Sequence[Hashable],
    *,
    open_counts: Mapping[Hashable, int],
    cap: int | None = None,
    last_assigned: Hashable | None = None,
    exclude: Hashable | None = None,
) -> Hashable | None:
    """Pick the next assignee from `pool`, or None if nobody is eligible.

    `exclude` removes one user from consideration — used by the idle-lead
    sweep so a rotation never "reassigns" a lead back to its current
    owner.
    """
    if not pool:
        return None
    if strategy not in STRATEGIES:
        raise ValueError(f"unknown allocation strategy {strategy!r}")

    candidates = [u for u in pool if u != exclude and _eligible(u, open_counts, cap)]
    if not candidates:
        return None

    if strategy == FIXED:
        return candidates[0]

    if strategy == LOAD_BALANCED:
        # min() is stable for equal keys → ties break by pool order.
        return min(candidates, key=lambda u: open_counts.get(u, 0))

    # ROUND_ROBIN — rotate from the slot after last_assigned.
    try:
        start = pool.index(last_assigned) + 1  # type: ignore[arg-type]
    except (ValueError, TypeError):
        start = 0
    n = len(pool)
    for offset in range(n):
        candidate = pool[(start + offset) % n]
        if candidate != exclude and _eligible(candidate, open_counts, cap):
            return candidate
    return None
