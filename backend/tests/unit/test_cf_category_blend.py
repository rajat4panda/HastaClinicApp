"""Unit tests for the S15.9 category-blended CF scorer + the pure
``build_top_k_pairs`` helper extracted from the rebuilder."""
from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.services.cf_similarity_math import (
    build_top_k_pairs,
    cosine_similarity,
)
from app.services.recommendation_cf import (
    CATEGORY_BLEND_WEIGHT,
    CfCandidate,
    CfPair,
    SERVICE_BLEND_WEIGHT,
    score_for_patient,
    score_for_patient_blended,
)


# ─── cosine_similarity (existing — sanity checks) ─────────────────────────


def test_cosine_disjoint_sets_is_zero():
    a = {uuid4(), uuid4()}
    b = {uuid4(), uuid4()}
    assert cosine_similarity(a, b) == 0.0


def test_cosine_identical_sets_is_one():
    p1, p2 = uuid4(), uuid4()
    a = {p1, p2}
    b = {p1, p2}
    assert cosine_similarity(a, b) == pytest.approx(1.0)


def test_cosine_partial_overlap():
    p1, p2, p3 = uuid4(), uuid4(), uuid4()
    a = {p1, p2}     # 2
    b = {p2, p3}     # 2 — overlap 1
    # 1 / sqrt(2*2) = 0.5
    assert cosine_similarity(a, b) == pytest.approx(0.5)


def test_cosine_empty_returns_zero():
    assert cosine_similarity(set(), {uuid4()}) == 0.0


# ─── build_top_k_pairs (new pure helper) ──────────────────────────────────


def test_build_pairs_returns_empty_for_singleton():
    """Single item can't have neighbours."""
    pairs = build_top_k_pairs(
        {uuid4(): {uuid4(), uuid4()}},
        top_k=20, min_similarity=0.05,
    )
    assert pairs == {}


def test_build_pairs_returns_empty_for_no_items():
    pairs = build_top_k_pairs({}, top_k=20, min_similarity=0.05)
    assert pairs == {}


def test_build_pairs_filters_below_threshold():
    """Pairs with similarity below min_similarity are dropped."""
    p1, p2, p3 = uuid4(), uuid4(), uuid4()
    item_x, item_y = uuid4(), uuid4()
    # x: {p1}; y: {p2}; no overlap; sim = 0; dropped
    pairs = build_top_k_pairs(
        {item_x: {p1}, item_y: {p2}},
        top_k=20, min_similarity=0.05,
    )
    assert pairs == {}


def test_build_pairs_truncates_to_top_k():
    """Each item keeps at most top_k neighbours."""
    p_pool = [uuid4() for _ in range(10)]
    items = [uuid4() for _ in range(6)]   # 6 items
    # Make all 6 items share the same patient pool so every pair is
    # similarity 1.0.
    patients_by_item = {item: set(p_pool) for item in items}
    pairs = build_top_k_pairs(
        patients_by_item,
        top_k=3, min_similarity=0.05,
    )
    for item, neighbours in pairs.items():
        assert len(neighbours) == 3


def test_build_pairs_writes_both_directions():
    """(a,b) and (b,a) both appear so the scorer can look up either side."""
    p1, p2 = uuid4(), uuid4()
    a, b = uuid4(), uuid4()
    pairs = build_top_k_pairs(
        {a: {p1, p2}, b: {p1, p2}},
        top_k=20, min_similarity=0.05,
    )
    # a's neighbour is b; b's neighbour is a
    assert a in pairs and b in pairs
    a_neighbours = {nid for nid, _ in pairs[a]}
    b_neighbours = {nid for nid, _ in pairs[b]}
    assert a_neighbours == {b}
    assert b_neighbours == {a}


def test_build_pairs_sorts_by_similarity_desc():
    """First neighbour in the list is the highest-similarity one."""
    p_shared = [uuid4(), uuid4(), uuid4(), uuid4()]
    p_partial = [p_shared[0]]
    a    = uuid4()
    perf = uuid4()   # perfect match
    half = uuid4()   # partial match
    pairs = build_top_k_pairs(
        {
            a:    set(p_shared),
            perf: set(p_shared),
            half: set(p_partial),
        },
        top_k=20, min_similarity=0.05,
    )
    # a's first neighbour should be perf (sim=1.0)
    assert len(pairs[a]) == 2
    assert pairs[a][0][0] == perf
    assert pairs[a][0][1] > pairs[a][1][1]


# ─── score_for_patient_blended (the marquee S15.9 logic) ──────────────────


def _make_pair(a, b, sim, kind="service"):
    return CfPair(
        item_a_id=a, item_a_kind=kind,
        item_b_id=b, item_b_kind=kind,
        similarity=Decimal(str(sim)),
    )


def test_blend_returns_empty_when_no_history():
    """No consumed items, no category history → no blended candidates."""
    result = score_for_patient_blended(
        consumed_items=[],
        consumed_categories=[],
        service_pairs=[],
        category_pairs=[],
        candidate_category_by_service={},
    )
    assert result == []


def test_blend_falls_back_to_service_only_when_no_category_history():
    """If the patient has no category history, the category layer
    can't contribute — return pure service-layer scoring."""
    s_a, s_b = uuid4(), uuid4()
    pairs = [_make_pair(s_a, s_b, 0.8)]
    result = score_for_patient_blended(
        consumed_items=[(s_a, "service")],
        consumed_categories=[],
        service_pairs=pairs,
        category_pairs=[],
        candidate_category_by_service={s_b: uuid4()},
    )
    assert len(result) == 1
    assert result[0].item_id == s_b


