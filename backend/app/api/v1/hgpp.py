"""
HGPP doctor-pay engine — HTTP router. S31-05.

All endpoints live under the branch, mirroring the S14 incentive router:

  GET  /branches/{bid}/hgpp/rate-card                 active card (or workbook defaults)
  PUT  /branches/{bid}/hgpp/rate-card                 save new active card (versioned)
  GET  /branches/{bid}/hgpp/participants              list scheme participants
  GET  /branches/{bid}/hgpp/eligible-staff            doctors of the branch
  PUT  /branches/{bid}/hgpp/participants              upsert participant + salary
  GET  /branches/{bid}/hgpp/worksheet?fy_start=       12-month grid, all doctors
  PUT  /branches/{bid}/hgpp/months/{staff}/{month}    save manual monthly inputs
  POST /branches/{bid}/hgpp/months/{staff}/{month}/lock     freeze the month
  POST /branches/{bid}/hgpp/months/{staff}/{month}/unlock   SUPER_ADMIN escape hatch
  GET  /branches/{bid}/hgpp/statement?month=          payout statement, all doctors
  GET  /branches/{bid}/hgpp/year-summary?fy_start=    FY dashboard

Authorisation: BRANCH_MGR of the branch or SUPER_ADMIN everywhere;
unlock is SUPER_ADMIN only. Doctors read their own numbers through the
existing /me incentive surface later (deliberately not in S31 — the
sheet is an owner/manager tool).

NOTE: no ``from __future__ import annotations`` in router files —
conflicts with slowapi decorators + Pydantic 2 (see project learnings).
"""
from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.db.models.user import User, UserRole
from app.schemas.hgpp import (
    HgppLockIn,
    HgppMonthlyInputsPut,
    HgppParticipantUpsert,
    HgppRateCardPut,
    HgppUnlockIn,
)
from app.services.hgpp_service import (
    HgppError,
    HgppService,
    MonthLockedError,
    NotParticipantError,
)

router = APIRouter(tags=["hgpp"])


def _require_branch_mgr(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role not in (UserRole.BRANCH_MGR, UserRole.SUPER_ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "branch manager role required")
    return current_user


def _branch_guard(user: User, branch_id: UUID) -> None:
    if user.role == UserRole.SUPER_ADMIN:
        return
    if user.branch_id != branch_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "wrong branch")


def _map_err(exc: HgppError) -> HTTPException:
    if isinstance(exc, MonthLockedError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, NotParticipantError):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))


def _default_fy_start() -> date:
    """Indian FY: Apr–Mar. Today in Jan–Mar belongs to the FY that
    started the previous April."""
    today = date.today()
    year = today.year if today.month >= 4 else today.year - 1
    return date(year, 4, 1)


# ── Rate card ───────────────────────────────────────────────────────────────

