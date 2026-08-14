"""
Lead scoring router — S12-01.

Three endpoints on top of the existing leads CRUD:

  GET   /api/v1/leads/{lid}/score                    — score + factors
  POST  /api/v1/leads/{lid}/score/recompute          — force a recompute
  POST  /api/v1/leads/score/recompute_batch          — sweep a branch

The existing ``GET /api/v1/leads`` endpoint also gains a ``sort_by``
query parameter ("score" | "created_at"). That change lives in
``app/api/v1/leads.py`` rather than here, so all three filter-and-list
parameters stay in one place.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.db.models.lead import Lead
from app.db.models.user import User
from app.schemas.lead_scoring import (
    LeadScoreBatchRecomputeResponse,
    LeadScoreOut,
)
from app.services.lead_scoring_service import LeadScoringService


router = APIRouter(prefix="/leads", tags=["lead-scoring"])


def _require_staff(current_user: User = Depends(get_current_user)) -> User:
    if current_user is None or not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    return current_user


@router.get(
    "/{lead_id}/score",
    response_model=LeadScoreOut,
    summary="Get the current score + factor breakdown for one lead",
)
async def get_lead_score(
    lead_id: UUID,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> LeadScoreOut:
    lead = await db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="lead not found")
    return LeadScoreOut(
        lead_id    = lead.id,
        score      = lead.score or 0,
        bucket     = (lead.score_bucket.value
                      if hasattr(lead.score_bucket, "value")
                      else (lead.score_bucket or "COLD")),
        factors    = lead.score_factors or [],
        updated_at = lead.score_updated_at,
    )


@router.post(
    "/{lead_id}/score/recompute",
    response_model=LeadScoreOut,
    summary="Force-recompute a single lead's score",
)
async def recompute_one(
    lead_id: UUID,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> LeadScoreOut:
    lead = await db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="lead not found")
    svc = LeadScoringService(db)
    result = await svc.recompute(lead)
    await db.commit()
    return LeadScoreOut(
        lead_id    = lead.id,
        score      = result.score,
        bucket     = result.bucket,
        factors    = result.factors_jsonb,
        updated_at = lead.score_updated_at,
    )


@router.post(
    "/score/recompute_batch",
    response_model=LeadScoreBatchRecomputeResponse,
    summary="Recompute scores for every open lead in a branch (or globally)",
)
async def recompute_batch(
    branch_id: UUID | None = Query(default=None),
    limit:     int         = Query(default=500, ge=1, le=5000),
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> LeadScoreBatchRecomputeResponse:
    # Non-super-admins can only sweep their own branch.
    if (current_user.branch_id and branch_id is not None
            and str(current_user.branch_id) != str(branch_id)
            and getattr(current_user, "role", None) != "super_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="cannot recompute scores outside your branch",
        )
    if branch_id is None and current_user.branch_id is not None \
            and getattr(current_user, "role", None) != "super_admin":
        # Default to caller's branch when not specified.
        branch_id = current_user.branch_id

    svc = LeadScoringService(db)
    counters = await svc.recompute_batch(branch_id=branch_id, limit=limit)
    await db.commit()
    return LeadScoreBatchRecomputeResponse(
        scanned   = counters["scanned"],
        changed   = counters["changed"],
        promoted  = counters["promoted"],
        branch_id = branch_id,
    )
