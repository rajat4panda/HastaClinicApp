"""
Collaborative-filtering scorer for recommendations — S15-02.

Item-item collaborative filtering. Given a patient's interaction
history (which services they've consumed), score every other service
in the catalogue by aggregated similarity to the patient's history.

The similarity matrix itself is precomputed by ``rebuild_cf_matrix``
(weekly Beat job). This module reads from the cached matrix —
``CfPair`` rows passed in by the orchestrator — and produces a ranked
list of candidate services with their CF scores.

Why pure
--------
Same reason as ``recommendation_rules.py``: testability and the
"what-if" debugging path. The orchestrator fetches data once and
passes it in.

Why item-item, not user-user
----------------------------
At clinic scale (hundreds of patients, dozens to a few hundred
services), item-item gives stabler recommendations. Two patients
matching by category history is noisy; two services co-occurring in
many patients' histories is a real signal. The item-item matrix is
also cheaper to recompute incrementally.

Cold-start
----------
Per the sprint design (strict eligibility), only patients with ≥5
completed appointments + ≥1 progress measurement get scored. So we
don't need a "no-history" fallback at this layer — the orchestrator's
eligibility gate keeps cold-start patients out entirely. The branch
toggle to loosen eligibility doesn't change the CF pathway: a patient
with one appointment can still get rule-based recs, just no CF ones.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional
from uuid import UUID


@dataclass
class CfPair:
    """Precomputed similarity from cf_item_similarities. The orchestrator
    fetches these rows for every item in the patient's history."""
    item_a_id:   UUID
    item_a_kind: str
    item_b_id:   UUID
    item_b_kind: str
    similarity:  Decimal


@dataclass
class CfCandidate:
    """One scored candidate emitted by the CF scorer."""
    item_id:     UUID
    item_kind:   str
    score:       Decimal     # blended; 0..1
    factors:     dict[str, object]


def score_for_patient(
    *,
    consumed_items: list[tuple[UUID, str]],     # the patient's history
    pairs:          list[CfPair],               # neighbours of each consumed item
    exclude:        set[UUID] | None = None,    # don't recommend these
    top_k:          int = 10,
) -> list[CfCandidate]:
    """Return up to ``top_k`` CF candidates for one patient.

    For each consumed item, look up its top-K most similar items
    (already fetched into ``pairs``). For each *candidate* (similar
    item), sum the similarity contributions weighted by how often the
    patient consumed the source side. The result is a candidate list
    sorted by total contribution.

    The blended score is normalised so values stay in 0..1 by dividing
    by the count of consumed-item contributions, then clamped. This
    yields scores comparable to rule-scorer outputs.
    """
    exclude = exclude or set()
    if not consumed_items or not pairs:
        return []

    # Count multiplicity of consumed items (a patient who did laser 6 times
    # contributes 6× to laser's neighbours, but we cap to avoid one
    # patient's repeated visits dominating).
    consumed_multi: dict[UUID, int] = {}
    for item_id, _ in consumed_items:
        consumed_multi[item_id] = min(consumed_multi.get(item_id, 0) + 1, 5)
    consumed_set = set(consumed_multi.keys())

    # Aggregate contributions per candidate.
    # The key is (candidate_id, candidate_kind); the value is a running tuple of
    # (sum_similarity, contribution_count).
    accum: dict[tuple[UUID, str], list] = {}

    for p in pairs:
        # We expect ``item_a`` to be the consumed side and ``item_b`` to be
        # the candidate; the rebuilder writes pairs in both directions so
        # the lookup is one-sided.
        if p.item_a_id not in consumed_set:
            continue
        if p.item_b_id in consumed_set:
            # Don't recommend what they already have.
            continue
        if p.item_b_id in exclude:
            continue

        weight = consumed_multi.get(p.item_a_id, 1)
        key = (p.item_b_id, p.item_b_kind)
        rec = accum.setdefault(key, [Decimal("0"), 0])
        rec[0] += Decimal(str(p.similarity)) * Decimal(weight)
        rec[1] += weight

    if not accum:
        return []

    # Build candidate list.
    candidates: list[CfCandidate] = []
    for (item_id, item_kind), (sum_sim, count) in accum.items():
        # Normalise: average weighted similarity. A perfect score (similarity
        # 1.0 from every neighbour) would land at 1.0; in practice scores
        # cluster around 0.2–0.6 for genuine candidates.
        score = (sum_sim / Decimal(count)).quantize(Decimal("0.001"))
        if score > Decimal("1.0"):
            score = Decimal("1.0")
        if score < Decimal("0.05"):
            # Below this is noise — don't surface.
            continue
        candidates.append(CfCandidate(
            item_id   = item_id,
            item_kind = item_kind,
            score     = score,
            factors   = {
                "cf_neighbour_count":   count,
                "cf_total_similarity":  float(sum_sim),
                "source":               "cf_item_item",
            },
        ))

    candidates.sort(key=lambda c: c.score, reverse=True)
    return candidates[:top_k]


