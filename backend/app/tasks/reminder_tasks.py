"""
app/tasks/reminder_tasks.py — Step 12

All TODO stubs replaced with real CommsService calls.

Tasks:
  send_appointment_reminders(hours_ahead)
    → Finds CONFIRMED appointments in the window
    → Sends via CommsService (WABA → SMS fallback)
    → Redis deduplication (25h TTL)

  expire_slot_locks()
    → Cleans stale slot lock keys

  send_follow_up_reminders()
    → Finds clinical notes where follow_up_date = today
    → Sends via CommsService

  send_package_expiry_warnings()
    → Finds active PatientPackages expiring within 7 days
    → Sends expiry warning

  send_package_upsell_nudges()
    → Finds PatientPackages where sessions_remaining <= 20% of total
    → Sends upsell nudge
"""
from __future__ import annotations

import asyncio
import datetime
import logging

from app.worker import celery_app

logger = logging.getLogger(__name__)

REMINDER_SENT_PREFIX  = "reminder_sent"
REMINDER_SENT_TTL     = 60 * 60 * 25   # 25 hours
FOLLOWUP_SENT_PREFIX  = "followup_sent"
FOLLOWUP_SENT_TTL     = 60 * 60 * 25
PKG_EXPIRY_PREFIX     = "pkg_expiry_sent"
PKG_EXPIRY_TTL        = 60 * 60 * 25
PKG_UPSELL_PREFIX     = "pkg_upsell_sent"
PKG_UPSELL_TTL        = 60 * 60 * 24 * 7  # 7 days (don't spam upsell)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ── Appointment reminders ─────────────────────────────────────────────────────

@celery_app.task(
    name="app.tasks.reminder_tasks.send_appointment_reminders",
    bind=True, max_retries=3, default_retry_delay=60,
)
def send_appointment_reminders(self, hours_ahead: int = 24):
    return _run_async(_send_reminders_async(hours_ahead))


async def _send_reminders_async(hours_ahead: int):
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.core.redis_client import get_redis
    from app.appointments.repository import AppointmentRepository
    from app.comms.service import CommsService

    now          = datetime.datetime.utcnow()
    window_start = now + datetime.timedelta(hours=hours_ahead) - datetime.timedelta(minutes=30)
    window_end   = now + datetime.timedelta(hours=hours_ahead) + datetime.timedelta(minutes=30)

    # DB flag attribute name for this reminder type
    db_flag = "reminder_24h_sent" if hours_ahead == 24 else "reminder_2h_sent"

    redis      = await get_redis()
    comms      = CommsService()
    sent_count = 0

    async with async_session_factory() as session:
        repo  = AppointmentRepository(session, redis)
        appts = await repo.get_appointments_for_reminder(window_start, window_end)

        for appt in appts:
            # ── Primary guard: DB flag (survives Redis restarts) ──────────
            if getattr(appt, db_flag, False):
                continue

            # ── Secondary guard: Redis (prevents double-send within TTL) ─
            dedup_key = f"{REMINDER_SENT_PREFIX}:{hours_ahead}h:{appt.id}"
            if await redis.exists(dedup_key):
                continue

            patient = appt.patient
            if not patient:
                continue

            branch_name = appt.branch.name  if appt.branch  else "HASTA Clinic"
            doctor_name = appt.doctor.full_name if appt.doctor else None
            date_str    = appt.appointment_date.strftime("%A, %-d %B %Y")
            time_str    = appt.start_time.strftime("%-I:%M %p")

            result = await comms.send_appointment_reminder(
                patient_name  = patient.full_name,
                patient_phone = patient.phone,
                patient_email = patient.email,
                clinic_name   = branch_name,
                date_str      = date_str,
                time_str      = time_str,
                doctor_name   = doctor_name,
                hours_ahead   = hours_ahead,
                branch_id     = str(appt.branch_id),
            )

            logger.info(
                "REMINDER [T-%dh] → %s (%s): channel=%s success=%s",
                hours_ahead, patient.full_name, patient.phone,
                result.channel, result.success,
            )

            if result.success:
                # Stamp the DB flag so this appointment is never reminded again
                setattr(appt, db_flag, True)
                await session.commit()
                # Also set Redis key for belt-and-suspenders within the TTL window
                await redis.set(dedup_key, "1", ex=REMINDER_SENT_TTL)
                sent_count += 1
            else:
                # Send failed — don't set flag, will retry on next beat run
                logger.warning(
                    "REMINDER [T-%dh] failed for %s: %s",
                    hours_ahead, appt.id, result.error,
                )

    logger.info("send_appointment_reminders(T-%dh): sent %d", hours_ahead, sent_count)
    return {"sent": sent_count, "hours_ahead": hours_ahead}