@router.get("/branches/{branch_id}/hgpp/rate-card")
async def get_rate_card(
    branch_id: UUID,
    user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _branch_guard(user, branch_id)
    return await HgppService(db).get_rate_card(branch_id)


@router.put("/branches/{branch_id}/hgpp/rate-card")
async def put_rate_card(
    branch_id: UUID,
    body: HgppRateCardPut,
    user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _branch_guard(user, branch_id)
    svc = HgppService(db)
    try:
        await svc.put_rate_card(
            branch_id, body.config, body.name, body.effective_from, body.note)
    except HgppError as exc:
        raise _map_err(exc)
    except Exception as exc:  # config parse errors from hgpp_calc
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"invalid rate card config: {exc}")
    await db.commit()
    return await svc.get_rate_card(branch_id)


# ── Participants ────────────────────────────────────────────────────────────

@router.get("/branches/{branch_id}/hgpp/participants")
async def list_participants(
    branch_id: UUID,
    user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    _branch_guard(user, branch_id)
    rows = await HgppService(db).list_participants(branch_id)
    return [{
        "id": str(r.id),
        "staff_id": str(r.staff_id),
        "staff_name": getattr(r.staff, "full_name", None),
        "base_salary_monthly": str(r.base_salary_monthly),
        "is_active": r.is_active,
    } for r in rows]


@router.get("/branches/{branch_id}/hgpp/eligible-staff")
async def eligible_staff(
    branch_id: UUID,
    user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    _branch_guard(user, branch_id)
    rows = await HgppService(db).eligible_staff(branch_id)
    return [{"staff_id": str(u.id), "full_name": u.full_name} for u in rows]


@router.put("/branches/{branch_id}/hgpp/participants")
async def upsert_participant(
    branch_id: UUID,
    body: HgppParticipantUpsert,
    user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _branch_guard(user, branch_id)
    try:
        row = await HgppService(db).upsert_participant(
            branch_id, body.staff_id, body.base_salary_monthly, body.is_active)
    except HgppError as exc:
        raise _map_err(exc)
    await db.commit()
    return {
        "id": str(row.id),
        "staff_id": str(row.staff_id),
        "base_salary_monthly": str(row.base_salary_monthly),
        "is_active": row.is_active,
    }


# ── Worksheet / inputs / lock ──────────────────────────────────────────────

@router.get("/branches/{branch_id}/hgpp/worksheet")
async def worksheet(
    branch_id: UUID,
    fy_start: date | None = Query(default=None),
    user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _branch_guard(user, branch_id)
    return await HgppService(db).worksheet(branch_id, fy_start or _default_fy_start())


@router.put("/branches/{branch_id}/hgpp/months/{staff_id}/{month}")
async def put_monthly_inputs(
    branch_id: UUID,
    staff_id: UUID,
    month: date,
    body: HgppMonthlyInputsPut,
    user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _branch_guard(user, branch_id)
    try:
        rec = await HgppService(db).put_monthly_inputs(
            branch_id, staff_id, month, body.model_dump(exclude_unset=True))
    except HgppError as exc:
        raise _map_err(exc)
    await db.commit()
    return {"ok": True, "month": rec.month.isoformat(), "status": rec.status}


@router.post("/branches/{branch_id}/hgpp/months/{staff_id}/{month}/lock")
async def lock_month(
    branch_id: UUID,
    staff_id: UUID,
    month: date,
    body: HgppLockIn,
    user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _branch_guard(user, branch_id)
    try:
        rec = await HgppService(db).lock_month(
            branch_id, staff_id, month, user.id, body.note)
    except HgppError as exc:
        raise _map_err(exc)
    await db.commit()
    return {
        "ok": True, "status": rec.status,
        "locked_at": rec.locked_at.isoformat() if rec.locked_at else None,
        "total_take_home": str(rec.snap_total_take_home),
    }


@router.post("/branches/{branch_id}/hgpp/months/{staff_id}/{month}/unlock")
async def unlock_month(
    branch_id: UUID,
    staff_id: UUID,
    month: date,
    body: HgppUnlockIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if user.role != UserRole.SUPER_ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "unlocking a paid month requires SUPER_ADMIN")
    try:
        rec = await HgppService(db).unlock_month(branch_id, staff_id, month, body.note)
    except HgppError as exc:
        raise _map_err(exc)
    await db.commit()
    return {"ok": True, "status": rec.status}


# ── Statement / year summary ───────────────────────────────────────────────

@router.get("/branches/{branch_id}/hgpp/statement")
async def payout_statement(
    branch_id: UUID,
    month: date = Query(...),
    user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _branch_guard(user, branch_id)
    return await HgppService(db).payout_statement(branch_id, month)


@router.get("/branches/{branch_id}/hgpp/year-summary")
async def year_summary(
    branch_id: UUID,
    fy_start: date | None = Query(default=None),
    user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _branch_guard(user, branch_id)
    return await HgppService(db).year_summary(branch_id, fy_start or _default_fy_start())
