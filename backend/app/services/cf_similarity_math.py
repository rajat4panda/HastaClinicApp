"""
Pure CF similarity math — S15.9 refactor.

Extracted from ``cf_matrix_rebuilder.py`` so the math is testable
without bootstrapping the SQLAlchemy session or any DB models.

This module deliberately has no imports beyond stdlib. Anyone editing
this file should keep that invariant — it's the contract that lets the
unit tests run in a minimal environment.
"""
from __future__ import annotations

from collections import defaultdict
from math import sqrt
from uuid import UUID


def cosine_similarity(
    patients_a: set[UUID],
    patients_b: set[UUID],
) -> float:
    """Binary cosine similarity between two patient sets."""
    if not patients_a or not patients_b:
        return 0.0
    intersection = len(patients_a & patients_b)
    if intersection == 0:
        return 0.0
    denom = sqrt(len(patients_a)) * sqrt(len(patients_b))
    if denom == 0:
        return 0.0
    return intersection / denom


def build_top_k_pairs(
    patients_by_item: dict[UUID, set[UUID]],
    *,
    top_k:          int,
    min_similarity: float,
) -> dict[UUID, list[tuple[UUID, float]]]:
    """Given ``{item_id: {patient_ids}}``, return top-K neighbours per item.

    Pure function — no DB, no side effects. The rebuilder uses this
    twice (once per layer: services, then categories). Splitting out
    keeps the rebuilder small and the math independently testable.

    Output shape: ``{item_a_id: [(item_b_id, similarity), ...]}``,
    sorted by similarity desc, truncated to ``top_k`` per item.

    Symmetric: ``(a,b)`` and ``(b,a)`` both appear so a lookup from
    either side of the pair works without scanning.
    """
    if len(patients_by_item) < 2:
        return {}

    items = list(patients_by_item.keys())
    neighbour_lists: dict[UUID, list[tuple[UUID, float]]] = defaultdict(list)

    # n^2 over the catalogue; comfortably under a second of Python at
    # clinic scale (200 items → 40k comparisons).
    for i, a in enumerate(items):
        patients_a = patients_by_item[a]
        for b in items[i + 1:]:
            patients_b = patients_by_item[b]
            sim = cosine_similarity(patients_a, patients_b)
            if sim < min_similarity:
                continue
            neighbour_lists[a].append((b, sim))
            neighbour_lists[b].append((a, sim))

    for item_id, neighbours in neighbour_lists.items():
        neighbours.sort(key=lambda kv: kv[1], reverse=True)
        del neighbours[top_k:]

    return neighbour_lists