# ── Booking confirmation + prep instructions (P2-12) ─────────────────────────

@celery_app.task(
    name="app.tasks.reminder_tasks.send_booking_confirmation_task",
    bind=True, max_retries=2, default_retry_delay=30,
)
def send_booking_confirmation_task(self, appointment_id: str):
    """Send WhatsApp booking confirmation including service prep instructions."""
    return _run_async(_send_booking_confirmation_async(appointment_id))


async def _send_booking_confirmation_async(appointment_id: str):
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.db.models.appointment import Appointment
    from app.comms.service import CommsService

    async with async_session_factory() as session:
        result = await session.execute(
            select(Appointment)
            .options(
                selectinload(Appointment.patient),
                selectinload(Appointment.branch),
                selectinload(Appointment.doctor),
            )
            .where(Appointment.id == appointment_id)
        )
        appt = result.scalars().first()

        if not appt:
            logger.warning("send_booking_confirmation: appointment %s not found", appointment_id)
            return {"status": "not_found"}

        patient = appt.patient
        if not patient or not patient.phone:
            logger.warning("send_booking_confirmation: no patient/phone for %s", appointment_id)
            return {"status": "no_patient"}

        branch_name = appt.branch.name if appt.branch else "HASTA Clinic"
        doctor_name = appt.doctor.full_name if appt.doctor else None
        date_str    = appt.appointment_date.strftime("%A, %-d %B %Y")
        time_str    = appt.start_time.strftime("%-I:%M %p")

        comms  = CommsService()
        result = await comms.send_booking_confirmation(
            patient_name      = patient.full_name,
            patient_phone     = patient.phone,
            patient_email     = patient.email,
            clinic_name       = branch_name,
            date_str          = date_str,
            time_str          = time_str,
            doctor_name       = doctor_name,
            queue_token       = appt.queue_token,
            prep_instructions = appt.prep_instructions,
            branch_id         = str(appt.branch_id),
        )

        logger.info(
            "BOOKING CONFIRMATION → %s (%s): channel=%s success=%s",
            patient.full_name, patient.phone,
            result.channel, result.success,
        )
        return {"sent": result.success, "channel": result.channel}


# ── Slot lock cleanup ─────────────────────────────────────────────────────────

@celery_app.task(name="app.tasks.reminder_tasks.expire_slot_locks", bind=True)
def expire_slot_locks(self):
    return _run_async(_expire_locks_async())


async def _expire_locks_async():
    from app.core.redis_client import get_redis
    redis   = await get_redis()
    pattern = "slot:*:00000000-0000-0000-0000-000000000000:*"
    keys    = []
    async for key in redis.scan_iter(pattern, count=100):
        keys.append(key)
    if keys:
        await redis.delete(*keys)
        logger.info("expire_slot_locks: cleaned %d stale locks", len(keys))
    return {"cleaned": len(keys)}


# ── Clinical follow-up reminders ──────────────────────────────────────────────

@celery_app.task(
    name="app.tasks.reminder_tasks.send_follow_up_reminders",
    bind=True, max_retries=3, default_retry_delay=60,
)
def send_follow_up_reminders(self):
    return _run_async(_send_follow_ups_async())


async def _send_follow_ups_async():
    import datetime
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.core.redis_client import get_redis
    from app.db.models.clinical import ClinicalNote
    from app.comms.service import CommsService

    today      = datetime.date.today()
    redis      = await get_redis()
    comms      = CommsService()
    sent_count = 0

    async with async_session_factory() as session:
        result = await session.execute(
            select(ClinicalNote)
            .options(
                selectinload(ClinicalNote.patient),
                selectinload(ClinicalNote.doctor),
                selectinload(ClinicalNote.appointment),
            )
            .where(ClinicalNote.follow_up_date == today)
        )
        notes = result.scalars().all()

        for note in notes:
            dedup_key = f"{FOLLOWUP_SENT_PREFIX}:{today.isoformat()}:{note.id}"
            if await redis.exists(dedup_key):
                continue

            patient = note.patient
            if not patient:
                continue

            appt        = note.appointment
            branch_name = appt.branch.name if (appt and appt.branch) else "HASTA Clinic"
            doctor_name = note.doctor.full_name if note.doctor else None

            # Calculate days since the original appointment
            days_since = 0
            if appt and appt.appointment_date:
                days_since = (today - appt.appointment_date).days

            send_result = await comms.send_follow_up_reminder(
                patient_name  = patient.full_name,
                patient_phone = patient.phone,
                patient_email = patient.email,
                clinic_name   = branch_name,
                doctor_name   = doctor_name,
                days_since    = max(days_since, 1),
                branch_id     = str(appt.branch_id) if appt else None,
            )

            logger.info(
                "FOLLOW-UP → %s (%s): channel=%s success=%s",
                patient.full_name, patient.phone,
                send_result.channel, send_result.success,
            )

            await redis.set(dedup_key, "1", ex=FOLLOWUP_SENT_TTL)
            sent_count += 1

    logger.info("send_follow_up_reminders: sent %d for %s", sent_count, today)
    return {"sent": sent_count, "date": str(today)}


