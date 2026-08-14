"""
Staff Incentive Engine — HTTP router (S14-04).

Staff-facing endpoints:
  GET   /me/incentives/live             current-user "earned so far"
  GET   /staff/{sid}/incentives/live    manager view of any staff

Branch / management:
  GET   /branches/{bid}/incentives/summary           leaderboard + totals
  GET   /branches/{bid}/incentives/periods           list periods (paged)
  POST  /branches/{bid}/incentives/periods           open next period
  POST  /branches/{bid}/incentives/periods/{pid}/finalize    close a period
  GET   /branches/{bid}/incentives/periods/{pid}/statements  payout statements
  GET   /branches/{bid}/incentives/rules             list rules
  POST  /branches/{bid}/incentives/rules             create rule (deactivates current)
  PATCH /incentives/rules/{rid}                      toggle is_active, edit weights
  POST  /branches/{bid}/incentives/adjustments       record a manual adjustment

Authorisation
-------------
- /me endpoints: any authenticated user reads their own row.
- staff/{sid} read: same branch, or BRANCH_MGR+, or SUPER_ADMIN.
- branch endpoints: BRANCH_MGR+ for the branch (or SUPER_ADMIN).
- rule edits and period finalize: BRANCH_MGR+ only.
- adjustments: BRANCH_MGR+ only (the reason field becomes the audit log).
"""
from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.db.models.incentive import (
    CommissionRule,
    PayoutPeriod,
    PayoutPeriodStatus,
    StaffPayoutStatement,
)
from app.db.models.user import User
from app.schemas.incentive import (
    BranchIncentiveSummary,
    CommissionAdjustment,
    CommissionEventOut,
    CommissionRuleCreate,
    CommissionRuleOut,
    PayoutPeriodCreate,
    PayoutPeriodFinalize,
    PayoutPeriodOut,
    StaffLiveEarnings,
    StaffPayoutStatementOut,
)
from app.services.incentive_service import (
    IncentiveError,
    IncentiveService,
    NoActiveRuleError,
    PeriodClosedError,
)


router = APIRouter(tags=["incentives"])


def _require_staff(current_user: User = Depends(get_current_user)) -> User:
    if current_user is None or not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    return current_user


def _require_branch_mgr(current_user: User = Depends(_require_staff)) -> User:
    role = getattr(current_user, "role", None)
    role_val = role.value if hasattr(role, "value") else str(role)
    if role_val not in ("BRANCH_MGR", "SUPER_ADMIN"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="this endpoint requires Branch Manager privileges",
        )
    return current_user


def _branch_guard(user: User, branch_id: UUID) -> None:
    """Non-super-admins may only read their own branch."""
    role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
    if role_val == "SUPER_ADMIN":
        return
    if str(user.branch_id) != str(branch_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="cannot access another branch",
        )


def _map_err(exc: IncentiveError) -> HTTPException:
    if isinstance(exc, PeriodClosedError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, NoActiveRuleError):
        return HTTPException(status_code=status.HTTP_412_PRECONDITION_FAILED, detail=str(exc))
    msg = str(exc)
    if "not found" in msg:
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)


# ─── Live earnings (staff-facing) ──────────────────────────────────────────


@router.get(
    "/me/incentives/live",
    response_model=StaffLiveEarnings,
    summary="Current user's earned-so-far in the open period",
)
async def my_live_earnings(
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> StaffLiveEarnings:
    svc = IncentiveService(db)
    try:
        data = await svc.live_earnings_for_staff(current_user.id)
    except IncentiveError as exc:
        raise _map_err(exc)
    return StaffLiveEarnings.model_validate(data)


@router.get(
    "/staff/{staff_id}/incentives/live",
    response_model=StaffLiveEarnings,
    summary="Manager view of any staff's earned-so-far",
)
async def staff_live_earnings(
    staff_id: UUID,
    current_user: User = Depends(_require_staff),
    db: AsyncSession = Depends(get_db),
) -> StaffLiveEarnings:
    # Allow self-read regardless of role.
    if staff_id != current_user.id:
        # Otherwise require manager — and same branch.
        role_val = current_user.role.value if hasattr(current_user.role, "value") else str(current_user.role)
        if role_val not in ("BRANCH_MGR", "SUPER_ADMIN"):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)
        if role_val != "SUPER_ADMIN":
            target = await db.get(User, staff_id)
            if target is None or str(target.branch_id) != str(current_user.branch_id):
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)
    svc = IncentiveService(db)
    try:
        data = await svc.live_earnings_for_staff(staff_id)
    except IncentiveError as exc:
        raise _map_err(exc)
    return StaffLiveEarnings.model_validate(data)


# ─── Branch summary ────────────────────────────────────────────────────────