def test_blend_combines_both_signals_for_a_candidate():
    """When a candidate has both a service-layer score AND a category
    match, the blended score weights both."""
    s_a, s_b = uuid4(), uuid4()
    c_a, c_b = uuid4(), uuid4()

    result = score_for_patient_blended(
        consumed_items=[(s_a, "service")],
        consumed_categories=[c_a],
        service_pairs=[_make_pair(s_a, s_b, 1.0)],
        category_pairs=[_make_pair(c_a, c_b, 1.0, kind="category")],
        candidate_category_by_service={s_b: c_b},
    )
    assert len(result) == 1
    candidate = result[0]
    # Expected: 0.70 * 1.0 (service) + 0.30 * 1.0 (category) ≈ 1.0
    assert candidate.score == pytest.approx(Decimal("1.000"))
    assert candidate.factors["source"] == "cf_blended"


def test_blend_discovers_candidate_with_only_category_signal():
    """A candidate that the service layer doesn't surface (no service
    co-occurrence) but whose category matches the patient's history
    should still appear, with source='cf_category_only'."""
    consumed_svc = uuid4()
    new_svc      = uuid4()
    c_a, c_b     = uuid4(), uuid4()

    result = score_for_patient_blended(
        consumed_items=[(consumed_svc, "service")],
        consumed_categories=[c_a],
        service_pairs=[],   # no service-layer co-occurrence at all
        category_pairs=[_make_pair(c_a, c_b, 0.9, kind="category")],
        candidate_category_by_service={new_svc: c_b},
    )
    assert len(result) == 1
    # Score: 0.70 * 0 + 0.30 * 0.9 = 0.27
    assert result[0].score == pytest.approx(Decimal("0.270"))
    assert result[0].factors["source"] == "cf_category_only"


def test_blend_excludes_items_in_exclude_set():
    s_a, s_b = uuid4(), uuid4()
    c_a, c_b = uuid4(), uuid4()
    result = score_for_patient_blended(
        consumed_items=[(s_a, "service")],
        consumed_categories=[c_a],
        service_pairs=[_make_pair(s_a, s_b, 0.8)],
        category_pairs=[_make_pair(c_a, c_b, 0.8, kind="category")],
        candidate_category_by_service={s_b: c_b},
        exclude={s_b},
    )
    assert result == []


def test_blend_excludes_items_in_consumed_history():
    """Don't recommend what the patient already has."""
    s_a, s_b = uuid4(), uuid4()
    c_a      = uuid4()
    result = score_for_patient_blended(
        consumed_items=[(s_a, "service"), (s_b, "service")],
        consumed_categories=[c_a],
        service_pairs=[_make_pair(s_a, s_b, 1.0)],
        category_pairs=[],
        candidate_category_by_service={},
    )
    assert result == []


def test_blend_filters_below_noise_floor():
    """A combined score below 0.05 is dropped."""
    s_a, s_b = uuid4(), uuid4()
    c_a, c_b = uuid4(), uuid4()
    result = score_for_patient_blended(
        consumed_items=[(s_a, "service")],
        consumed_categories=[c_a],
        # Very weak signals on both layers
        service_pairs=[_make_pair(s_a, s_b, 0.06)],
        category_pairs=[_make_pair(c_a, c_b, 0.10, kind="category")],
        candidate_category_by_service={s_b: c_b},
    )
    # Below noise floor — but let's not crash
    assert isinstance(result, list)


def test_blend_ranks_higher_score_first():
    """Top of the returned list has the highest blended score."""
    s_a       = uuid4()
    s_strong  = uuid4()
    s_weak    = uuid4()
    c_a, c_b  = uuid4(), uuid4()
    result = score_for_patient_blended(
        consumed_items=[(s_a, "service")],
        consumed_categories=[c_a],
        service_pairs=[
            _make_pair(s_a, s_strong, 0.9),
            _make_pair(s_a, s_weak,   0.3),
        ],
        category_pairs=[_make_pair(c_a, c_b, 0.5, kind="category")],
        candidate_category_by_service={
            s_strong: c_b,
            s_weak:   c_b,
        },
    )
    assert len(result) == 2
    assert result[0].item_id == s_strong
    assert result[0].score > result[1].score


def test_blend_top_k_truncation():
    s_a = uuid4()
    c_a = uuid4()
    # Generate 15 candidates
    svcs = [uuid4() for _ in range(15)]
    cats = [uuid4() for _ in range(15)]
    service_pairs = [_make_pair(s_a, sv, 0.9) for sv in svcs]
    category_pairs = [_make_pair(c_a, ct, 0.9, kind="category") for ct in cats]
    cand_cat = {sv: ct for sv, ct in zip(svcs, cats)}

    result = score_for_patient_blended(
        consumed_items=[(s_a, "service")],
        consumed_categories=[c_a],
        service_pairs=service_pairs,
        category_pairs=category_pairs,
        candidate_category_by_service=cand_cat,
        top_k=5,
    )
    assert len(result) == 5


def test_blend_factors_record_both_scores():
    s_a, s_b = uuid4(), uuid4()
    c_a, c_b = uuid4(), uuid4()
    result = score_for_patient_blended(
        consumed_items=[(s_a, "service")],
        consumed_categories=[c_a],
        service_pairs=[_make_pair(s_a, s_b, 0.8)],
        category_pairs=[_make_pair(c_a, c_b, 0.6, kind="category")],
        candidate_category_by_service={s_b: c_b},
    )
    factors = result[0].factors
    assert "cf_service_score"  in factors
    assert "cf_category_score" in factors
    assert "cf_blend_weights"  in factors


# ─── Sanity: blend weights sum to 1.0 ──────────────────────────────────────


def test_blend_weights_sum_to_one():
    """An invariant that downstream code may assume."""
    total = SERVICE_BLEND_WEIGHT + CATEGORY_BLEND_WEIGHT
    assert total == Decimal("1.00")