# ── Package expiry warnings ───────────────────────────────────────────────────

@celery_app.task(
    name="app.tasks.reminder_tasks.send_package_expiry_warnings",
    bind=True, max_retries=3, default_retry_delay=60,
)
def send_package_expiry_warnings(self):
    return _run_async(_send_pkg_expiry_async())


async def _send_pkg_expiry_async():
    import datetime
    from sqlalchemy import and_, select
    from sqlalchemy.orm import selectinload
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.core.redis_client import get_redis
    from app.db.models.package import PatientPackage, PackageStatus
    from app.comms.service import CommsService

    today   = datetime.date.today()
    cutoff  = today + datetime.timedelta(days=7)
    redis   = await get_redis()
    comms   = CommsService()
    sent    = 0

    async with async_session_factory() as session:
        result = await session.execute(
            select(PatientPackage)
            .options(
                selectinload(PatientPackage.patient),
                selectinload(PatientPackage.package),
            )
            .where(
                PatientPackage.status == PackageStatus.ACTIVE,
                PatientPackage.expiry_date >= today,
                PatientPackage.expiry_date <= cutoff,
                PatientPackage.sessions_remaining > 0,
            )
        )
        rows = result.scalars().all()

        for pp in rows:
            dedup_key = f"{PKG_EXPIRY_PREFIX}:{pp.id}"
            if await redis.exists(dedup_key):
                continue

            patient  = pp.patient
            pkg      = pp.package
            if not patient or not pkg:
                continue

            days_left = (pp.expiry_date - today).days

            send_result = await comms.send_package_expiry_warning(
                patient_name   = patient.full_name,
                patient_phone  = patient.phone,
                patient_email  = patient.email,
                clinic_name    = "HASTA Clinic",
                package_name   = pkg.name,
                sessions_left  = pp.sessions_remaining,
                days_to_expiry = days_left,
                branch_id      = str(pp.branch_id),
            )

            logger.info(
                "PKG EXPIRY → %s (%s) pkg=%s days=%d: channel=%s success=%s",
                patient.full_name, patient.phone, pkg.name, days_left,
                send_result.channel, send_result.success,
            )

            await redis.set(dedup_key, "1", ex=PKG_EXPIRY_TTL)
            sent += 1

    logger.info("send_package_expiry_warnings: sent %d", sent)
    return {"sent": sent}


# ── Package upsell nudges ──────────────────────────────────────────────────────

@celery_app.task(
    name="app.tasks.reminder_tasks.send_package_upsell_nudges",
    bind=True, max_retries=3, default_retry_delay=60,
)
def send_package_upsell_nudges(self):
    return _run_async(_send_pkg_upsell_async())


async def _send_pkg_upsell_async():
    import datetime
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.core.redis_client import get_redis
    from app.db.models.package import PatientPackage, PackageStatus
    from app.comms.service import CommsService

    today = datetime.date.today()
    redis = await get_redis()
    comms = CommsService()
    sent  = 0

    async with async_session_factory() as session:
        result = await session.execute(
            select(PatientPackage)
            .options(
                selectinload(PatientPackage.patient),
                selectinload(PatientPackage.package),
            )
            .where(
                PatientPackage.status == PackageStatus.ACTIVE,
                PatientPackage.expiry_date >= today,
            )
        )
        rows = result.scalars().all()

        for pp in rows:
            if pp.sessions_total <= 0:
                continue
            pct_remaining = pp.sessions_remaining / pp.sessions_total
            # Send nudge when 20% or fewer sessions remain
            if pct_remaining > 0.20:
                continue

            dedup_key = f"{PKG_UPSELL_PREFIX}:{pp.id}"
            if await redis.exists(dedup_key):
                continue

            patient = pp.patient
            pkg     = pp.package
            if not patient or not pkg:
                continue

            send_result = await comms.send_package_upsell(
                patient_name  = patient.full_name,
                patient_phone = patient.phone,
                patient_email = patient.email,
                clinic_name   = "HASTA Clinic",
                package_name  = pkg.name,
                sessions_left = pp.sessions_remaining,
                branch_id     = str(pp.branch_id),
            )

            logger.info(
                "PKG UPSELL → %s (%s) pkg=%s sessions_left=%d: channel=%s success=%s",
                patient.full_name, patient.phone, pkg.name, pp.sessions_remaining,
                send_result.channel, send_result.success,
            )

            await redis.set(dedup_key, "1", ex=PKG_UPSELL_TTL)
            sent += 1

    logger.info("send_package_upsell_nudges: sent %d", sent)
    return {"sent": sent}


