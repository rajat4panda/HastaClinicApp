"""
CF matrix rebuilder — S15-04, extended S15.9.

Walks the (patient × service) co-occurrence matrix for a branch and
recomputes the top-K most-similar pairs per item. Writes to
``cf_item_similarities`` via clear-and-rewrite (the table is
denormalised cache, not transactional data).

S15.9 — Category-similarity layer
---------------------------------
Alongside the (service × service) matrix we now also compute a
(category × category) matrix, stored in the same table with
``item_a_kind = "category"``. The model already supports kind
polymorphism — no schema change.

Category similarity is much denser than item similarity: a clinic with
hundreds of services typically has 7-20 categories, so the matrix
is small and the cosine signal is strong (most patients touch
multiple categories). The CF scorer blends both signals at score time.

Why item-item cosine
--------------------
Item-item similarity at clinic scale is more stable than user-user.
With hundreds of patients and dozens of services, two services that
appear together in many patients' histories ("laser" and "facial")
produce a strong signal. Two users sharing one service produces a
noisy one.

Why precomputed
---------------
A patient with 8 service-history items, each with 20 neighbours, is
160 rows from this table per recommendation request. Doing the
similarity computation on each request would mean rebuilding the
matrix on every page load. Once a week, off-peak, in a few seconds
per branch.

Algorithm
---------
For each pair (a, b) of items in the branch that share at least one
patient in their history:
  sim(a, b) = |patients(a) ∩ patients(b)| / sqrt(|patients(a)| * |patients(b)|)

This is binary cosine — we don't weight by visit count. Visit count
adds noise: a patient who came in for 10 laser sessions doesn't make
laser "more similar to itself" in any useful sense. Treating each
patient-item pair as a binary fact gives stabler results in tests.

Truncation
----------
For each item ``a``, we keep only the top-K (default 20) neighbours by
similarity. Below the cut, scores are noise — sub-0.05 cosines are
essentially "two patients coincidentally did both". The CF scorer
ignores anything below 0.05 too, so storing them wastes rows.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from math import sqrt
from typing import Optional
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.appointment import Appointment, AppointmentStatus
from app.db.models.branch import Branch
from app.db.models.recommendation import CfItemSimilarity
from app.db.models.service import Service

# S15.9 — re-exports kept for backward compat with code that imported
# these from cf_matrix_rebuilder before the pure-math extraction.
from app.services.cf_similarity_math import (
    build_top_k_pairs,
    cosine_similarity,
)


logger = logging.getLogger(__name__)


# ─── Rebuilder ─────────────────────────────────────────────────────────────


class CfMatrixRebuilder:
    """Rebuild the item-item similarity matrix for one branch."""

    MIN_SIMILARITY = 0.05    # below this is noise; don't store
    TOP_K          = 20      # neighbours per item

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def rebuild_for_branch(
        self,
        branch_id: UUID,
        *,
        top_k: int = TOP_K,
        min_similarity: float = MIN_SIMILARITY,
    ) -> int:
        """Recompute the matrix for one branch. Returns rows written.

        S15.9 — rebuilds BOTH the service layer and the category layer,
        in one ``clear + insert`` pass so the cache is consistent.
        """
        # ── 1. Collect (patient, service) interactions ──────────────────
        q = (
            select(Appointment.patient_id, Appointment.service_id)
            .where(
                Appointment.branch_id == branch_id,
                Appointment.status    == AppointmentStatus.COMPLETED,
                Appointment.service_id.is_not(None),
            )
        )
        appt_rows = (await self.db.execute(q)).all()

        # Patients per service
        patients_by_service: dict[UUID, set[UUID]] = defaultdict(set)
        for patient_id, service_id in appt_rows:
            if service_id is None:
                continue
            patients_by_service[service_id].add(patient_id)

        # ── 2. Build the (service → category) lookup so we can derive
        # the category layer from the same appointment data. Skips
        # services with NULL category_id; they contribute to the
        # service layer but not the category layer.
        svc_cat_q = (
            select(Service.id, Service.category_id)
            .where(
                Service.branch_id == branch_id,
                Service.category_id.is_not(None),
            )
        )
        svc_cat_rows = (await self.db.execute(svc_cat_q)).all()
        category_by_service: dict[UUID, UUID] = {sid: cid for sid, cid in svc_cat_rows}

        # Patients per category — derived from the patients_by_service map
        # using the category_by_service lookup. A patient who consumed
        # services in 3 different categories appears in 3 patient sets.
        patients_by_category: dict[UUID, set[UUID]] = defaultdict(set)
        for svc_id, patients in patients_by_service.items():
            cat_id = category_by_service.get(svc_id)
            if cat_id is None:
                continue
            patients_by_category[cat_id].update(patients)

        # ── 3. Compute neighbour lists for both layers ──────────────────
        service_pairs = build_top_k_pairs(
            patients_by_service,
            top_k          = top_k,
            min_similarity = min_similarity,
        )
        category_pairs = build_top_k_pairs(
            patients_by_category,
            top_k          = top_k,
            min_similarity = min_similarity,
        )

        # ── 4. Rewrite the cache: clear + insert ────────────────────────
        await self._clear_branch(branch_id)

        now = datetime.now(timezone.utc)
        rows_written = 0

        for item_a, neighbours in service_pairs.items():
            for item_b, sim in neighbours:
                self.db.add(CfItemSimilarity(
                    branch_id   = branch_id,
                    item_a_id   = item_a,
                    item_a_kind = "service",
                    item_b_id   = item_b,
                    item_b_kind = "service",
                    similarity  = Decimal(str(round(sim, 4))),
                    rebuilt_at  = now,
                ))
                rows_written += 1

        for item_a, neighbours in category_pairs.items():
            for item_b, sim in neighbours:
                self.db.add(CfItemSimilarity(
                    branch_id   = branch_id,
                    item_a_id   = item_a,
                    item_a_kind = "category",
                    item_b_id   = item_b,
                    item_b_kind = "category",
                    similarity  = Decimal(str(round(sim, 4))),
                    rebuilt_at  = now,
                ))
                rows_written += 1

        await self.db.flush()
        logger.info(
            "CF matrix rebuilt for branch %s: %d rows (services=%d, categories=%d)",
            branch_id, rows_written,
            sum(len(v) for v in service_pairs.values()),
            sum(len(v) for v in category_pairs.values()),
        )
        return rows_written

    async def _clear_branch(self, branch_id: UUID) -> None:
        await self.db.execute(
            delete(CfItemSimilarity).where(CfItemSimilarity.branch_id == branch_id)
        )

    async def rebuild_all_branches(self) -> dict[str, int]:
        """Walk every active branch. Returns {branch_id: rows_written}."""
        q = select(Branch.id).where(Branch.is_active.is_(True))
        branch_ids = [r[0] for r in (await self.db.execute(q)).all()]

        out: dict[str, int] = {}
        for bid in branch_ids:
            try:
                out[str(bid)] = await self.rebuild_for_branch(bid)
            except Exception:    # noqa: BLE001
                logger.exception("CF rebuild failed for branch %s", bid)
                out[str(bid)] = -1
        return out