# ─── Category-blended scoring (S15.9) ─────────────────────────────────────


# Blend weights: service signal carries more weight than category. A
# perfect service-similarity match is a precise "this item is bought
# with that item" signal; category similarity is coarser ("this kind
# of treatment is bought with that kind"). 70/30 reflects the relative
# precision in offline tests with seed data; configurable per branch
# is a future enhancement.
SERVICE_BLEND_WEIGHT  = Decimal("0.70")
CATEGORY_BLEND_WEIGHT = Decimal("0.30")


def score_for_patient_blended(
    *,
    consumed_items:      list[tuple[UUID, str]],     # (service_id, "service")
    consumed_categories: list[UUID],                 # category_ids the patient has consumed
    service_pairs:       list[CfPair],               # neighbours from cf table where kind='service'
    category_pairs:      list[CfPair],               # neighbours where kind='category'
    candidate_category_by_service: dict[UUID, UUID], # for each candidate service, its category
    exclude:             set[UUID] | None = None,
    top_k:               int = 10,
) -> list[CfCandidate]:
    """S15.9 — blended CF scoring using both layers.

    For each candidate service, the blended score is:

        blended = w_svc * service_score + w_cat * category_score

    where ``service_score`` is the existing score_for_patient output and
    ``category_score`` is the average similarity between the candidate's
    category and each of the patient's consumed categories.

    A candidate that emerges purely from the category layer (no
    service-level co-occurrence) can still score high enough to be
    recommended — this is the cold-start sharpening S15.9 aims for.

    Pure function.
    """
    exclude = exclude or set()

    # ── 1. Compute the base service-layer scores ────────────────────────
    service_candidates = score_for_patient(
        consumed_items = consumed_items,
        pairs          = service_pairs,
        exclude        = exclude,
        top_k          = top_k * 3,   # over-fetch for the blend; we'll re-truncate
    )

    # Index by candidate id for fast blending
    service_score_by_id: dict[UUID, Decimal] = {
        c.item_id: c.score for c in service_candidates
    }
    service_factors_by_id: dict[UUID, dict[str, object]] = {
        c.item_id: c.factors for c in service_candidates
    }

    # ── 2. Compute the category-layer average similarity per candidate
    # category. category_pairs is a flat list of (cat_a, cat_b, sim);
    # we want, for each candidate category, the average similarity
    # against the patient's consumed categories.
    consumed_cat_set = set(consumed_categories)
    if not consumed_cat_set:
        # No category history → category layer can't contribute.
        # Fall back to pure service scoring.
        return service_candidates[:top_k]

    # Build cat_score[candidate_cat] = avg similarity to consumed cats
    cat_score_sum: dict[UUID, Decimal] = {}
    cat_score_count: dict[UUID, int]   = {}
    for p in category_pairs:
        if p.item_a_id not in consumed_cat_set:
            continue
        if p.item_b_id in consumed_cat_set:
            # Patient already has this category — they may still benefit
            # from a *different* service in that category, so we keep
            # this as a positive signal rather than excluding.
            pass
        bucket_sum = cat_score_sum.get(p.item_b_id, Decimal("0"))
        cat_score_sum[p.item_b_id] = bucket_sum + Decimal(str(p.similarity))
        cat_score_count[p.item_b_id] = cat_score_count.get(p.item_b_id, 0) + 1

    cat_avg: dict[UUID, Decimal] = {
        cid: (s / Decimal(cat_score_count[cid])).quantize(Decimal("0.001"))
        for cid, s in cat_score_sum.items()
    }

    # ── 3. Blend per candidate ──────────────────────────────────────────
    # Build the union of candidates seen on either side. A candidate
    # with only a service-layer score keeps it (category contribution
    # is 0). A candidate with only a category-layer score (no service
    # co-occurrence) gets discovered for the first time.
    all_candidate_ids: set[UUID] = set(service_score_by_id.keys())

    # Add candidates discoverable purely from the category layer: every
    # candidate service belonging to a category that has a non-zero
    # cat_avg score. Excluded items are filtered out at the end.
    for svc_id, cat_id in candidate_category_by_service.items():
        if svc_id in exclude:
            continue
        if cat_id in cat_avg:
            all_candidate_ids.add(svc_id)

    # Drop items the patient already consumed
    consumed_ids = {item_id for item_id, _ in consumed_items}
    all_candidate_ids -= consumed_ids
    all_candidate_ids -= exclude

    blended: list[CfCandidate] = []
    for svc_id in all_candidate_ids:
        svc_score = service_score_by_id.get(svc_id, Decimal("0"))
        cat_id    = candidate_category_by_service.get(svc_id)
        cat_score = cat_avg.get(cat_id, Decimal("0")) if cat_id else Decimal("0")

        blended_score = (
            SERVICE_BLEND_WEIGHT  * svc_score +
            CATEGORY_BLEND_WEIGHT * cat_score
        ).quantize(Decimal("0.001"))

        if blended_score < Decimal("0.05"):
            continue

        if blended_score > Decimal("1.0"):
            blended_score = Decimal("1.0")

        factors = dict(service_factors_by_id.get(svc_id, {}))
        factors.update({
            "cf_service_score":  float(svc_score),
            "cf_category_score": float(cat_score),
            "cf_blend_weights":  [
                float(SERVICE_BLEND_WEIGHT),
                float(CATEGORY_BLEND_WEIGHT),
            ],
            "source":            "cf_blended" if svc_score > 0 and cat_score > 0
                                else ("cf_item_item" if svc_score > 0 else "cf_category_only"),
        })
        blended.append(CfCandidate(
            item_id   = svc_id,
            item_kind = "service",
            score     = blended_score,
            factors   = factors,
        ))

    blended.sort(key=lambda c: c.score, reverse=True)
    return blended[:top_k]


