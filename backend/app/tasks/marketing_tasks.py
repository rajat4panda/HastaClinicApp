"""
Marketing automation Beat tasks (S16-10).

Four scheduled tasks, wired in worker.py:

  process_due_steps        every 5 min — walks IN_PROGRESS enrollments
                            whose next_step_due_at has passed, dispatches
                            their next step, advances the cursor.
  scan_birthday_campaigns  daily 08:00 IST — enrols patients whose
                            birthday falls in any active CRON birthday
                            campaign's window (default ±0 days, configurable
                            via trigger_config.window_days).
  scan_lapsed_campaigns    daily 09:00 IST — enrols patients matching
                            any active CRON lapsed campaign's segment.
  cron_segment_refresh     daily 06:00 IST — re-evaluates SEGMENT-audience
                            CRON campaigns and enrols newly-matching
                            patients (catches "lapsed 90+ days" rolling forward).

Why two passes (event vs CRON enroller)
---------------------------------------
Event campaigns fire when something happens (lead score crosses, package
hits 80%). Cron campaigns fire on a wall-clock schedule. The data
sources are different, so two distinct tasks reading two distinct
"trigger windows" keeps the code straightforward.

Why process_due_steps is 5-min not 1-min
----------------------------------------
A marketing step doesn't need second-precision dispatch. 5 min spreads
the load across the cluster and avoids hammering the WABA/SendGrid rate
limits when a large segment is enrolled at once. The S15.7 dispatcher
uses immediate event-bus delivery; campaigns are inherently slower-paced
and a 5-min tick is closer to the user expectation of "today" or "this
afternoon".
"""
from __future__ import annotations

import asyncio
import datetime as _dt
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.worker import celery_app

logger = logging.getLogger(__name__)


