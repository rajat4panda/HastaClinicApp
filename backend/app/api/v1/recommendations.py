"""
Recommendation Engine — HTTP router (S15-07).

Endpoints:

Patient-scoped reads:
  GET   /patients/{pid}/recommendations             OPEN+SNOOZED, score DESC
  GET   /patients/{pid}/recommendations/history     all statuses, score DESC

Per-rec lifecycle:
  POST  /recommendations/{rec_id}/snooze           snooze N days
  POST  /recommendations/{rec_id}/dismiss          dismiss with reason
  POST  /recommendations/{rec_id}/mark_shown       stamp first-shown audit row

Recompute:
  POST  /patients/{pid}/recommendations/recompute  per-patient on-demand

Branch-level reads:
  GET   /branches/{bid}/recommendations/summary    dashboard widget payload
  GET   /branches/{bid}/recommendations/conversion conversion report (per type)

Branch-level config:
  GET   /branches/{bid}/recommendations/settings   eligibility config
  PATCH /branches/{bid}/recommendations/settings   update (BRANCH_MGR+)

Audit / introspection:
  GET   /recommendations/{rec_id}/interactions     append-only log

Authorisation
-------------
- Patient-scoped reads: any staff member with access to that patient
  (the existing patient_guard handles cross-branch).
- Per-rec lifecycle: any staff member.
- Branch-level reads and config: BRANCH_MGR+ (or SUPER_ADMIN).
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.db.models.branch import Branch
from app.db.models.patient import Patient
from app.db.models.recommendation import (
    Recommendation,
    RecommendationInteraction,
)
from app.db.models.user import User
from app.schemas.recommendation import (
    BranchRecSettings,
    BranchRecSettingsUpdate,
    BranchRecommendationSummary,
    ConversionReport,
    RecommendationDismiss,
    RecommendationInteractionOut,
    RecommendationOut,
    RecommendationSnooze,
)
from app.services.recommendation_service import (
    PatientIneligibleError,
    RecNotFoundError,
    RecommendationError,
    RecommendationService,
)


router = APIRouter(tags=["recommendations"])


def _require_staff(current_user: User = Depends(get_current_user)) -> User:
    if current_user is None or not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    return current_user


def _require_branch_mgr(current_user: User = Depends(_require_staff)) -> User:
    role_val = current_user.role.value if hasattr(current_user.role, "value") else str(current_user.role)
    if role_val not in ("BRANCH_MGR", "SUPER_ADMIN"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="this endpoint requires Branch Manager privileges",
        )
    return current_user


def _branch_guard(user: User, branch_id: UUID) -> None:
    role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
    if role_val == "SUPER_ADMIN":
        return
    if str(user.branch_id) != str(branch_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="cannot access another branch",
        )


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, RecNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, PatientIneligibleError):
        return HTTPException(status_code=status.HTTP_412_PRECONDITION_FAILED, detail=str(exc))
    if isinstance(exc, RecommendationError):
        msg = str(exc)
        if "not found" in msg:
            return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


async def _resolve_patient(db: AsyncSession, patient_id: UUID, user: User) -> Patient:
    patient = await db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="patient not found")
    _branch_guard(user, patient.branch_id)
    return patient


# ─── Patient-scoped reads ──────────────────────────────────────────────────


@router.get(
    "/patients/{patient_id}/recommendations",
    response_model=list[RecommendationOut],
    summary="List OPEN + SNOOZED recommendations for one patient",
)
async def list_recommendations(
    patient_id: UUID,
    limit:  int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0,  ge=0),
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
):
    await _resolve_patient(db, patient_id, current_user)
    svc = RecommendationService(db)
    recs = await svc.list_for_patient(patient_id, limit=limit, offset=offset)
    # Stamp first-shown audit rows (idempotent — only logs once per rec)
    await svc.mark_shown([r.id for r in recs])
    await db.commit()
    return [RecommendationOut.model_validate(r) for r in recs]


@router.get(
    "/patients/{patient_id}/recommendations/history",
    response_model=list[RecommendationOut],
    summary="All recommendations (any status) for one patient",
)
async def list_recommendation_history(
    patient_id: UUID,
    limit:  int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0,   ge=0),
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
):
    await _resolve_patient(db, patient_id, current_user)
    svc = RecommendationService(db)
    recs = await svc.list_for_patient(
        patient_id, include_history=True, limit=limit, offset=offset,
    )
    return [RecommendationOut.model_validate(r) for r in recs]


# ─── Per-rec lifecycle ─────────────────────────────────────────────────────


async def _resolve_rec(db: AsyncSession, rec_id: UUID, user: User) -> Recommendation:
    rec = await db.get(Recommendation, rec_id)
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="recommendation not found")
    _branch_guard(user, rec.branch_id)
    return rec


@router.post(
    "/recommendations/{rec_id}/snooze",
    response_model=RecommendationOut,
    summary="Snooze a recommendation (default 14 days)",
)
async def snooze_rec(
    rec_id: UUID,
    body:   RecommendationSnooze | None = None,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
):
    await _resolve_rec(db, rec_id, current_user)
    svc = RecommendationService(db)
    try:
        rec = await svc.snooze(
            rec_id,
            days     = (body.days if body else 14),
            actor_id = current_user.id,
            note     = (body.note if body else None),
        )
    except Exception as exc:                                      # noqa: BLE001
        raise _map_err(exc)
    await db.commit()
    return RecommendationOut.model_validate(rec)


@router.post(
    "/recommendations/{rec_id}/dismiss",
    response_model=RecommendationOut,
    summary="Dismiss a recommendation permanently (requires reason)",
)
async def dismiss_rec(
    rec_id: UUID,
    body:   RecommendationDismiss,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
):
    await _resolve_rec(db, rec_id, current_user)
    svc = RecommendationService(db)
    try:
        rec = await svc.dismiss(rec_id, reason=body.reason, actor_id=current_user.id)
    except Exception as exc:                                      # noqa: BLE001
        raise _map_err(exc)
    await db.commit()
    return RecommendationOut.model_validate(rec)


@router.post(
    "/recommendations/{rec_id}/mark_shown",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Stamp first-shown audit row (idempotent)",
)
async def mark_shown(
    rec_id: UUID,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
):
    await _resolve_rec(db, rec_id, current_user)
    svc = RecommendationService(db)
    await svc.mark_shown([rec_id])
    await db.commit()


# ─── Recompute ─────────────────────────────────────────────────────────────


@router.post(
    "/patients/{patient_id}/recommendations/recompute",
    response_model=list[RecommendationOut],
    summary="Force-recompute one patient's recommendations now",
)
async def recompute_for_patient(
    patient_id: UUID,
    force: bool = Query(default=False, description=(
        "If true, bypass the branch eligibility gate. Useful for QA and "
        "for staff who want to see what the engine would produce."
    )),
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
):
    await _resolve_patient(db, patient_id, current_user)
    svc = RecommendationService(db)
    try:
        recs = await svc.recompute_for_patient(patient_id, force=force)
    except Exception as exc:                                      # noqa: BLE001
        raise _map_err(exc)
    await db.commit()
    return [RecommendationOut.model_validate(r) for r in recs]


# ─── Branch reads ──────────────────────────────────────────────────────────


@router.get(
    "/branches/{branch_id}/recommendations/summary",
    response_model=BranchRecommendationSummary,
    summary="Branch-wide rec summary for the dashboard widget",
)
async def branch_summary(
    branch_id: UUID,
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
):
    _branch_guard(current_user, branch_id)
    svc = RecommendationService(db)
    data = await svc.branch_summary(branch_id)
    return BranchRecommendationSummary.model_validate(data)


@router.get(
    "/branches/{branch_id}/recommendations/conversion",
    response_model=ConversionReport,
    summary="Per-type conversion report over the last N days",
)
async def conversion_report(
    branch_id: UUID,
    days: int = Query(default=90, ge=7, le=730),
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
):
    _branch_guard(current_user, branch_id)
    svc = RecommendationService(db)
    data = await svc.conversion_report(branch_id, period_days=days)
    return ConversionReport.model_validate(data)


# ─── Settings ──────────────────────────────────────────────────────────────


@router.get(
    "/branches/{branch_id}/recommendations/settings",
    response_model=BranchRecSettings,
    summary="Get the per-branch recommendation eligibility config",
)
async def get_settings(
    branch_id: UUID,
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
):
    _branch_guard(current_user, branch_id)
    branch = await db.get(Branch, branch_id)
    if branch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="branch not found")
    return BranchRecSettings(
        min_completed_appointments     = getattr(branch, "rec_min_completed_appointments", 5),
        require_progress_measurement   = getattr(branch, "rec_require_progress_measurement", True),
    )


@router.patch(
    "/branches/{branch_id}/recommendations/settings",
    response_model=BranchRecSettings,
    summary="Update the per-branch recommendation eligibility config",
)
async def update_settings(
    branch_id: UUID,
    body: BranchRecSettingsUpdate,
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
):
    _branch_guard(current_user, branch_id)
    branch = await db.get(Branch, branch_id)
    if branch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="branch not found")

    if body.min_completed_appointments is not None:
        branch.rec_min_completed_appointments = body.min_completed_appointments
    if body.require_progress_measurement is not None:
        branch.rec_require_progress_measurement = body.require_progress_measurement

    await db.commit()
    return BranchRecSettings(
        min_completed_appointments     = branch.rec_min_completed_appointments,
        require_progress_measurement   = branch.rec_require_progress_measurement,
    )


# ─── Audit log ─────────────────────────────────────────────────────────────


@router.get(
    "/recommendations/{rec_id}/interactions",
    response_model=list[RecommendationInteractionOut],
    summary="Append-only audit log for one recommendation",
)
async def list_interactions(
    rec_id: UUID,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
):
    await _resolve_rec(db, rec_id, current_user)
    q = (
        select(RecommendationInteraction)
        .where(RecommendationInteraction.recommendation_id == rec_id)
        .order_by(RecommendationInteraction.occurred_at.desc())
    )
    rows = list((await db.execute(q)).scalars().all())
    return [RecommendationInteractionOut.model_validate(r) for r in rows]
