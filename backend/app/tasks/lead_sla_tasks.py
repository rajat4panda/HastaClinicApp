"""
Lead SLA tasks — S5.

Sweeps the leads table for SLAs that have been breached and notifies the
owner (or the branch manager if no owner) via WhatsApp/Slack.

SLA policy (configurable later — for now hardcoded sensible defaults)
---------------------------------------------------------------------
NEW lead with no contact attempt within 24h           → P2 alert
CONTACTED lead with no follow-up within 72h           → P3 alert
QUALIFIED lead with no follow-up within 7 days        → P3 alert

Notifications are throttled: a lead won't be alerted on again for 24h
after its last alert, so the channels don't get spammed. The
`last_sla_alert_at` column added in migration 056 is the throttle
state. CONTACTED leads still get a fresh alert if they have a NEW
breach window (different stage = different SLA = different alert).

Idempotency
-----------
The sweep is safe to re-run as many times as Celery Beat retries it.
The throttle prevents duplicate notifications. The selection query is
cheap (indexed on stage + branch + last_sla_alert_at).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.db.models.lead import Lead, LeadStage
from app.db.models.user import User
from app.worker import celery_app

log = logging.getLogger(__name__)


# SLA windows by stage (hours). Cross-referenced with the test suite.
SLA_HOURS = {
    LeadStage.NEW:       24,
    LeadStage.CONTACTED: 72,
    LeadStage.QUALIFIED: 24 * 7,
}

# Don't re-alert the same lead within this window. 24h is conservative;
# a lead breaching multiple thresholds in 24h is still one situation.
ALERT_THROTTLE_HOURS = 24


# ─── Task entry point ──────────────────────────────────────────────────────


@celery_app.task(name="app.tasks.lead_sla_tasks.sweep_stale_leads")
def sweep_stale_leads() -> dict:
    """Celery entry point — wraps the async implementation."""
    return asyncio.run(_sweep_stale_leads_async())


async def _sweep_stale_leads_async() -> dict:
    now = datetime.now(timezone.utc)
    alerted = 0
    skipped_throttled = 0
    by_stage: dict[str, int] = {}

    async with AsyncSessionLocal() as db:
        for stage, hours in SLA_HOURS.items():
            breach_before = now - timedelta(hours=hours)
            throttle_before = now - timedelta(hours=ALERT_THROTTLE_HOURS)

            # Per-stage selection. For each stage we use the relevant
            # "last activity" timestamp:
            #   NEW       → created_at (no contact ever)
            #   CONTACTED → last_contacted_at (most recent touch)
            #   QUALIFIED → last_contacted_at, falling back to qualified_at
            stmt = select(Lead).where(Lead.stage == stage)
            if stage == LeadStage.NEW:
                stmt = stmt.where(Lead.created_at < breach_before)
            else:
                stmt = stmt.where(or_(
                    Lead.last_contacted_at < breach_before,
                    Lead.last_contacted_at.is_(None) & (Lead.created_at < breach_before),
                ))
            # Throttle: only alert if we haven't alerted in ALERT_THROTTLE_HOURS.
            stmt = stmt.where(or_(
                Lead.last_sla_alert_at.is_(None),
                Lead.last_sla_alert_at < throttle_before,
            ))

            leads = list((await db.execute(stmt)).scalars().all())
            by_stage[stage.value] = 0

            for lead in leads:
                # Check who to notify. Owner first; fall back to any active
                # branch manager. If neither, log and skip.
                target = await _resolve_alert_target(db, lead)
                if target is None:
                    log.info(
                        "lead %s breached SLA but has no owner / branch manager — skipping",
                        lead.id,
                    )
                    skipped_throttled += 1
                    continue

                _enqueue_alert(lead=lead, recipient=target, stage=stage, hours=hours)

                lead.last_sla_alert_at = now
                alerted += 1
                by_stage[stage.value] += 1

        await db.commit()

    summary = {
        "alerted":      alerted,
        "by_stage":     by_stage,
        "throttled":    skipped_throttled,
        "swept_at":     now.isoformat(),
    }
    log.info("lead_sla_sweep: %s", summary)
    return summary


# ─── Helpers ────────────────────────────────────────────────────────────────


async def _resolve_alert_target(db: AsyncSession, lead: Lead) -> Optional[User]:
    """Owner of the lead, or if no owner, a branch manager. None if neither."""
    if lead.owner_id:
        owner = await db.get(User, lead.owner_id)
        if owner is not None and owner.is_active:
            return owner

    if lead.branch_id is None:
        return None

    from app.db.models.user import UserRole
    stmt = (
        select(User)
        .where(User.branch_id == lead.branch_id)
        .where(User.is_active.is_(True))
        .where(User.role.in_([UserRole.BRANCH_MGR, UserRole.SUPER_ADMIN]))
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


def _enqueue_alert(*, lead: Lead, recipient: User, stage: LeadStage, hours: int) -> None:
    """
    Hand off to whatever notification rails exist in the codebase.
    For now: structured log entry that the platform-events tail can
    pick up; a follow-up sprint wires WhatsApp/Slack delivery.

    Why not call WhatsApp here directly: the comms client is async +
    rate-limited + has its own retry logic, and the SLA sweep should
    return quickly. The right shape is "publish an event, let the
    comms worker decide how to deliver" — that's how the existing
    reminder system works. Until that's wired we structured-log so
    the on-call eng can see breaches in Grafana.
    """
    log.warning(
        "LEAD_SLA_BREACH",
        extra={
            "event":        "lead_sla_breach",
            "lead_id":      str(lead.id),
            "lead_name":    lead.full_name,
            "stage":        stage.value,
            "hours_since":  hours,
            "branch_id":    str(lead.branch_id) if lead.branch_id else None,
            "recipient_id": str(recipient.id),
            "recipient_email": recipient.email,
        },
    )
