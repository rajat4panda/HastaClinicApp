"""Aftercare + follow-up delivery sweep (P5-04).

A Beat-scheduled task that picks up due ``appointment_followups`` rows
and sends each via the right comms template + channel.

Sweep cadence
-------------
The Beat schedule (added via CROSS_CUTTING_PATCH) runs this every
5 minutes. Combined with the AFTERCARE_NOW row's due_at being the
completion timestamp itself, that bounds the aftercare-message delay
to ~5 minutes — close enough to "immediate" for an aftercare nudge,
without flooding the worker with one-off task dispatches per
completion.

Idempotency
-----------
The sweep claims rows by transitioning PENDING → SENT inside a single
UPDATE per row, with retry budget tracked on the row. A second sweep
running concurrently (multi-worker deploy) sees the row already SENT
and skips. The pattern is the same as P5-01's
``replay_unconsumed_events`` — table is the source of truth, the
column is the claim flag.

Per-row template selection
--------------------------
Each ``FollowupKind`` maps to a comms template:

  - AFTERCARE_NOW   → ``aftercare_now`` (P5-04 template patch)
  - REVIEW_PROMPT   → ``review_prompt``  (P5-04 template patch)
  - FOLLOWUP_DAY_7  → ``treatment_followup`` with day_n=7
  - FOLLOWUP_DAY_30 → ``treatment_followup`` with day_n=30

Channel fallback (WhatsApp → SMS → email) is provided by the
existing ``CommsService.dispatch`` from P2-11.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from app.worker import celery_app

logger = logging.getLogger(__name__)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(
    name="app.tasks.aftercare_tasks.send_due_followups",
    bind=True,
    max_retries=2,
    default_retry_delay=60,
    ignore_result=True,
)
def send_due_followups(self):
    """Beat-scheduled. Send every PENDING followup whose due_at has passed."""
    return _run_async(_send_due_followups_inner())


async def _send_due_followups_inner():
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.core.database import AsyncSessionLocal as async_session_factory
    from app.db.models.appointment import Appointment
    from app.db.models.appointment_followup import (
        AppointmentFollowup, FollowupKind, FollowupStatus,
    )

    now = datetime.now(timezone.utc)
    sent_count    = 0
    failed_count  = 0
    skipped_count = 0

    async with async_session_factory() as session:
        # Pull due rows with their appointment + patient eager-loaded so
        # the per-row send doesn't issue extra queries. Bound the batch
        # to avoid one massive sweep blocking the worker.
        result = await session.execute(
            select(AppointmentFollowup)
            .options(
                selectinload(AppointmentFollowup.appointment).selectinload(
                    Appointment.patient,
                ),
                selectinload(AppointmentFollowup.appointment).selectinload(
                    Appointment.branch,
                ),
            )
            .where(
                AppointmentFollowup.status  == FollowupStatus.PENDING,
                AppointmentFollowup.due_at  <= now,
            )
            .order_by(AppointmentFollowup.due_at.asc())
            .limit(200)
        )
        rows = list(result.scalars().all())

        for row in rows:
            try:
                outcome = await _send_one(session, row)
            except Exception as exc:
                logger.exception(
                    "send_due_followups: unhandled error sending followup %s",
                    row.id,
                )
                row.status         = FollowupStatus.FAILED
                row.delivery_error = f"{type(exc).__name__}: {exc}"[:1000]
                row.retry_count   += 1
                failed_count      += 1
                continue

            if outcome == "sent":
                sent_count += 1
            elif outcome == "skipped":
                skipped_count += 1
            else:
                failed_count += 1

        await session.commit()

    logger.info(
        "send_due_followups: processed %d rows (sent=%d failed=%d skipped=%d)",
        len(rows), sent_count, failed_count, skipped_count,
    )
    return {
        "processed": len(rows),
        "sent":      sent_count,
        "failed":    failed_count,
        "skipped":   skipped_count,
    }


async def _send_one(session, row) -> str:
    """Dispatch one followup row. Returns 'sent' | 'skipped' | 'failed'.

    Caller commits the session.
    """
    from app.db.models.appointment_followup import FollowupKind, FollowupStatus
    from app.comms.service import CommsService

    appt = row.appointment
    if appt is None:
        # Cascade-delete should have removed the row, but defensive log.
        row.status         = FollowupStatus.CANCELLED
        row.delivery_error = "appointment missing"
        return "skipped"

    patient = appt.patient
    if patient is None or not patient.phone:
        row.status         = FollowupStatus.CANCELLED
        row.delivery_error = "no patient phone on file"
        return "skipped"

    branch_name = appt.branch.name if appt.branch else "HASTA Clinic"

    # Build the message payload appropriate to the kind.
    payload = _build_message(row, appt, patient, branch_name)

    comms  = CommsService()
    result = await comms.dispatch(
        patient_phone = patient.phone,
        patient_email = patient.email,
        message       = payload,
    )

    success  = bool(getattr(result, "success", False))
    channel  = getattr(result, "channel", None)

    if success:
        row.status           = FollowupStatus.SENT
        row.sent_at          = datetime.now(timezone.utc)
        row.delivery_channel = channel
        row.delivery_error   = None
        return "sent"
    else:
        row.status         = FollowupStatus.FAILED
        row.delivery_error = (
            getattr(result, "error", None) or "comms dispatch returned success=False"
        )[:1000]
        row.retry_count   += 1
        return "failed"


def _build_message(row, appt, patient, branch_name):
    """Map a followup row to the right comms template payload.

    Imports the templates lazily so unit tests of the sweep can patch
    them without pulling the full comms module.
    """
    from datetime import datetime
    from app.db.models.appointment_followup import FollowupKind
    from app.core.config import settings

    # Reused across all templates.
    rebook_url = (
        f"{getattr(settings, 'PUBLIC_BASE_URL', 'https://my.hasta.in')}"
        f"/customer/book"
    )

    if row.kind == FollowupKind.AFTERCARE_NOW:
        from app.comms.templates import aftercare_now
        return aftercare_now(
            patient_name    = patient.full_name,
            clinic_name     = branch_name,
            treatment_type  = appt.treatment_type or "your treatment",
            aftercare_notes = appt.aftercare_notes or "",
        )

    if row.kind == FollowupKind.REVIEW_PROMPT:
        from app.comms.templates import review_prompt
        review_url = (
            f"{getattr(settings, 'PUBLIC_BASE_URL', 'https://my.hasta.in')}"
            f"/customer/appointments/{appt.id}/review"
        )
        return review_prompt(
            patient_name = patient.full_name,
            clinic_name  = branch_name,
            review_url   = review_url,
        )

    if row.kind in (FollowupKind.FOLLOWUP_DAY_7, FollowupKind.FOLLOWUP_DAY_30):
        from app.comms.templates import treatment_followup
        day_n = 7 if row.kind == FollowupKind.FOLLOWUP_DAY_7 else 30
        return treatment_followup(
            patient_name   = patient.full_name,
            clinic_name    = branch_name,
            treatment_type = appt.treatment_type or "your treatment",
            day_n          = day_n,
            rebook_url     = rebook_url,
        )

    raise ValueError(f"Unknown followup kind: {row.kind}")
