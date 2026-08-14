"""No-show recovery metric (P5-13).

Computes the trio of numbers the dashboard tile needs in one DB
roundtrip: today's no-show count, the rolling-window no-show rate,
and the recovery rate (no-shows that got rebooked within the window).

Why this lives in its own module rather than as another method on
``AnalyticsService``: the recovery query has its own conceptual unit
(self-join via correlated EXISTS) and its own constant
(``REBOOK_WINDOW_DAYS``) that we'd want to flag-flip per branch in
the future. Keeping it separate makes both the query and any future
per-branch tuning testable in isolation.

Recovery definition
-------------------
A no-show is "recovered" when the same patient has a subsequent
appointment in CONFIRMED, COMPLETED, or CHECKED_IN status whose
``created_at`` falls within ``REBOOK_WINDOW_DAYS`` of the original
no-show's ``appointment_date``.

Why "created within window" rather than "scheduled within window":
the metric tracks our recovery ACTION effectiveness, not the patient's
calendar preference. A patient who gets the WhatsApp rebook nudge and
books for next month still counts as recovered — we got them back. A
patient who organically drifts in 6 months later did not respond to
our nudge.

Why this counts no-shows from the appointments table directly,
not from ``appointment_deposit_forfeitures``: forfeiture rows only
exist for appointments processed since P5-03. Counting from
appointments makes the metric work backward into history without
requiring a backfill, and it also captures walk-in no-shows
(no deposit ⇒ no forfeiture row).
"""
from __future__ import annotations

import datetime
from dataclasses import asdict, dataclass
from uuid import UUID

from sqlalchemy import and_, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.appointment import Appointment, AppointmentStatus


# Default window. Configurable per branch in a future ticket — for now
# 30 days matches the PRD's "no-show rate ↓ 30%" measurement period.
REBOOK_WINDOW_DAYS = 30


@dataclass
class RecoveryWindow:
    no_shows:           int
    completed:          int
    no_show_rate_pct:   float    # 0.0 if denominator zero
    recovered:          int
    recovery_rate_pct:  float    # 0.0 if no_shows zero


@dataclass
class RecoveryMetric:
    today:        int
    window_days:  int
    window:       RecoveryWindow

    def to_dict(self) -> dict:
        d = asdict(self)
        # Inner dataclass is also flattened by asdict, so the shape the
        # frontend sees is exactly what the docstring describes.
        return d


# ── Pure helper (testable without a DB) ─────────────────────────────────────

def compute_rates(no_shows: int, completed: int, recovered: int) -> tuple[float, float]:
    """Compute (no_show_rate_pct, recovery_rate_pct) from counts.

    Pure function — no DB. Pinned by ``test_no_show_recovery_rates.py``
    so the dashboard's KPI math doesn't drift if the query is rewritten.

    no_show_rate denominator  = no_shows + completed
    recovery_rate denominator = no_shows
    Both return 0.0 when the denominator is zero (avoids division-by-zero
    and avoids displaying a misleading "100%" when there's no data).
    """
    if no_shows < 0 or completed < 0 or recovered < 0:
        raise ValueError(
            f"Counts must be non-negative: no_shows={no_shows}, "
            f"completed={completed}, recovered={recovered}"
        )
    if recovered > no_shows:
        # The query should make this impossible (every recovered row is
        # by construction a no-show). But if a future refactor breaks
        # that invariant, surface it loudly here rather than show a
        # >100% recovery rate on the dashboard.
        raise ValueError(
            f"recovered ({recovered}) exceeds no_shows ({no_shows})"
        )

    no_show_denom = no_shows + completed
    no_show_rate  = (100.0 * no_shows / no_show_denom) if no_show_denom > 0 else 0.0
    recovery_rate = (100.0 * recovered / no_shows)     if no_shows      > 0 else 0.0
    return round(no_show_rate, 1), round(recovery_rate, 1)


# ── Query (the only DB-touching code in this module) ───────────────────────

async def fetch_recovery_metric(
    session:    AsyncSession,
    branch_id:  UUID,
    *,
    window_days: int = REBOOK_WINDOW_DAYS,
    today:       datetime.date | None = None,
) -> RecoveryMetric:
    """Run all three counts (one trip per count) and assemble the metric.

    ``today`` is overridable for tests — production callers omit it
    and let the function read the system clock.
    """
    today        = today or datetime.date.today()
    window_start = today - datetime.timedelta(days=window_days)

    today_count      = await _count_today_no_shows(session, branch_id, today)
    window_no_shows  = await _count_window_status(
        session, branch_id, window_start, today, AppointmentStatus.NO_SHOW,
    )
    window_completed = await _count_window_status(
        session, branch_id, window_start, today, AppointmentStatus.COMPLETED,
    )
    recovered = await _count_recovered(
        session, branch_id, window_start, today, window_days,
    )

    no_show_rate, recovery_rate = compute_rates(
        window_no_shows, window_completed, recovered,
    )

    return RecoveryMetric(
        today       = today_count,
        window_days = window_days,
        window      = RecoveryWindow(
            no_shows           = window_no_shows,
            completed          = window_completed,
            no_show_rate_pct   = no_show_rate,
            recovered          = recovered,
            recovery_rate_pct  = recovery_rate,
        ),
    )


# ── Internal scalars ────────────────────────────────────────────────────────

async def _scalar(session: AsyncSession, stmt) -> int:
    result = await session.execute(stmt)
    return int(result.scalar() or 0)


async def _count_today_no_shows(
    session: AsyncSession, branch_id: UUID, today: datetime.date,
) -> int:
    return await _scalar(session, select(func.count()).select_from(Appointment).where(
        Appointment.branch_id        == branch_id,
        Appointment.appointment_date == today,
        Appointment.status           == AppointmentStatus.NO_SHOW,
    ))


async def _count_window_status(
    session:      AsyncSession,
    branch_id:    UUID,
    window_start: datetime.date,
    today:        datetime.date,
    status:       AppointmentStatus,
) -> int:
    return await _scalar(session, select(func.count()).select_from(Appointment).where(
        Appointment.branch_id        == branch_id,
        Appointment.appointment_date >= window_start,
        Appointment.appointment_date <= today,
        Appointment.status           == status,
    ))


async def _count_recovered(
    session:      AsyncSession,
    branch_id:    UUID,
    window_start: datetime.date,
    today:        datetime.date,
    window_days:  int,
) -> int:
    """Count no-shows that have a follow-up appointment within window_days.

    Correlated EXISTS keeps the planner on the patient_id + branch_id
    indexes; a self-join would force a hash join and slow this down on
    high-volume branches.
    """
    no_show   = Appointment.__table__.alias("no_show")
    follow_up = Appointment.__table__.alias("follow_up")

    stmt = (
        select(func.count())
        .select_from(no_show)
        .where(
            no_show.c.branch_id        == branch_id,
            no_show.c.status           == AppointmentStatus.NO_SHOW,
            no_show.c.appointment_date >= window_start,
            no_show.c.appointment_date <= today,
            exists().where(and_(
                follow_up.c.patient_id == no_show.c.patient_id,
                follow_up.c.branch_id  == branch_id,
                follow_up.c.status.in_([
                    AppointmentStatus.CONFIRMED,
                    AppointmentStatus.COMPLETED,
                    AppointmentStatus.CHECKED_IN,
                ]),
                follow_up.c.created_at >= no_show.c.appointment_date,
                follow_up.c.created_at <=
                    no_show.c.appointment_date +
                    datetime.timedelta(days=window_days),
            )),
        )
    )
    return await _scalar(session, stmt)