# ─── Reason templates ─────────────────────────────────────────────────────


def reason_for_cf_candidate(
    candidate_name: str,
    consumed_category_names: list[str] | None,
) -> str:
    """Generate the human-readable reason for a CF-derived rec.

    The orchestrator already knows the patient's history; we pass in
    the category names of the dominant categories the patient has
    consumed so the message reads natural.
    """
    if consumed_category_names:
        cats = ", ".join(sorted(set(consumed_category_names))[:3])
        return (
            f"Patients with your treatment history ({cats}) often go on to "
            f"book {candidate_name}. Frequently paired in the data."
        )
    return (
        f"Patients with your treatment history often go on to book "
        f"{candidate_name}. Frequently paired in the data."
    )


# ─── Score blender ────────────────────────────────────────────────────────


def blend_rule_and_cf(rule_score: Decimal, cf_score: Decimal) -> Decimal:
    """Combine the two scorers' outputs into a single ranked score.

    Rule wins. CF gets a 15% discount because rule recs are more
    explainable, and a 0.55 CF rec shouldn't out-rank a 0.55 rule rec.

    Caller passes Decimal("0") if either scorer didn't fire.
    """
    discounted_cf = (cf_score * Decimal("0.85")).quantize(Decimal("0.001"))
    return max(rule_score, discounted_cf)
