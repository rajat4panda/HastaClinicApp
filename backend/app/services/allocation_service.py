"""
Allocation service — S17-A.

Orchestrates the lead allocation engine:

  * Rule CRUD (validated; pool members must be active staff)
  * auto_assign_lead() — called from LeadService.create_lead when no
    explicit owner was given. NEVER raises into the intake path: any
    failure logs and returns None so a public ad-landing submit cannot
    500 because a rule is misconfigured.
  * workload() — open-lead counts per user, feeds the cap logic, the
    /leads/workload endpoint, and the LeadsPage workload strip.
  * bulk_assign() — assign N leads to one user, or distribute round-
    robin across a user list (NeoDove "upload → assign users" pattern).

What this service deliberately does NOT do
------------------------------------------
- Commit. The caller owns the transaction. auto_assign_lead is invoked
  inside LeadService.create_lead BEFORE its single commit, so lead
  creation + assignment + activity rows land atomically. The router-
  level bulk/manual paths commit themselves after calling in.
- Notify. Owner-change WhatsApp pings are a later layer; the activity
  log is the source of truth either way.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.allocation import LeadAllocationRule
from app.db.models.lead import Lead, LeadActivity, LeadActivityType, LeadStage
from app.db.models.service import Service
from app.db.models.user import User
from app.services import allocation_picker as picker

log = logging.getLogger(__name__)

# Stages that count toward a user's open-lead load (and caps).
OPEN_STAGES = (LeadStage.NEW, LeadStage.CONTACTED,
               LeadStage.QUALIFIED, LeadStage.CONSULTED)


class AllocationError(Exception):
    """Domain-level exception — endpoints map to 4xx."""


class AllocationService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── Rule CRUD ───────────────────────────────────────────────────────────

    async def list_rules(self, branch_id: UUID | None = None,
                         include_inactive: bool = True) -> list[LeadAllocationRule]:
        stmt = select(LeadAllocationRule).order_by(
            LeadAllocationRule.priority, LeadAllocationRule.created_at)
        if branch_id is not None:
            # Branch view shows branch rules + global rules — both apply.
            stmt = stmt.where(or_(LeadAllocationRule.branch_id == branch_id,
                                  LeadAllocationRule.branch_id.is_(None)))
        if not include_inactive:
            stmt = stmt.where(LeadAllocationRule.is_active.is_(True))
        return list((await self.db.execute(stmt)).scalars().all())

    async def create_rule(self, **fields: Any) -> LeadAllocationRule:
        await self._validate_rule_fields(fields)
        rule = LeadAllocationRule(**fields)
        self.db.add(rule)
        await self.db.commit()
        await self.db.refresh(rule)
        return rule

    async def update_rule(self, rule_id: UUID, **fields: Any) -> LeadAllocationRule:
        rule = await self.db.get(LeadAllocationRule, rule_id)
        if rule is None:
            raise AllocationError("rule not found")
        await self._validate_rule_fields(fields, partial=True)
        for k, v in fields.items():
            if v is not None:
                setattr(rule, k, v)
        # If the pool changed, a stale rotation pointer is harmless
        # (picker falls back to pool[0]) — no need to reset it.
        await self.db.commit()
        await self.db.refresh(rule)
        return rule

    async def delete_rule(self, rule_id: UUID) -> None:
        rule = await self.db.get(LeadAllocationRule, rule_id)
        if rule is None:
            raise AllocationError("rule not found")
        await self.db.delete(rule)
        await self.db.commit()

    async def _validate_rule_fields(self, fields: dict, partial: bool = False) -> None:
        strategy = fields.get("strategy")
        if strategy is not None and strategy not in picker.STRATEGIES:
            raise AllocationError(f"invalid strategy {strategy!r}")
        pool = fields.get("user_pool")
        if pool is None:
            if not partial:
                raise AllocationError("user_pool is required")
            return
        if len(pool) == 0:
            raise AllocationError("user_pool must contain at least one user")
        if len(set(pool)) != len(pool):
            raise AllocationError("user_pool contains duplicate users")
        rows = (await self.db.execute(
            select(User.id).where(User.id.in_(pool), User.is_active.is_(True))
        )).scalars().all()
        missing = set(pool) - set(rows)
        if missing:
            raise AllocationError(
                f"user_pool contains unknown/inactive users: {sorted(str(m) for m in missing)}")

    # ── Workload ────────────────────────────────────────────────────────────

    async def open_counts(self, user_ids: Sequence[UUID]) -> dict[UUID, int]:
        """Open-lead count per user, only for the given ids. Users with
        zero open leads are absent from the result (treat as 0)."""
        if not user_ids:
            return {}
        rows = (await self.db.execute(
            select(Lead.owner_id, func.count())
            .where(Lead.owner_id.in_(user_ids), Lead.stage.in_(OPEN_STAGES))
            .group_by(Lead.owner_id)
        )).all()
        return {owner: count for owner, count in rows}

    async def workload(self, branch_id: UUID | None = None) -> list[dict]:
        """Per-user open-lead counts broken down by stage, for the
        workload strip. Includes every active non-admin staff member of
        the branch even when they hold zero leads — an empty bar is
        information."""
        user_stmt = select(User).where(User.is_active.is_(True))
        if branch_id is not None:
            user_stmt = user_stmt.where(User.branch_id == branch_id)
        users = (await self.db.execute(user_stmt)).scalars().all()
        if not users:
            return []

        rows = (await self.db.execute(
            select(Lead.owner_id, Lead.stage, func.count())
            .where(Lead.owner_id.in_([u.id for u in users]),
                   Lead.stage.in_(OPEN_STAGES))
            .group_by(Lead.owner_id, Lead.stage)
        )).all()
        by_user: dict[UUID, dict[str, int]] = {}
        for owner, stage, count in rows:
            by_user.setdefault(owner, {})[stage.value] = count

        out = []
        for u in users:
            stages = by_user.get(u.id, {})
            out.append({
                "user_id":   u.id,
                "full_name": u.full_name,
                "role":      u.role.value,
                "by_stage":  stages,
                "total":     sum(stages.values()),
            })
        # Busiest first — that's what a manager scans for.
        out.sort(key=lambda r: -r["total"])
        return out

    # ── Auto-assignment (called inside LeadService.create_lead) ────────────

    async def auto_assign_lead(self, lead: Lead) -> UUID | None:
        """Pick an owner for a fresh, unowned lead. Mutates lead.owner_id
        and the matched rule's rotation pointer, records an ASSIGNED
        activity — but does NOT commit (caller's transaction).

        Returns the chosen user id, or None when no rule matched / every
        pool member is at cap / anything went wrong. None is always a
        safe outcome: the lead stays unowned and visible in the
        "unassigned" pool.
        """
        try:
            return await self._auto_assign_inner(lead)
        except Exception:  # noqa: BLE001 — intake must never break on allocation
            log.exception("lead allocation failed for lead=%s — leaving unowned", lead.id)
            return None

    async def _auto_assign_inner(self, lead: Lead) -> UUID | None:
        rules = await self._candidate_rules(lead.branch_id)
        if not rules:
            return None

        category_ids = await self._interested_category_ids(lead)
        source = lead.source or "unknown"
        score = int(lead.score or 0)

        for rule in rules:
            if not picker.rule_matches(
                rule.criteria,
                source=source,
                interested_category_ids=category_ids,
                score=score,
            ):
                continue

            pool: list[UUID] = list(rule.user_pool or [])
            counts = await self.open_counts(pool)
            chosen = picker.pick_assignee(
                rule.strategy, pool,
                open_counts=counts,
                cap=rule.max_active_leads,
                last_assigned=rule.last_assigned_user_id,
            )
            if chosen is None:
                # Rule matched but everyone is capped — fall through to
                # the next rule rather than dead-ending.
                continue

            lead.owner_id = chosen
            rule.last_assigned_user_id = chosen
            self.db.add(LeadActivity(
                lead_id=lead.id,
                user_id=None,           # system actor
                activity_type=LeadActivityType.ASSIGNED,
                channel=None,
                summary=f"Auto-assigned to owner={chosen} via rule '{rule.name}' "
                        f"[{rule.strategy}]",
            ))
            return chosen
        return None

    async def _candidate_rules(self, branch_id: UUID | None) -> list[LeadAllocationRule]:
        """Active rules applicable to this lead's branch, branch-specific
        rules first, then by priority asc."""
        stmt = select(LeadAllocationRule).where(
            LeadAllocationRule.is_active.is_(True),
            or_(LeadAllocationRule.branch_id == branch_id,
                LeadAllocationRule.branch_id.is_(None)),
        )
        rules = list((await self.db.execute(stmt)).scalars().all())
        rules.sort(key=lambda r: (r.branch_id is None, r.priority))
        return rules

    async def _interested_category_ids(self, lead: Lead) -> list[str]:
        raw = (lead.interested_service_ids or "").strip()
        if not raw:
            return []
        try:
            service_ids = [UUID(part) for part in raw.split(",") if part.strip()]
        except ValueError:
            return []
        if not service_ids:
            return []
        rows = (await self.db.execute(
            select(Service.category_id)
            .where(Service.id.in_(service_ids), Service.category_id.isnot(None))
        )).scalars().all()
        return [str(c) for c in rows]

    # ── Manual + bulk assignment (router paths; these DO commit) ───────────

    async def assign_lead(self, lead_id: UUID, owner_id: UUID | None,
                          actor_user_id: UUID) -> Lead:
        """Set (or clear, owner_id=None) a lead's owner with an activity
        row. Unlike update_lead, an explicit None here MEANS unassign."""
        lead = await self.db.get(Lead, lead_id)
        if lead is None:
            raise AllocationError("lead not found")
        if owner_id is not None:
            user = await self.db.get(User, owner_id)
            if user is None or not user.is_active:
                raise AllocationError("owner must be an active staff user")
        old = lead.owner_id
        if old == owner_id:
            return lead   # idempotent UI double-click
        lead.owner_id = owner_id
        self.db.add(LeadActivity(
            lead_id=lead.id,
            user_id=actor_user_id,
            activity_type=LeadActivityType.ASSIGNED,
            channel=None,
            summary=(f"Owner changed from {old} to {owner_id}"
                     if owner_id else f"Unassigned (was {old})"),
        ))
        await self.db.commit()
        await self.db.refresh(lead)
        return lead

    async def bulk_assign(self, lead_ids: Sequence[UUID], *,
                          owner_id: UUID | None = None,
                          user_ids: Sequence[UUID] | None = None,
                          actor_user_id: UUID) -> dict:
        """Assign many leads at once.

        Exactly one of:
          owner_id  — every lead goes to this one user
          user_ids  — leads are distributed round-robin across the list
                      (the NeoDove "assign users to a batch" pattern)
        """
        if (owner_id is None) == (user_ids is None):
            raise AllocationError("provide exactly one of owner_id or user_ids")

        targets: list[UUID]
        if owner_id is not None:
            targets = [owner_id]
        else:
            targets = list(dict.fromkeys(user_ids or []))   # de-dupe, keep order
            if not targets:
                raise AllocationError("user_ids must contain at least one user")

        rows = (await self.db.execute(
            select(User.id).where(User.id.in_(targets), User.is_active.is_(True))
        )).scalars().all()
        missing = set(targets) - set(rows)
        if missing:
            raise AllocationError(
                f"unknown/inactive users: {sorted(str(m) for m in missing)}")

        leads = (await self.db.execute(
            select(Lead).where(Lead.id.in_(lead_ids))
        )).scalars().all()
        found = {l.id for l in leads}
        skipped = [str(i) for i in lead_ids if i not in found]

        assigned = 0
        for idx, lead in enumerate(leads):
            new_owner = targets[idx % len(targets)]
            if lead.owner_id == new_owner:
                continue
            old = lead.owner_id
            lead.owner_id = new_owner
            self.db.add(LeadActivity(
                lead_id=lead.id,
                user_id=actor_user_id,
                activity_type=LeadActivityType.ASSIGNED,
                channel=None,
                summary=f"Bulk-assigned: owner changed from {old} to {new_owner}",
            ))
            assigned += 1

        await self.db.commit()
        return {"assigned": assigned, "skipped_lead_ids": skipped,
                "total_requested": len(lead_ids)}
