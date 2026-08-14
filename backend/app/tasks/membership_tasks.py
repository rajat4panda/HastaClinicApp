"""
Membership Celery tasks — S9-09.

  sweep_expire_memberships    Daily at 02:00 IST. Flips ACTIVE → EXPIRED
                              for subs whose end_date has passed.
  send_renewal_reminders      Daily at 09:00 IST. Sends WhatsApp at T-7d
                              and T-1d before end_date.

Renewal reminders are flagged on the subscription itself
(renewal_reminder_t7_sent_at / renewal_reminder_t1_sent_at) so each
window only fires once even if the Beat schedule double-ticks.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from celery.utils.log import get_task_logger
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.db.models.membership import (
    MembershipPlan,
    MembershipStatus,
    MembershipSubscription,
)
from app.services.membership_service import membership_service
from app.worker import celery_app

logger = get_task_logger(__name__)


# ── Helper — run async work from a Celery sync task ─────────────────────────


def _run_async(coro):
    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            return asyncio.run_coroutine_threadsafe(coro, loop).result()
    except RuntimeError:
        pass
    return asyncio.run(coro)


# ── Sweep: flip ACTIVE → EXPIRED ────────────────────────────────────────────


@celery_app.task(name="memberships.sweep_expire", queue="default")
def sweep_expire_memberships():
    """Daily housekeeping — flip subscriptions whose end_date has passed."""
    async def _work():
        async with AsyncSessionLocal() as db:
            try:
                n = await membership_service.expire_due(db)
                await db.commit()
                return n
            except Exception:
                await db.rollback()
                raise

    n = _run_async(_work())
    logger.info("Membership sweep expired %d subscription(s)", n)
    return {"expired": n}


# ── Renewal reminders ──────────────────────────────────────────────────────


@celery_app.task(name="memberships.send_renewal_reminders", queue="reminders")
def send_renewal_reminders():
    """
    Daily 09:00 IST. Two passes:

      T-7d: subscriptions ending in exactly 7 days that haven't been
            reminded yet.
      T-1d: subscriptions ending tomorrow that haven't been reminded
            at T-1d yet.

    Sends WhatsApp via the comms templates module. SMS fallback is
    handled inside the comms layer, not here.
    """
    async def _work():
        sent = 0
        async with AsyncSessionLocal() as db:
            today = date.today()

            # ── T-7d ─────────────────────────────────────────────────
            stmt_7 = (
                select(MembershipSubscription, MembershipPlan.name)
                .join(MembershipPlan, MembershipPlan.id == MembershipSubscription.plan_id)
                .where(MembershipSubscription.status == MembershipStatus.ACTIVE)
                .where(MembershipSubscription.end_date == today + timedelta(days=7))
                .where(MembershipSubscription.renewal_reminder_t7_sent_at.is_(None))
            )
            for sub, plan_name in (await db.execute(stmt_7)).all():
                await _send_renewal_message(sub, plan_name, days_left=7)
                sub.renewal_reminder_t7_sent_at = datetime.now(timezone.utc)
                sent += 1

            # ── T-1d ─────────────────────────────────────────────────
            stmt_1 = (
                select(MembershipSubscription, MembershipPlan.name)
                .join(MembershipPlan, MembershipPlan.id == MembershipSubscription.plan_id)
                .where(MembershipSubscription.status == MembershipStatus.ACTIVE)
                .where(MembershipSubscription.end_date == today + timedelta(days=1))
                .where(MembershipSubscription.renewal_reminder_t1_sent_at.is_(None))
            )
            for sub, plan_name in (await db.execute(stmt_1)).all():
                await _send_renewal_message(sub, plan_name, days_left=1)
                sub.renewal_reminder_t1_sent_at = datetime.now(timezone.utc)
                sent += 1

            await db.commit()
            return sent

    n = _run_async(_work())
    logger.info("Membership renewal reminders sent: %d", n)
    return {"sent": n}


# ── Internal — message dispatch ────────────────────────────────────────────


async def _send_renewal_message(
    subscription: MembershipSubscription,
    plan_name:    str,
    *,
    days_left:    int,
) -> None:
    """
    Resolve patient phone and queue a WhatsApp template send via
    CommsService (WABA-first, SMS fallback). Failure here is non-fatal
    — we still mark the reminder column to avoid re-spamming on the
    next run.
    """
    try:
        # Lazy import to avoid cycles
        from app.db.models.patient import Patient
        from app.core.database import AsyncSessionLocal
        from app.core.redis_client import get_redis
        from app.comms.service import CommsService
        from app.comms.templates import (
            membership_renewal_t1, membership_renewal_t7,
        )

        async with AsyncSessionLocal() as db:
            patient = await db.get(Patient, subscription.patient_id)
            if patient is None or not patient.phone:
                logger.warning(
                    "No phone for sub=%s patient=%s — skipping reminder",
                    subscription.id, subscription.patient_id,
                )
                return
            phone = patient.phone
            first_name = (patient.first_name or "").strip()

        end_date_str = (
            subscription.end_date.strftime("%d %b %Y")
            if subscription.end_date else ""
        )
        # Build template payload
        if days_left == 7:
            msg = membership_renewal_t7(
                patient_name = first_name or "there",
                clinic_name  = "HASTA",
                plan_name    = plan_name,
                end_date_str = end_date_str,
            )
        else:
            msg = membership_renewal_t1(
                patient_name = first_name or "there",
                clinic_name  = "HASTA",
                plan_name    = plan_name,
                end_date_str = end_date_str,
            )

        redis = await get_redis()
        comms = CommsService(redis)
        await comms.send_whatsapp(to=phone, payload=msg)

        logger.info(
            "Renewal reminder T-%dd sent: sub=%s phone=%s",
            days_left, subscription.id, phone,
        )
    except Exception as e:
        # Don't propagate — the column flip below still happens so we
        # don't double-send. Operator sees the warning in logs.
        logger.warning(
            "Renewal reminder T-%dd dispatch failed for sub=%s: %s",
            days_left, subscription.id, e,
        )
