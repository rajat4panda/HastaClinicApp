"""
Celery tasks for scheduled report delivery (P4-02, P4-09).

Beat schedule adds one entry:
  dispatch-report-schedules  ·  crontab(minute="*/1")

Per tick:
  1. Reads active ReportSchedule rows whose send_time matches now (IST).
  2. Confirms frequency applies to today.
  3. Enqueues fire_scheduled_report for each match (failures isolate per row).

fire_scheduled_report:
  • Runs the report service for the correct date range
  • Writes the exported payload to /app/uploads/reports/...
  • Emails a secure download link to each recipient via CommsService
"""
from __future__ import annotations

import asyncio
import datetime
import logging
from datetime import date, timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.db.models.report_schedule import ReportSchedule
from app.reports.base import ExportFormat, get_adapter
from app.reports.services import REPORT_REGISTRY
from app.worker import celery_app


UPLOADS_DIR = Path("/app/uploads/reports")


log = logging.getLogger("app.tasks.report_schedule")

# Asia/Kolkata without pytz dependency — UTC + 5:30
IST_OFFSET = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


# ─────────────────────────────────────────────────────────────────────────────
# Dispatcher — runs every minute
# ─────────────────────────────────────────────────────────────────────────────

@celery_app.task(name="app.tasks.report_schedule_tasks.dispatch_due_schedules")
def dispatch_due_schedules() -> dict:
    """Scan active schedules, enqueue fires. Returns a summary."""
    return asyncio.run(_async_dispatch())


async def _async_dispatch() -> dict:
    now_ist = datetime.datetime.now(tz=IST_OFFSET)
    now_hhmm = now_ist.strftime("%H:%M")
    today = now_ist.date()
    dow = now_ist.weekday()  # 0 = Monday

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(ReportSchedule).where(
                ReportSchedule.is_active.is_(True),
                ReportSchedule.send_time == now_hhmm,
            )
        )
        schedules = result.scalars().all()

    fired = 0
    for s in schedules:
        if not _should_fire_today(s.frequency, today, dow):
            continue
        fire_scheduled_report.delay(str(s.id))
        fired += 1

    log.info(
        "dispatch_due_schedules: checked %d, fired %d at %s IST",
        len(schedules), fired, now_hhmm,
    )
    return {"checked": len(schedules), "fired": fired, "time_ist": now_hhmm}


def _should_fire_today(frequency: str, today: date, dow: int) -> bool:
    if frequency == "DAILY":
        return True
    if frequency == "WEEKLY":
        return dow == 0  # Monday
    if frequency == "MONTHLY":
        return today.day == 1
    return False


# ─────────────────────────────────────────────────────────────────────────────
# Fire one schedule
# ─────────────────────────────────────────────────────────────────────────────

@celery_app.task(
    name="app.tasks.report_schedule_tasks.fire_scheduled_report",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
)
def fire_scheduled_report(self, schedule_id: str) -> dict:
    try:
        return asyncio.run(_async_fire(UUID(schedule_id)))
    except Exception as exc:
        log.exception("fire_scheduled_report failed for %s", schedule_id)
        raise self.retry(exc=exc)


async def _async_fire(schedule_id: UUID) -> dict:
    async with AsyncSessionLocal() as session:
        schedule = await session.get(ReportSchedule, schedule_id)
        if schedule is None or not schedule.is_active:
            return {"skipped": True, "reason": "inactive_or_missing"}

        svc = REPORT_REGISTRY.get(schedule.report_name)
        if svc is None:
            schedule.last_error = f"Unknown report_name: {schedule.report_name}"
            await session.commit()
            return {"error": schedule.last_error}

        today = datetime.date.today()

        # Frequency dictates the date range
        if schedule.frequency == "DAILY":
            date_from = today
            date_to   = today
        elif schedule.frequency == "WEEKLY":
            date_from = today - timedelta(days=7)
            date_to   = today - timedelta(days=1)
        elif schedule.frequency == "MONTHLY":
            first_of_this_month = today.replace(day=1)
            date_to = first_of_this_month - timedelta(days=1)
            date_from = date_to.replace(day=1)
        else:
            schedule.last_error = f"Unknown frequency: {schedule.frequency}"
            await session.commit()
            return {"error": schedule.last_error}

        try:
            result = await svc.run(
                session=session,
                branch_id=schedule.branch_id,
                date_from=date_from,
                date_to=date_to,
            )
            adapter = get_adapter(ExportFormat(schedule.format))
            payload = adapter.render(result)

            # Write to disk under /app/uploads/reports/<branch>/<YYYY-MM>/
            month_dir = UPLOADS_DIR / str(schedule.branch_id) / today.strftime("%Y-%m")
            month_dir.mkdir(parents=True, exist_ok=True)

            filename = (
                f"{schedule.report_name}_{date_from}_{date_to}.{schedule.format.lower()}"
            )
            filepath = month_dir / filename
            filepath.write_bytes(payload)

            # Public-facing URL (served by Nginx from the uploads volume)
            public_url = (
                f"{getattr(settings, 'PUBLIC_BASE_URL', '')}"
                f"/uploads/reports/{schedule.branch_id}/"
                f"{today.strftime('%Y-%m')}/{filename}"
            )

            # Email using the existing CommsService pattern
            from app.comms.service import CommsService
            comms = CommsService()

            subject = f"{result.title} — {date_from} to {date_to}"
            html_body = (
                f"<p>Your scheduled report is ready.</p>"
                f"<p><strong>Report:</strong> {result.title}<br>"
                f"<strong>Range:</strong> {date_from} to {date_to}<br>"
                f"<strong>Branch:</strong> {result.branch_name or schedule.branch_id}</p>"
                f"<p><a href='{public_url}'>Download {schedule.format}</a></p>"
                f"<hr><p style='color:#888;font-size:12px'>Sent by HASTA — scheduled at "
                f"{schedule.send_time} IST ({schedule.frequency}).</p>"
            )

            sent_count = 0
            for recipient in (schedule.recipients or []):
                send_result = await comms.send_email(
                    to_email=recipient,
                    to_name="",
                    subject=subject,
                    html_body=html_body,
                )
                if getattr(send_result, "success", False):
                    sent_count += 1
                else:
                    log.warning(
                        "Report email to %s failed: %s",
                        recipient, getattr(send_result, "error", "unknown"),
                    )

            schedule.last_sent_at = datetime.datetime.utcnow()
            schedule.last_error = (
                None if sent_count == len(schedule.recipients)
                else f"Delivered to {sent_count}/{len(schedule.recipients)} recipients"
            )
            await session.commit()
            return {
                "sent": sent_count,
                "total_recipients": len(schedule.recipients),
                "filename": filename,
                "path": str(filepath),
            }

        except Exception as exc:
            schedule.last_error = f"{type(exc).__name__}: {exc}"
            await session.commit()
            log.exception("Schedule %s fire failed", schedule_id)
            raise
