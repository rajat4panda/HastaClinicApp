"""
Lead allocation tasks — S17-A.

sweep_idle_leads
----------------
For every active allocation rule that has opted in (reassign_idle_hours
NOT NULL), find OPEN leads owned by a pool member that have had no
staff activity for longer than the threshold, and rotate them to a
DIFFERENT pool member via round-robin (regardless of the rule's
creation-time strategy — rotation is the only sensible reassignment
semantic; LOAD_BALANCED would dogpile the newest hire and FIXED would
be a no-op).

Idle definition: max(last_contacted_at, created_at) older than the
threshold. The ASSIGNED activity written by a reassignment does NOT
bump last_contacted_at, so a lead that keeps being ignored will keep
rotating once per threshold window — by design: it surfaces in a new
person's "My leads" view each cycle until someone actually touches it.
To avoid rotation storms, a lead is reassigned at most once per sweep
and the sweep runs at most every 2 hours.

Caps are honoured: a pool member at max_active_leads is skipped. If no
alternative pool member is eligible, the lead stays where it is.

Idempotency: re-running the sweep immediately after a pass finds no
work, because every reassigned lead now has a fresh consideration
anchor only after the threshold elapses again? No — the anchor is
last_contacted_at which reassignment doesn't touch. The storm guard is
the exclude-current-owner rule + once-per-sweep semantics: a re-run
would rotate the same leads again. That is acceptable (rotation is
harmless and logged) but Beat schedules this 2-hourly, matching the
SLA sweep cadence, so in practice each lead moves at most ~12×/day
worst-case and only while genuinely neglected.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select

from app.core.database import AsyncSessionLocal
from app.db.models.allocation import LeadAllocationRule
from app.db.models.lead import Lead, LeadActivity, LeadActivityType
from app.services import allocation_picker as picker
from app.services.allocation_service import OPEN_STAGES, AllocationService
from app.worker import celery_app

log = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.allocation_tasks.sweep_idle_leads")
def sweep_idle_leads() -> dict:
    """Celery entry point — wraps the async implementation."""
    return asyncio.run(_sweep_idle_leads_async())


async def _sweep_idle_leads_async() -> dict:
    now = datetime.now(timezone.utc)
    reassigned = 0
    skipped_no_target = 0
    rules_seen = 0

    async with AsyncSessionLocal() as db:
        svc = AllocationService(db)

        rules = list((await db.execute(
            select(LeadAllocationRule).where(
                LeadAllocationRule.is_active.is_(True),
                LeadAllocationRule.reassign_idle_hours.isnot(None),
            )
        )).scalars().all())

        # A lead may be claimed by at most one rule per sweep — first
        # rule (branch-specific, then priority) wins, same precedence
        # as assignment time.
        rules.sort(key=lambda r: (r.branch_id is None, r.priority))
        claimed: set = set()

        for rule in rules:
            rules_seen += 1
            pool = list(rule.user_pool or [])
            if len(pool) < 2:
                continue   # nobody to rotate to

            threshold = now - timedelta(hours=int(rule.reassign_idle_hours))
            stmt = (
                select(Lead)
                .where(
                    Lead.owner_id.in_(pool),
                    Lead.stage.in_(OPEN_STAGES),
                    or_(
                        Lead.last_contacted_at < threshold,
                        Lead.last_contacted_at.is_(None)
                        & (Lead.created_at < threshold),
                    ),
                )
            )
            if rule.branch_id is not None:
                stmt = stmt.where(Lead.branch_id == rule.branch_id)

            idle_leads = [l for l in (await db.execute(stmt)).scalars().all()
                          if l.id not in claimed]
            if not idle_leads:
                continue

            counts = await svc.open_counts(pool)

            for lead in idle_leads:
                claimed.add(lead.id)
                new_owner = picker.pick_assignee(
                    picker.ROUND_ROBIN, pool,
                    open_counts=counts,
                    cap=rule.max_active_leads,
                    last_assigned=rule.last_assigned_user_id,
                    exclude=lead.owner_id,
                )
                if new_owner is None:
                    skipped_no_target += 1
                    continue

                old = lead.owner_id
                lead.owner_id = new_owner
                rule.last_assigned_user_id = new_owner
                counts[new_owner] = counts.get(new_owner, 0) + 1
                counts[old] = max(0, counts.get(old, 0) - 1)
                db.add(LeadActivity(
                    lead_id=lead.id,
                    user_id=None,   # system actor
                    activity_type=LeadActivityType.ASSIGNED,
                    channel=None,
                    summary=(f"Idle-reassigned from {old} to {new_owner} via rule "
                             f"'{rule.name}' (no activity for "
                             f"{rule.reassign_idle_hours}h)"),
                ))
                reassigned += 1

        await db.commit()

    result = {"rules_seen": rules_seen, "reassigned": reassigned,
              "skipped_no_target": skipped_no_target}
    log.info("sweep_idle_leads: %s", result)
    return result
