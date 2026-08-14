"""
Automation API Router — /api/v1/automation  (Step 13)

Static paths before dynamic /{rule_id}:

GET  /automation/catalogue/triggers    Trigger definitions (for rule builder UI)
GET  /automation/catalogue/actions     Action definitions
GET  /automation/executions            Cross-rule execution log
POST /automation/rules                 Create rule
GET  /automation/rules                 List rules
GET  /automation/rules/{id}            Rule detail + recent executions
PATCH /automation/rules/{id}           Update rule
POST /automation/rules/{id}/toggle     Enable / disable
DELETE /automation/rules/{id}          Delete rule
GET  /automation/rules/{id}/executions Executions for one rule
"""
from __future__ import annotations

from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User, UserRole
from app.automation.schemas import (
    ACTION_CATALOGUE, TRIGGER_CATALOGUE,
    ActionDefinition, RuleCreate, RuleExecutionResponse,
    RuleResponse, RuleUpdate, TriggerDefinition,
)
from app.automation.service import AutomationService

router = APIRouter(prefix="/automation", tags=["Automation"])

_ADMIN = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR]

SessionDep  = Annotated[AsyncSession, Depends(get_db)]
BranchIdDep = Annotated[UUID, Depends(get_branch_id)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _svc(session: SessionDep) -> AutomationService:
    return AutomationService(session)


# ── Catalogue (static paths — declared first) ─────────────────────────────────

@router.get("/catalogue/triggers",
            response_model=list[TriggerDefinition],
            dependencies=[Depends(require_roles(*_ADMIN))])
async def list_trigger_catalogue() -> list[TriggerDefinition]:
    return TRIGGER_CATALOGUE


@router.get("/catalogue/actions",
            response_model=list[ActionDefinition],
            dependencies=[Depends(require_roles(*_ADMIN))])
async def list_action_catalogue() -> list[ActionDefinition]:
    return ACTION_CATALOGUE


# ── Cross-rule execution log ──────────────────────────────────────────────────

@router.get("/executions",
            response_model=list[RuleExecutionResponse],
            dependencies=[Depends(require_roles(*_ADMIN))])
async def list_all_executions(
    branch_id: BranchIdDep,
    limit:     int = Query(50, ge=1, le=200),
    svc: AutomationService = Depends(_svc),
) -> list[RuleExecutionResponse]:
    return await svc.list_executions(branch_id, limit=limit)


# ── Rules ─────────────────────────────────────────────────────────────────────

@router.get("/rules",
            response_model=list[RuleResponse],
            dependencies=[Depends(require_roles(*_ADMIN))])
async def list_rules(
    branch_id: BranchIdDep,
    svc: AutomationService = Depends(_svc),
) -> list[RuleResponse]:
    return await svc.list_rules(branch_id)


@router.post("/rules",
             response_model=RuleResponse,
             status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_roles(*_ADMIN))])
async def create_rule(
    body:         RuleCreate,
    branch_id:    BranchIdDep,
    current_user: CurrentUser,
    svc: AutomationService = Depends(_svc),
) -> RuleResponse:
    return await svc.create_rule(branch_id, body, current_user.id)


@router.get("/rules/{rule_id}",
            response_model=RuleResponse,
            dependencies=[Depends(require_roles(*_ADMIN))])
async def get_rule(
    rule_id:   UUID,
    branch_id: BranchIdDep,
    svc: AutomationService = Depends(_svc),
) -> RuleResponse:
    return await svc.get_rule(rule_id, branch_id)


@router.patch("/rules/{rule_id}",
              response_model=RuleResponse,
              dependencies=[Depends(require_roles(*_ADMIN))])
async def update_rule(
    rule_id:   UUID,
    body:      RuleUpdate,
    branch_id: BranchIdDep,
    svc: AutomationService = Depends(_svc),
) -> RuleResponse:
    return await svc.update_rule(rule_id, branch_id, body)


@router.post("/rules/{rule_id}/toggle",
             response_model=RuleResponse,
             dependencies=[Depends(require_roles(*_ADMIN))])
async def toggle_rule(
    rule_id:   UUID,
    branch_id: BranchIdDep,
    svc: AutomationService = Depends(_svc),
) -> RuleResponse:
    return await svc.toggle_rule(rule_id, branch_id)


@router.delete("/rules/{rule_id}",
               status_code=status.HTTP_204_NO_CONTENT,
             response_model=None,
               dependencies=[Depends(require_roles(*_ADMIN))])
async def delete_rule(
    rule_id:   UUID,
    branch_id: BranchIdDep,
    svc: AutomationService = Depends(_svc),
):
    await svc.delete_rule(rule_id, branch_id)


@router.get("/rules/{rule_id}/executions",
            response_model=list[RuleExecutionResponse],
            dependencies=[Depends(require_roles(*_ADMIN))])
async def rule_executions(
    rule_id:   UUID,
    branch_id: BranchIdDep,
    limit:     int = Query(50, ge=1, le=200),
    svc: AutomationService = Depends(_svc),
) -> list[RuleExecutionResponse]:
    return await svc.list_executions(branch_id, rule_id=rule_id, limit=limit)
