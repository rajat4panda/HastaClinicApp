"""
Lead allocation endpoints — S17-A.

  GET    /allocation/rules            list (BRANCH_MGR sees own branch + global)
  POST   /allocation/rules            create
  PATCH  /allocation/rules/{id}       partial update (incl. enable/disable)
  DELETE /allocation/rules/{id}       hard delete (rules carry no history;
                                      the activity log is the audit trail)
  GET    /allocation/workload         open-lead counts per user

Role policy: rules are configuration → BRANCH_MGR + SUPER_ADMIN only.
Workload is readable by any staff (it powers the LeadsPage strip that
front desk also sees). BRANCH_MGR can only create/edit rules scoped to
their own branch; global rules (branch_id NULL) are SUPER_ADMIN-only.
"""
from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.db.models.user import User, UserRole
from app.schemas.allocation import (
    AllocationRuleCreate,
    AllocationRuleOut,
    AllocationRuleUpdate,
    WorkloadRow,
)
from app.services.allocation_service import AllocationError, AllocationService

router = APIRouter(prefix="/allocation", tags=["Lead Allocation"])

_managers = require_roles(UserRole.BRANCH_MGR, UserRole.SUPER_ADMIN)


def _map_err(exc: AllocationError) -> HTTPException:
    msg = str(exc)
    code = status.HTTP_404_NOT_FOUND if "not found" in msg else status.HTTP_400_BAD_REQUEST
    return HTTPException(status_code=code, detail=msg)


def _enforce_branch_scope(current_user: User, branch_id: UUID | None) -> None:
    """BRANCH_MGR may only touch rules for their own branch; global rules
    (branch_id None) are reserved for SUPER_ADMIN."""
    if current_user.role == UserRole.SUPER_ADMIN:
        return
    if branch_id is None or branch_id != current_user.branch_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="branch managers can only manage rules for their own branch",
        )


# ── Rules CRUD ───────────────────────────────────────────────────────────────


@router.get("/rules", response_model=list[AllocationRuleOut],
            dependencies=[Depends(_managers)])
async def list_rules(
    branch_id: Optional[UUID] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AllocationRuleOut]:
    svc = AllocationService(db)
    # Non-super-admin always sees their branch + global; super admin can
    # pass branch_id to filter or omit for everything.
    if current_user.role != UserRole.SUPER_ADMIN:
        branch_id = current_user.branch_id
    rules = await svc.list_rules(branch_id=branch_id)
    return [AllocationRuleOut.model_validate(r) for r in rules]


@router.post("/rules", response_model=AllocationRuleOut,
             status_code=status.HTTP_201_CREATED)
async def create_rule(
    body: AllocationRuleCreate,
    current_user: User = Depends(_managers),
    db: AsyncSession = Depends(get_db),
) -> AllocationRuleOut:
    _enforce_branch_scope(current_user, body.branch_id)
    svc = AllocationService(db)
    try:
        rule = await svc.create_rule(
            name=body.name,
            branch_id=body.branch_id,
            is_active=body.is_active,
            priority=body.priority,
            criteria=body.criteria.to_jsonb(),
            strategy=body.strategy,
            user_pool=body.user_pool,
            max_active_leads=body.max_active_leads,
            reassign_idle_hours=body.reassign_idle_hours,
        )
    except AllocationError as exc:
        raise _map_err(exc)
    return AllocationRuleOut.model_validate(rule)


@router.patch("/rules/{rule_id}", response_model=AllocationRuleOut)
async def update_rule(
    rule_id: UUID,
    body: AllocationRuleUpdate,
    current_user: User = Depends(_managers),
    db: AsyncSession = Depends(get_db),
) -> AllocationRuleOut:
    svc = AllocationService(db)
    existing = [r for r in await svc.list_rules() if r.id == rule_id]
    if not existing:
        raise HTTPException(status_code=404, detail="rule not found")
    _enforce_branch_scope(current_user, existing[0].branch_id)

    fields: dict = body.model_dump(exclude_unset=True, exclude={"criteria"})
    if body.criteria is not None:
        fields["criteria"] = body.criteria.to_jsonb()
    try:
        rule = await svc.update_rule(rule_id, **fields)
    except AllocationError as exc:
        raise _map_err(exc)
    return AllocationRuleOut.model_validate(rule)


# response_class=Response + returning a bare Response keeps FastAPI from
# inferring a JSON body model — a 204 route asserts at import time if any
# response body is implied (seen on FastAPI's is_body_allowed_for_status_code).
@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT,
               response_class=Response)
async def delete_rule(
    rule_id: UUID,
    current_user: User = Depends(_managers),
    db: AsyncSession = Depends(get_db),
) -> Response:
    svc = AllocationService(db)
    existing = [r for r in await svc.list_rules() if r.id == rule_id]
    if not existing:
        raise HTTPException(status_code=404, detail="rule not found")
    _enforce_branch_scope(current_user, existing[0].branch_id)
    try:
        await svc.delete_rule(rule_id)
    except AllocationError as exc:
        raise _map_err(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Workload ─────────────────────────────────────────────────────────────────


@router.get("/service-categories")
async def list_service_categories(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """S17-B — minimal staff-readable category list so the rule editor can
    offer service-category criteria (admin /service-categories routes are
    SUPER_ADMIN-gated; rule criteria only need id+name)."""
    from app.db.models.service import ServiceCategory
    stmt = (
        select(ServiceCategory.id, ServiceCategory.name)
        .where(ServiceCategory.is_active.is_(True))
        .order_by(ServiceCategory.sort_order, ServiceCategory.name)
    )
    if current_user.role != UserRole.SUPER_ADMIN and current_user.branch_id:
        stmt = stmt.where(ServiceCategory.branch_id == current_user.branch_id)
    rows = (await db.execute(stmt)).all()
    return [{"id": str(i), "name": n} for i, n in rows]


@router.get("/workload", response_model=list[WorkloadRow])
async def workload(
    branch_id: Optional[UUID] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WorkloadRow]:
    if current_user is None or not current_user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    # Default to the caller's branch; super admin may query any.
    if current_user.role != UserRole.SUPER_ADMIN:
        branch_id = current_user.branch_id
    rows = await AllocationService(db).workload(branch_id=branch_id)
    return [WorkloadRow(**r) for r in rows]