# ── P3-07: Waitlist slot-freed sweep ─────────────────────────────────────────

@celery_app.task(
    name="app.tasks.reminder_tasks.sweep_waitlist_for_slot",
    bind=True, max_retries=2, default_retry_delay=60,
)
def sweep_waitlist_for_slot(self, appointment_id: str, branch_id: str) -> dict:
    """
    Called after an appointment cancellation frees a slot.
    Finds WAITING waitlist entries matching the freed date + doctor
    and sends a WhatsApp notification to the next eligible patient.
    """
    return _run_async(_sweep_waitlist_async(self, appointment_id, branch_id))


async def _sweep_waitlist_async(task, appointment_id: str, branch_id: str) -> dict:
    from uuid import UUID as _UUID
    from sqlalchemy import select, and_
    from sqlalchemy.orm import selectinload
    from app.core.database import AsyncSessionLocal
    from app.core.redis_client import get_redis_pool
    from app.db.models.appointment import Appointment
    from app.db.models.waitlist import WaitlistEntry, WaitlistStatus
    from app.comms.service import CommsService
    from app.comms.templates import appointment_reminder
    from datetime import datetime, timezone

    async with AsyncSessionLocal() as session:
        redis = await get_redis_pool()

        # Load the cancelled appointment to get date + doctor
        appt = await session.get(Appointment, _UUID(appointment_id))
        if not appt:
            logger.warning("sweep_waitlist: appointment %s not found", appointment_id)
            return {"notified": 0}

        # Find WAITING entries for the same branch + date (+/- doctor match)
        filters = [
            WaitlistEntry.branch_id      == _UUID(branch_id),
            WaitlistEntry.preferred_date == appt.appointment_date,
            WaitlistEntry.status         == WaitlistStatus.WAITING,
            WaitlistEntry.expires_at     > datetime.now(timezone.utc),
        ]
        if appt.doctor_id:
            # Prefer entries requesting this specific doctor first
            doctor_stmt = (
                select(WaitlistEntry)
                .options(selectinload(WaitlistEntry.patient))
                .where(and_(*filters, WaitlistEntry.doctor_id == appt.doctor_id))
                .order_by(WaitlistEntry.created_at.asc())
                .limit(1)
            )
            result = await session.execute(doctor_stmt)
            entry  = result.scalars().first()

        if not appt.doctor_id or not entry:
            # Fall back to any WAITING entry for this date
            any_stmt = (
                select(WaitlistEntry)
                .options(selectinload(WaitlistEntry.patient))
                .where(and_(*filters))
                .order_by(WaitlistEntry.created_at.asc())
                .limit(1)
            )
            result = await session.execute(any_stmt)
            entry  = result.scalars().first()

        if not entry:
            logger.info("sweep_waitlist: no WAITING entries for %s on %s",
                        branch_id, appt.appointment_date)
            return {"notified": 0}

        # Redis dedup — avoid double-notifying
        dedup_key = f"waitlist_notified:{entry.id}"
        if await redis.exists(dedup_key):
            return {"notified": 0}

        patient = entry.patient
        if not patient or not patient.phone:
            return {"notified": 0}

        comms  = CommsService(redis)
        date_s = appt.appointment_date.strftime("%A, %d %B %Y")
        time_s = appt.start_time.strftime("%I:%M %p") if appt.start_time else "—"
        msg    = appointment_reminder(
            patient_name = patient.full_name,
            clinic_name  = "HASTA Clinic",
            date_str     = date_s,
            time_str     = time_s,
            doctor_name  = None,
            hours_ahead  = 24,
        )
        # Override event for clarity in logs
        msg = msg._replace(event="waitlist_slot_available") if hasattr(msg, "_replace") else msg

        await comms.send_whatsapp(to=patient.phone, payload=msg)

        # Mark entry as NOTIFIED
        entry.status      = WaitlistStatus.NOTIFIED
        entry.notified_at = datetime.now(timezone.utc)
        await session.commit()

        await redis.setex(dedup_key, 60 * 60 * 2, "1")  # 2h TTL

        logger.info("sweep_waitlist: notified patient %s (%s) for slot on %s",
                    patient.full_name, patient.phone, appt.appointment_date)
        return {"notified": 1}