def _async_to_sync(coro):
    """Run an async function in a sync Celery task. Matches the pattern
    used elsewhere in app/tasks/recommendations_tasks.py."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # In a running loop (rare in Celery), schedule on it
            future = asyncio.run_coroutine_threadsafe(coro, loop)
            return future.result()
    except RuntimeError:
        pass
    return asyncio.run(coro)


# ── process_due_steps ──────────────────────────────────────────────────────


@celery_app.task(name="marketing.process_due_steps")
def process_due_steps() -> dict:
    """Dispatch the next step for every enrollment whose due time has
    passed. Returns counts for monitoring."""
    return _async_to_sync(_process_due_steps_async())


async def _process_due_steps_async() -> dict:
    from app.core.database import async_session_factory
    from app.db.models.marketing import CampaignEnrollment, MarketingCampaign
    from app.services.marketing_dispatcher import dispatch_step

    now = datetime.now(timezone.utc)
    dispatched = 0
    skipped    = 0
    completed  = 0

    async with async_session_factory() as session:
        # Pick a bounded batch — at 5-min ticks, a few hundred enrollments
        # per tick is plenty. Larger batches would block the task and
        # hold the DB connection too long.
        BATCH = 200
        q = (
            select(CampaignEnrollment)
            .where(
                CampaignEnrollment.status == "IN_PROGRESS",
                CampaignEnrollment.next_step_due_at.isnot(None),
                CampaignEnrollment.next_step_due_at <= now,
            )
            .order_by(CampaignEnrollment.next_step_due_at)
            .limit(BATCH)
        )
        enrollments = list((await session.execute(q)).scalars().all())

        for en in enrollments:
            campaign = await session.get(MarketingCampaign, en.campaign_id)
            if campaign is None:
                en.status = "STOPPED"
                en.stopped_at = now
                en.stop_reason = "campaign_missing"
                continue

            steps = campaign.steps or []
            if en.current_step >= len(steps):
                en.status = "COMPLETED"
                en.completed_at = now
                en.next_step_due_at = None
                completed += 1
                continue

            step = steps[en.current_step]
            try:
                result = await dispatch_step(session, enrollment=en, step=step, now=now)
            except Exception as e:
                logger.exception("dispatch_step crashed for enrollment %s: %s", en.id, e)
                skipped += 1
                # Don't advance; the next tick will retry. To bound retries,
                # production would add a retry_count column. v1: rely on
                # the campaign throttle to prevent infinite-loop spam.
                continue

            if result.status == "SKIPPED":
                skipped += 1
                # Advance past a skip whose reason is terminal, otherwise
                # leave next_step_due_at where it is and let it retry.
                if result.skip_reason in {
                    "patient_opted_out", "no_phone", "no_email",
                    "branch_disabled", "campaign_paused",
                    "campaign_window", "prev_step_engaged",
                    "prev_step_not_sent", "template_missing",
                    "channel_not_supported_by_template",
                }:
                    en.current_step += 1
                    en.next_step_due_at = _next_due(steps, en.current_step, now)
                    if en.current_step >= len(steps):
                        en.status = "COMPLETED"
                        en.completed_at = now
                        en.next_step_due_at = None
                        completed += 1
                # quiet_hours / throttled / daily_cap → leave alone, retry
            else:
                # SENT or FAILED — both advance the cursor; FAILED won't
                # block the drip indefinitely. The campaign_sends row has
                # the error for investigation.
                en.current_step += 1
                en.next_step_due_at = _next_due(steps, en.current_step, now)
                if en.current_step >= len(steps):
                    en.status = "COMPLETED"
                    en.completed_at = now
                    en.next_step_due_at = None
                    completed += 1
                dispatched += 1

        await session.commit()

    logger.info(
        "marketing.process_due_steps: dispatched=%s skipped=%s completed=%s",
        dispatched, skipped, completed,
    )
    return {"dispatched": dispatched, "skipped": skipped, "completed": completed}


def _next_due(steps: list, next_index: int, now: datetime) -> Optional[datetime]:
    if next_index >= len(steps):
        return None
    delay = int(steps[next_index].get("delay_hours", 0) or 0)
    return now + timedelta(hours=delay)


# ── scan_birthday_campaigns ────────────────────────────────────────────────


@celery_app.task(name="marketing.scan_birthday_campaigns")
def scan_birthday_campaigns() -> dict:
    return _async_to_sync(_scan_birthdays_async())


async def _scan_birthdays_async() -> dict:
    """Enrol patients whose birthday is today (± window_days) into any
    active CRON campaign whose trigger_config.cron_kind = 'birthday'."""
    from app.core.database import async_session_factory
    from app.db.models.marketing import (
        CampaignEnrollment, MarketingCampaign,
    )
    from app.db.models.patient import Patient
    from app.services.marketing_segments import evaluate_segment
    from sqlalchemy.exc import IntegrityError

    enrolled = 0
    today = _dt.date.today()
    now   = datetime.now(timezone.utc)

    async with async_session_factory() as session:
        q = (
            select(MarketingCampaign)
            .where(
                MarketingCampaign.status == "ACTIVE",
                MarketingCampaign.trigger_kind == "CRON",
                MarketingCampaign.trigger_config["cron_kind"].astext == "birthday",
            )
        )
        campaigns = list((await session.execute(q)).scalars().all())
        for c in campaigns:
            window = int((c.trigger_config or {}).get("window_days") or 0)
            patient_ids = await _patients_with_birthday_in_window(
                session, c.branch_id, today, window,
            )
            # Apply audience filter (SEGMENT/STATIC_LIST narrow the set)
            patient_ids = await _filter_by_audience(session, c, patient_ids)

            for pid in patient_ids:
                en = CampaignEnrollment(
                    campaign_id = c.id,
                    patient_id  = pid,
                    branch_id   = c.branch_id,
                    source      = "CRON",
                    source_payload = {
                        "discount_code":  (c.trigger_config or {})
                                          .get("context_defaults", {})
                                          .get("discount_code", "BDAY15"),
                        "expiry_date":    (c.trigger_config or {})
                                          .get("context_defaults", {})
                                          .get("expiry_date", ""),
                    },
                    current_step     = 0,
                    status           = "IN_PROGRESS",
                    next_step_due_at = now,
                )
                session.add(en)
                try:
                    await session.flush()
                    enrolled += 1
                except IntegrityError:
                    await session.rollback()
                    continue
        await session.commit()

    return {"enrolled": enrolled}


async def _patients_with_birthday_in_window(
    session:    AsyncSession,
    branch_id:  UUID,
    today:      _dt.date,
    window:     int,
) -> list[UUID]:
    """Patient IDs whose DOB month-day falls within ±window of today.

    Simple wrap-around handling — for the typical window of 0 (just
    today) the standard equality suffices."""
    from sqlalchemy import func as _f
    from app.db.models.patient import Patient

    dates = []
    for delta in range(-window, window + 1):
        d = today + _dt.timedelta(days=delta)
        dates.append((d.month, d.day))

    if not dates:
        return []

    # Build OR clause: (month=M AND day=D) OR (month=M AND day=D) ...
    from sqlalchemy import or_, and_
    clauses = [
        and_(
            _f.extract("month", Patient.dob) == m,
            _f.extract("day",   Patient.dob) == d,
        )
        for (m, d) in dates
    ]
    q = (
        select(Patient.id)
        .where(
            Patient.branch_id == branch_id,
            Patient.is_active.is_(True),
            Patient.dob.isnot(None),
            or_(*clauses),
        )
    )
    return [r[0] for r in (await session.execute(q)).all()]


async def _filter_by_audience(
    session:    AsyncSession,
    campaign,
    patient_ids: list[UUID],
) -> list[UUID]:
    if not patient_ids or campaign.audience_kind == "TRIGGER_ONLY":
        return patient_ids
    if campaign.audience_kind == "SEGMENT":
        from app.db.models.marketing import MarketingSegment
        from app.services.marketing_segments import evaluate_segment
        seg = await session.get(MarketingSegment, campaign.audience_ref_id)
        if not seg or seg.is_archived:
            return []
        seg_ids = set(await evaluate_segment(session, seg.branch_id, seg.rules))
        return [pid for pid in patient_ids if pid in seg_ids]
    if campaign.audience_kind == "STATIC_LIST":
        from app.db.models.marketing import MarketingStaticListMember
        rows = (await session.execute(
            select(MarketingStaticListMember.patient_id)
            .where(
                MarketingStaticListMember.list_id == campaign.audience_ref_id,
                MarketingStaticListMember.patient_id.in_(patient_ids),
            )
        )).all()
        members = {r[0] for r in rows}
        return [pid for pid in patient_ids if pid in members]
    return []


# ── cron_segment_refresh ───────────────────────────────────────────────────


@celery_app.task(name="marketing.cron_segment_refresh")
def cron_segment_refresh() -> dict:
    return _async_to_sync(_cron_segment_refresh_async())


async def _cron_segment_refresh_async() -> dict:
    """Re-evaluate segment-driven CRON campaigns and enrol newly-matching
    patients. Already-enrolled patients are skipped via the partial unique
    constraint."""
    from app.core.database import async_session_factory
    from app.db.models.marketing import (
        CampaignEnrollment, MarketingCampaign, MarketingSegment,
    )
    from app.services.marketing_segments import evaluate_segment
    from sqlalchemy.exc import IntegrityError

    enrolled = 0
    now = datetime.now(timezone.utc)

    async with async_session_factory() as session:
        q = (
            select(MarketingCampaign)
            .where(
                MarketingCampaign.status       == "ACTIVE",
                MarketingCampaign.trigger_kind == "CRON",
                MarketingCampaign.audience_kind == "SEGMENT",
                # Exclude birthday-flavoured CRON; that's handled separately
                # so the two passes don't double-enrol.
                MarketingCampaign.trigger_config["cron_kind"].astext != "birthday",
            )
        )
        campaigns = list((await session.execute(q)).scalars().all())
        for c in campaigns:
            seg = await session.get(MarketingSegment, c.audience_ref_id)
            if not seg or seg.is_archived:
                continue
            ids = await evaluate_segment(session, seg.branch_id, seg.rules)
            for pid in ids:
                en = CampaignEnrollment(
                    campaign_id = c.id,
                    patient_id  = pid,
                    branch_id   = c.branch_id,
                    source      = "CRON",
                    source_payload = {},
                    current_step     = 0,
                    status           = "IN_PROGRESS",
                    next_step_due_at = now,
                )
                session.add(en)
                try:
                    await session.flush()
                    enrolled += 1
                except IntegrityError:
                    await session.rollback()
                    continue
        await session.commit()

    return {"enrolled": enrolled}
