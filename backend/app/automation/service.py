"""
AutomationService — CRUD for rules and execution log — Step 13.
"""
from __future__ import annotations

import datetime
from typing import Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.automation import AutomationRule, RuleExecution
from app.automation.schemas import (
    RuleCreate, RuleResponse, RuleExecutionResponse, RuleUpdate,
)


def _exec_resp(e: RuleExecution) -> RuleExecutionResponse:
    patient = e.patient if hasattr(e, "patient") and e.patient else None
    return RuleExecutionResponse(
        id=e.id, rule_id=e.rule_id, branch_id=e.branch_id,
        patient_id=e.patient_id,
        patient_name=patient.full_name if patient else "",
        trigger_data=e.trigger_data or {},
        action_result=e.action_result or {},
        status=e.status,
        error=e.error,
        created_at=e.created_at,
    )


def _rule_resp(r: AutomationRule, include_executions: bool = False) -> RuleResponse:
    execs = []
    if include_executions and r.executions:
        execs = [_exec_resp(e) for e in list(r.executions)[:10]]
    return RuleResponse(
        id=r.id, branch_id=r.branch_id,
        name=r.name, description=r.description,
        is_active=r.is_active,
        trigger_event=r.trigger_event,
        conditions=r.conditions if isinstance(r.conditions, list) else [],
        action_type=r.action_type,
        action_config=r.action_config if isinstance(r.action_config, dict) else {},
        cooldown_hours=r.cooldown_hours,
        execution_count=r.execution_count or 0,
        last_executed_at=r.last_executed_at,
        created_at=r.created_at,
        updated_at=r.updated_at,
        recent_executions=execs,
    )


class AutomationService:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def list_rules(self, branch_id: UUID) -> list[RuleResponse]:
        result = await self._s.execute(
            select(AutomationRule)
            .where(AutomationRule.branch_id == branch_id)
            .order_by(AutomationRule.created_at.desc())
        )
        return [_rule_resp(r) for r in result.scalars().all()]

    async def get_rule(self, rule_id: UUID, branch_id: UUID) -> RuleResponse:
        result = await self._s.execute(
            select(AutomationRule)
            .options(
                selectinload(AutomationRule.executions)
                .selectinload(RuleExecution.patient)
            )
            .where(
                AutomationRule.id        == rule_id,
                AutomationRule.branch_id == branch_id,
            )
        )
        r = result.scalar_one_or_none()
        if not r:
            raise HTTPException(status_code=404, detail="Rule not found")
        return _rule_resp(r, include_executions=True)

    async def create_rule(
        self, branch_id: UUID, data: RuleCreate, user_id: UUID
    ) -> RuleResponse:
        rule = AutomationRule(
            branch_id     = branch_id,
            created_by_id = user_id,
            name          = data.name.strip(),
            description   = data.description,
            trigger_event = data.trigger_event,
            conditions    = [c.model_dump() for c in data.conditions],
            action_type   = data.action_type,
            action_config = data.action_config,
            cooldown_hours = data.cooldown_hours,
            is_active     = data.is_active,
        )
        self._s.add(rule)
        await self._s.flush()
        await self._s.commit()
        return _rule_resp(rule)

    async def update_rule(
        self, rule_id: UUID, branch_id: UUID, data: RuleUpdate
    ) -> RuleResponse:
        r = await self._get_or_404(rule_id, branch_id)
        updates = data.model_dump(exclude_none=True)
        if "conditions" in updates:
            updates["conditions"] = [
                c.model_dump() if hasattr(c, "model_dump") else c
                for c in updates["conditions"]
            ]
        for k, v in updates.items():
            setattr(r, k, v)
        r.updated_at = datetime.datetime.utcnow()
        await self._s.flush()
        await self._s.commit()
        return _rule_resp(r)

    async def toggle_rule(self, rule_id: UUID, branch_id: UUID) -> RuleResponse:
        r = await self._get_or_404(rule_id, branch_id)
        r.is_active = not r.is_active
        r.updated_at = datetime.datetime.utcnow()
        await self._s.flush()
        await self._s.commit()
        return _rule_resp(r)

    async def delete_rule(self, rule_id: UUID, branch_id: UUID) -> None:
        r = await self._get_or_404(rule_id, branch_id)
        await self._s.delete(r)
        await self._s.commit()

    async def list_executions(
        self,
        branch_id:  UUID,
        rule_id:    Optional[UUID] = None,
        limit:      int = 50,
    ) -> list[RuleExecutionResponse]:
        stmt = (
            select(RuleExecution)
            .options(selectinload(RuleExecution.patient))
            .where(RuleExecution.branch_id == branch_id)
        )
        if rule_id:
            stmt = stmt.where(RuleExecution.rule_id == rule_id)
        stmt = stmt.order_by(RuleExecution.created_at.desc()).limit(limit)
        result = await self._s.execute(stmt)
        return [_exec_resp(e) for e in result.scalars().all()]

    async def _get_or_404(self, rule_id: UUID, branch_id: UUID) -> AutomationRule:
        result = await self._s.execute(
            select(AutomationRule).where(
                AutomationRule.id        == rule_id,
                AutomationRule.branch_id == branch_id,
            )
        )
        r = result.scalar_one_or_none()
        if not r:
            raise HTTPException(status_code=404, detail="Rule not found")
        return r