@router.get(
    "/branches/{branch_id}/incentives/summary",
    response_model=BranchIncentiveSummary,
    summary="Branch-wide commission summary + leaderboard",
)
async def branch_summary(
    branch_id: UUID,
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> BranchIncentiveSummary:
    _branch_guard(current_user, branch_id)
    svc = IncentiveService(db)
    data = await svc.branch_summary(branch_id)
    return BranchIncentiveSummary.model_validate(data)


# ─── Periods ───────────────────────────────────────────────────────────────


@router.get(
    "/branches/{branch_id}/incentives/periods",
    response_model=list[PayoutPeriodOut],
    summary="List payout periods for a branch (newest first)",
)
async def list_periods(
    branch_id: UUID,
    limit: int = Query(default=24, ge=1, le=120),
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> list[PayoutPeriodOut]:
    _branch_guard(current_user, branch_id)
    stmt = (
        select(PayoutPeriod)
        .where(PayoutPeriod.branch_id == branch_id)
        .order_by(PayoutPeriod.start_date.desc())
        .limit(limit)
    )
    rows = list((await db.execute(stmt)).scalars().all())
    return [PayoutPeriodOut.model_validate(r) for r in rows]


@router.post(
    "/branches/{branch_id}/incentives/periods",
    response_model=PayoutPeriodOut,
    status_code=status.HTTP_201_CREATED,
    summary="Open a new period (no-op if one is already open)",
)
async def open_period(
    branch_id: UUID,
    body: PayoutPeriodCreate | None = None,
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> PayoutPeriodOut:
    _branch_guard(current_user, branch_id)
    svc = IncentiveService(db)
    # If body is provided with explicit dates, use them; otherwise auto.
    if body and body.start_date and body.end_date_exclusive:
        period = PayoutPeriod(
            branch_id          = branch_id,
            start_date         = body.start_date,
            end_date_exclusive = body.end_date_exclusive,
            status             = PayoutPeriodStatus.OPEN,
        )
        db.add(period)
        await db.flush()
    else:
        period = await svc.open_period_if_needed(branch_id)
    await db.commit()
    return PayoutPeriodOut.model_validate(period)


@router.post(
    "/branches/{branch_id}/incentives/periods/{period_id}/finalize",
    response_model=PayoutPeriodOut,
    summary="Finalize (close) a payout period",
)
async def finalize_period(
    branch_id: UUID,
    period_id: UUID,
    body: PayoutPeriodFinalize | None = None,
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> PayoutPeriodOut:
    _branch_guard(current_user, branch_id)
    svc = IncentiveService(db)
    try:
        period, _ = await svc.finalize_period(
            period_id,
            finalized_by = current_user.id,
            note         = (body.note if body else None),
        )
    except IncentiveError as exc:
        raise _map_err(exc)
    await db.commit()
    return PayoutPeriodOut.model_validate(period)


@router.get(
    "/branches/{branch_id}/incentives/periods/{period_id}/statements",
    response_model=list[StaffPayoutStatementOut],
    summary="Per-staff payout statements for a period",
)
async def list_statements(
    branch_id: UUID,
    period_id: UUID,
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> list[StaffPayoutStatementOut]:
    _branch_guard(current_user, branch_id)
    stmt = (
        select(StaffPayoutStatement)
        .where(StaffPayoutStatement.payout_period_id == period_id)
        .order_by(StaffPayoutStatement.total_payable.desc())
    )
    rows = list((await db.execute(stmt)).scalars().all())
    return [StaffPayoutStatementOut.model_validate(r) for r in rows]


# ─── Rules ─────────────────────────────────────────────────────────────────


@router.get(
    "/branches/{branch_id}/incentives/rules",
    response_model=list[CommissionRuleOut],
    summary="List commission rules for a branch (active first)",
)
async def list_rules(
    branch_id: UUID,
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> list[CommissionRuleOut]:
    _branch_guard(current_user, branch_id)
    stmt = (
        select(CommissionRule)
        .where(CommissionRule.branch_id == branch_id)
        .order_by(CommissionRule.is_active.desc(), CommissionRule.effective_from.desc())
    )
    rows = list((await db.execute(stmt)).scalars().all())
    return [CommissionRuleOut.model_validate(r) for r in rows]


@router.post(
    "/branches/{branch_id}/incentives/rules",
    response_model=CommissionRuleOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new commission rule. The previous active rule is deactivated.",
)
async def create_rule(
    branch_id: UUID,
    body: CommissionRuleCreate,
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> CommissionRuleOut:
    _branch_guard(current_user, branch_id)

    # Deactivate the existing active rule, if any. The partial unique index
    # on (branch_id) WHERE is_active=true would otherwise reject the insert.
    existing_q = select(CommissionRule).where(
        CommissionRule.branch_id == branch_id,
        CommissionRule.is_active.is_(True),
    )
    existing = (await db.execute(existing_q)).scalar_one_or_none()
    if existing is not None:
        existing.is_active = False

    rule = CommissionRule(
        branch_id      = branch_id,
        name           = body.name,
        kind           = body.kind,
        weights_jsonb  = body.weights_jsonb,
        is_active      = True,
        effective_from = body.effective_from or date.today(),
    )
    db.add(rule)
    await db.commit()
    return CommissionRuleOut.model_validate(rule)


# ─── Adjustments ───────────────────────────────────────────────────────────


@router.post(
    "/branches/{branch_id}/incentives/adjustments",
    response_model=CommissionEventOut,
    status_code=status.HTTP_201_CREATED,
    summary="Record a manual commission adjustment (positive or negative)",
)
async def record_adjustment(
    branch_id: UUID,
    body: CommissionAdjustment,
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> CommissionEventOut:
    _branch_guard(current_user, branch_id)
    svc = IncentiveService(db)
    try:
        ev = await svc.record_adjustment(
            branch_id   = branch_id,
            staff_id    = body.staff_id,
            amount      = body.amount,
            reason      = body.reason,
            period_id   = body.period_id,
            recorded_by = current_user.id,
        )
    except IncentiveError as exc:
        raise _map_err(exc)
    await db.commit()
    return CommissionEventOut.model_validate(ev)


# ─── Category breakdown (S15.8) ────────────────────────────────────────────


@router.get(
    "/branches/{branch_id}/incentives/category-breakdown",
    summary="Commission breakdown by service category for a period",
)
async def category_breakdown(
    branch_id: UUID,
    period_id: UUID | None = Query(default=None),
    current_user: User = Depends(_require_branch_mgr),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    _branch_guard(current_user, branch_id)
    svc = IncentiveService(db)
    try:
        return await svc.category_breakdown(branch_id, period_id=period_id)
    except IncentiveError as exc:
        raise _map_err(exc)
