"""PO draft sweep Celery task (P5-05).

Beat-scheduled to run once a day at 08:00 IST. Iterates every active
branch, runs the PO-draft service for that branch, and emails the
branch manager a summary of what was drafted.

Cadence rationale
-----------------
Daily, not hourly. Reorder is a low-frequency operational decision
— the manager reviews drafts in the morning and triggers any sends.
Running hourly would mean the same supplier gets a draft every hour
between when stock dips below par and when the manager reviews
yesterday's output. The idempotency check protects us, but daily
matches the operational rhythm and minimises noise.

Why 08:00 IST
-------------
Before clinic open hours so the manager has fresh drafts in their
inbox at the start of the day. After overnight stock-takes (where
applicable) so the previous day's final figures are reflected.

Why one task per branch, not one per supplier
---------------------------------------------
Branches are the natural unit of reorder accountability — each has
its own manager and its own purchasing decisions. One supplier
selling to multiple branches still gets one PO per branch (separate
shipping addresses anyway). Per-branch parallelism would be a future
optimisation, but a sequential loop comfortably handles 50 branches
in well under a minute.

Notification strategy
---------------------
One email per branch summarising the day's drafts (count of POs,
count of items below par, list of suppliers). Goes to
``branches.email`` if set, falls back to silent log if not. The
existing ``send_low_stock_alert`` flow is the wrong message for
this — it tells the manager "stock is low, raise a PO". This
notification tells them "we already raised the POs, please review".
A new template (``po_drafts_created``) is added in this patch.

Failure modes
-------------
- One branch errors → other branches still process. Per-branch
  exceptions are caught and logged; the loop continues.
- Comms send fails → the DRAFT POs still exist in the DB. Manager
  finds them in the queue manually. This matches P5-04's pattern:
  durability first, comms second.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Iterable
from uuid import UUID

from app.worker import celery_app

logger = logging.getLogger(__name__)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(
    name="app.tasks.po_draft_tasks.draft_reorder_pos",
    bind=True,
    max_retries=2,
    default_retry_delay=600,
    ignore_result=True,
)
def draft_reorder_pos(self):
    """Beat-scheduled. Sweep every active branch, draft POs, notify managers.

    Returns a structured summary so the worker logs surface the day's
    output for ops visibility.
    """
    return _run_async(_draft_reorder_pos_inner())


async def _draft_reorder_pos_inner() -> dict:
    from sqlalchemy import select
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.db.models.branch import Branch

    branch_ids: list[UUID] = []
    async with async_session_factory() as session:
        result = await session.execute(
            select(Branch.id).where(Branch.is_active.is_(True))
        )
        branch_ids = [row[0] for row in result.all()]

    total_drafted = 0
    total_skipped = 0
    total_items   = 0
    failures: list[tuple[UUID, str]] = []
    notifications_sent = 0

    for branch_id in branch_ids:
        try:
            summary = await _process_one_branch(branch_id)
        except Exception as exc:
            # Don't let one branch break the rest of the run.
            logger.exception(
                "draft_reorder_pos: branch %s errored — continuing with others",
                branch_id,
            )
            failures.append((branch_id, f"{type(exc).__name__}: {exc}"))
            continue

        total_drafted += summary.pos_drafted
        total_skipped += summary.pos_skipped
        total_items   += summary.items_below_par

        if summary.pos_drafted > 0:
            try:
                await _notify_branch_manager(branch_id, summary)
                notifications_sent += 1
            except Exception:
                logger.exception(
                    "draft_reorder_pos: failed to notify branch manager "
                    "for branch %s — drafts persisted, manager will see "
                    "them in queue", branch_id,
                )

    logger.info(
        "draft_reorder_pos: complete — branches=%d drafted=%d skipped=%d "
        "items=%d notifications=%d failures=%d",
        len(branch_ids), total_drafted, total_skipped, total_items,
        notifications_sent, len(failures),
    )
    return {
        "branches":            len(branch_ids),
        "pos_drafted":         total_drafted,
        "pos_skipped":         total_skipped,
        "items_below_par":     total_items,
        "notifications_sent":  notifications_sent,
        "failures":            len(failures),
    }


async def _process_one_branch(branch_id: UUID):
    """Run the service for one branch in a fresh session, commit on success."""
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.services.po_draft_service import POdraftService

    async with async_session_factory() as session:
        service = POdraftService(session)
        summary = await service.draft_for_branch(branch_id)
        await session.commit()
    return summary


async def _notify_branch_manager(branch_id: UUID, summary) -> None:
    """Email the branch manager a summary of the day's drafted POs."""
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.db.models.branch import Branch
    from app.comms.service import CommsService
    from app.comms.templates import po_drafts_created

    async with async_session_factory() as session:
        branch = await session.get(Branch, branch_id)
        if branch is None:
            logger.warning(
                "_notify_branch_manager: branch %s vanished between sweep "
                "and notification",
                branch_id,
            )
            return

        if not branch.email:
            logger.info(
                "_notify_branch_manager: branch %s has no email — drafts "
                "in queue, no notification sent",
                branch_id,
            )
            return

        payload = po_drafts_created(
            manager_name = branch.name,    # branch model has no manager_name; use branch
            branch_name  = branch.name,
            drafts       = [
                {
                    "po_number":   d.po_number,
                    "supplier":    d.supplier,
                    "item_count":  d.item_count,
                    "total_value": str(d.total_value),
                }
                for d in summary.drafts
            ],
            items_below_par = summary.items_below_par,
        )

        comms = CommsService()
        result = await comms.dispatch(
            patient_phone = branch.phone or "",
            patient_email = branch.email,
            message       = payload,
        )

        logger.info(
            "_notify_branch_manager: branch %s — channel=%s success=%s",
            branch_id,
            getattr(result, "channel", "unknown"),
            getattr(result, "success", False),
        )
