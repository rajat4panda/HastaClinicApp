"""
Clinical progress routers — S11-01.

Staff (auth-required) endpoints:
  POST   /api/v1/patients/{pid}/progress/measurements        record measurement
  GET    /api/v1/patients/{pid}/progress/measurements        list measurements
  GET    /api/v1/patients/{pid}/progress/trend?days=90       trend + summary
  POST   /api/v1/patients/{pid}/progress/goal                set goal
  PATCH  /api/v1/progress/goals/{gid}/close                  close goal
  GET    /api/v1/branches/{bid}/progress/alerts              open alerts feed
  PATCH  /api/v1/progress/alerts/{aid}                       acknowledge / dismiss

Customer (auth-required) endpoints live in
``app/api/v1/customer/progress.py`` and use the patient resolved from the
session, so the customer can never read someone else's history.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.db.models.progress import (
    MeasurementGoalStatus,
    MeasurementSource,
    ProgressAlertStatus,
)
from app.db.models.user import User
from app.schemas.progress import (
    AlertAck,
    AlertOut,
    GoalClose,
    GoalCreate,
    GoalOut,
    MeasurementCreate,
    MeasurementOut,
    TrendResponse,
)
from app.services.progress_service import (
    GoalExistsError,
    ProgressError,
    ProgressService,
)


router = APIRouter(tags=["progress"])


def _require_staff(current_user: User = Depends(get_current_user)) -> User:
    if current_user is None or not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    return current_user


def _map_err(exc: ProgressError) -> HTTPException:
    if isinstance(exc, GoalExistsError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    msg = str(exc)
    if "not found" in msg:
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)


# ─── Measurements (per-patient) ────────────────────────────────────────────


@router.post(
    "/patients/{patient_id}/progress/measurements",
    response_model=MeasurementOut,
    status_code=status.HTTP_201_CREATED,
    summary="Record a measurement (weight, BMI inputs, tape measures)",
)
async def record_measurement(
    patient_id: UUID,
    body: MeasurementCreate,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> MeasurementOut:
    svc = ProgressService(db)
    # Branch comes from the current user — staff can only enter
    # measurements for their own branch's patients.
    if not current_user.branch_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="staff user has no branch_id; cannot resolve scope",
        )
    try:
        row = await svc.record_measurement(
            patient_id     = patient_id,
            branch_id      = current_user.branch_id,
            measured_on    = body.measured_on,
            source         = MeasurementSource(body.source),
            weight_kg      = body.weight_kg,
            height_cm      = body.height_cm,
            body_fat_pct   = body.body_fat_pct,
            measurements_jsonb = body.measurements_jsonb,
            appointment_id = body.appointment_id,
            recorded_by    = current_user.id,
            note           = body.note,
        )
    except ProgressError as exc:
        raise _map_err(exc)
    await db.commit()
    return MeasurementOut.model_validate(row)


@router.get(
    "/patients/{patient_id}/progress/measurements",
    response_model=list[MeasurementOut],
    summary="List measurements for a patient (newest first)",
)
async def list_measurements(
    patient_id: UUID,
    limit:  int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0,  ge=0),
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> list[MeasurementOut]:
    svc = ProgressService(db)
    rows = await svc.list_measurements(patient_id, limit=limit, offset=offset)
    return [MeasurementOut.model_validate(r) for r in rows]


@router.get(
    "/patients/{patient_id}/progress/trend",
    response_model=TrendResponse,
    summary="Aggregate progress timeline + summary for a window",
)
async def progress_trend(
    patient_id: UUID,
    days: int = Query(default=90, ge=7, le=365),
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> TrendResponse:
    svc = ProgressService(db)
    data = await svc.compute_trend(patient_id, window_days=days)
    return TrendResponse.model_validate(data)


# ─── Goals ─────────────────────────────────────────────────────────────────


@router.post(
    "/patients/{patient_id}/progress/goal",
    response_model=GoalOut,
    status_code=status.HTTP_201_CREATED,
    summary="Set a measurement goal (one ACTIVE goal per patient)",
)
async def set_goal(
    patient_id: UUID,
    body: GoalCreate,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> GoalOut:
    svc = ProgressService(db)
    if not current_user.branch_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="staff user has no branch_id; cannot resolve scope",
        )
    try:
        goal = await svc.set_goal(
            patient_id   = patient_id,
            branch_id    = current_user.branch_id,
            start_date   = body.start_date,
            target_date  = body.target_date,
            target_jsonb = body.target_jsonb,
            baseline_jsonb = body.baseline_jsonb,
            description  = body.description,
            created_by   = current_user.id,
        )
    except ProgressError as exc:
        raise _map_err(exc)
    await db.commit()
    return GoalOut.model_validate(goal)


@router.patch(
    "/progress/goals/{goal_id}/close",
    response_model=GoalOut,
    summary="Mark a goal ACHIEVED or ABANDONED",
)
async def close_goal(
    goal_id: UUID,
    body: GoalClose,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> GoalOut:
    svc = ProgressService(db)
    try:
        goal = await svc.close_goal(
            goal_id,
            status = MeasurementGoalStatus(body.status),
            reason = body.reason,
        )
    except ProgressError as exc:
        raise _map_err(exc)
    await db.commit()
    return GoalOut.model_validate(goal)


# ─── Alerts ────────────────────────────────────────────────────────────────


@router.get(
    "/branches/{branch_id}/progress/alerts",
    response_model=list[AlertOut],
    summary="Open progress alerts for a branch (newest first)",
)
async def list_open_alerts(
    branch_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> list[AlertOut]:
    # Staff can only see alerts for their own branch (super_admin can
    # pass any branch_id — checked by branch_id != current_user.branch_id
    # combined with role).
    if (current_user.branch_id and
        str(current_user.branch_id) != str(branch_id) and
        getattr(current_user, "role", None) != "super_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="cannot view alerts outside your branch",
        )
    svc = ProgressService(db)
    rows = await svc.list_open_alerts_for_branch(branch_id, limit=limit)
    return [AlertOut.model_validate(r) for r in rows]


@router.patch(
    "/progress/alerts/{alert_id}",
    response_model=AlertOut,
    summary="Acknowledge, dismiss, or resolve an open alert",
)
async def acknowledge_alert(
    alert_id: UUID,
    body: AlertAck,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> AlertOut:
    svc = ProgressService(db)
    try:
        row = await svc.acknowledge_alert(
            alert_id,
            new_status = ProgressAlertStatus(body.status),
            user_id    = current_user.id,
            reason     = body.reason,
        )
    except ProgressError as exc:
        raise _map_err(exc)
    await db.commit()
    return AlertOut.model_validate(row)
