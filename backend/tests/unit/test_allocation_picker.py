"""
Unit tests for the allocation picker (S17-A).

Pure-function tests, no DB. Verifies:
  * Criteria matching — empty criteria, sources, categories (string vs
    UUID normalisation), min_score, multi-criterion AND semantics
  * ROUND_ROBIN — rotation order, wrap-around, cap skipping, stale
    pointer (removed pool member) fallback, exclude semantics
  * LOAD_BALANCED — fewest-open wins, deterministic tie-break by pool order
  * FIXED — first eligible, spill-over when primary is capped
  * Universal None when the whole pool is capped
"""
from __future__ import annotations

from uuid import uuid4

import pytest

from app.services.allocation_picker import (
    FIXED,
    LOAD_BALANCED,
    ROUND_ROBIN,
    pick_assignee,
    rule_matches,
)

A, B, C = uuid4(), uuid4(), uuid4()


# ─── rule_matches ────────────────────────────────────────────────────────────


def test_empty_criteria_matches_everything():
    assert rule_matches({}, source="walk_in", interested_category_ids=[], score=0)
    assert rule_matches(None, source="meta_ad", interested_category_ids=["x"], score=99)


def test_sources_criterion():
    crit = {"sources": ["meta_ad", "google_ad"]}
    assert rule_matches(crit, source="meta_ad", interested_category_ids=[], score=0)
    assert not rule_matches(crit, source="walk_in", interested_category_ids=[], score=0)


def test_empty_sources_list_matches_all_sources():
    assert rule_matches({"sources": []}, source="anything",
                        interested_category_ids=[], score=0)


def test_category_criterion_intersection_and_type_normalisation():
    cat = uuid4()
    crit = {"service_category_ids": [str(cat)]}
    # Lead side may arrive as UUIDs or strings — both must match.
    assert rule_matches(crit, source="x", interested_category_ids=[cat], score=0)
    assert rule_matches(crit, source="x", interested_category_ids=[str(cat)], score=0)
    assert not rule_matches(crit, source="x",
                            interested_category_ids=[uuid4()], score=0)
    # Lead with NO interest data fails a category-constrained rule.
    assert not rule_matches(crit, source="x", interested_category_ids=[], score=0)


def test_min_score_criterion():
    crit = {"min_score": 40}
    assert rule_matches(crit, source="x", interested_category_ids=[], score=40)
    assert rule_matches(crit, source="x", interested_category_ids=[], score=90)
    assert not rule_matches(crit, source="x", interested_category_ids=[], score=39)


def test_multiple_criteria_are_anded():
    cat = str(uuid4())
    crit = {"sources": ["meta_ad"], "service_category_ids": [cat], "min_score": 50}
    ok = dict(source="meta_ad", interested_category_ids=[cat], score=50)
    assert rule_matches(crit, **ok)
    assert not rule_matches(crit, **{**ok, "source": "walk_in"})
    assert not rule_matches(crit, **{**ok, "interested_category_ids": []})
    assert not rule_matches(crit, **{**ok, "score": 49})


# ─── ROUND_ROBIN ─────────────────────────────────────────────────────────────


def test_round_robin_rotates_in_pool_order_and_wraps():
    pool = [A, B, C]
    assert pick_assignee(ROUND_ROBIN, pool, open_counts={}, last_assigned=None) == A
    assert pick_assignee(ROUND_ROBIN, pool, open_counts={}, last_assigned=A) == B
    assert pick_assignee(ROUND_ROBIN, pool, open_counts={}, last_assigned=B) == C
    assert pick_assignee(ROUND_ROBIN, pool, open_counts={}, last_assigned=C) == A  # wrap


def test_round_robin_skips_capped_users():
    pool = [A, B, C]
    counts = {B: 5}
    assert pick_assignee(ROUND_ROBIN, pool, open_counts=counts,
                         cap=5, last_assigned=A) == C   # B at cap → skip to C


def test_round_robin_stale_pointer_falls_back_to_pool_start():
    ghost = uuid4()   # user removed from the pool since last rotation
    assert pick_assignee(ROUND_ROBIN, [A, B], open_counts={},
                         last_assigned=ghost) == A


def test_round_robin_exclude_current_owner():
    # Idle-reassignment must never pick the lead's existing owner.
    pool = [A, B]
    assert pick_assignee(ROUND_ROBIN, pool, open_counts={},
                         last_assigned=A, exclude=B) == A
    # Only candidate is the excluded one → None.
    assert pick_assignee(ROUND_ROBIN, [A], open_counts={}, exclude=A) is None


# ─── LOAD_BALANCED ───────────────────────────────────────────────────────────


def test_load_balanced_picks_fewest_open():
    pool = [A, B, C]
    counts = {A: 7, B: 2, C: 4}
    assert pick_assignee(LOAD_BALANCED, pool, open_counts=counts) == B


def test_load_balanced_tie_breaks_by_pool_order():
    pool = [C, A, B]
    counts = {A: 3, B: 3, C: 3}
    assert pick_assignee(LOAD_BALANCED, pool, open_counts=counts) == C


def test_load_balanced_missing_count_treated_as_zero():
    pool = [A, B]
    counts = {A: 1}   # B absent → 0 open leads → B wins
    assert pick_assignee(LOAD_BALANCED, pool, open_counts=counts) == B


# ─── FIXED ───────────────────────────────────────────────────────────────────


def test_fixed_prefers_first_then_spills_when_capped():
    pool = [A, B]
    assert pick_assignee(FIXED, pool, open_counts={}) == A
    assert pick_assignee(FIXED, pool, open_counts={A: 10}, cap=10) == B


# ─── Universal behaviours ────────────────────────────────────────────────────


@pytest.mark.parametrize("strategy", [ROUND_ROBIN, LOAD_BALANCED, FIXED])
def test_all_strategies_return_none_when_everyone_capped(strategy):
    pool = [A, B]
    counts = {A: 3, B: 3}
    assert pick_assignee(strategy, pool, open_counts=counts, cap=3) is None


def test_empty_pool_returns_none():
    assert pick_assignee(ROUND_ROBIN, [], open_counts={}) is None


def test_unknown_strategy_raises():
    with pytest.raises(ValueError):
        pick_assignee("CHAOS_MONKEY", [A], open_counts={})
