"""
Clinical progress service — S11-01.

The service does five things:

1. ``record_measurement``    — capture a single measurement; idempotent
                               on (patient, day, source).
2. ``list_measurements``     — paginated history for a patient.
3. ``set_goal`` / ``close_goal``
                             — manage one ACTIVE goal at a time.
4. ``compute_trend``         — assemble the timeline + summary block
                               that the staff and customer UIs both read.
5. ``detect_alerts``         — pure-functional rule pass over a patient's
                               recent measurements; returns alert structs
                               for the caller to persist + publish.

Why detection is pure
---------------------
The alert detector is called from two places: the nightly Celery sweep
(``tasks/progress_alert_tasks.py``) and a per-measurement hook (when a
new row is captured, opportunistically check whether it closes a goal
or unblocks a plateau). Both callers need the *same* detection logic
without any DB side effects, so the detector returns structs and the
caller decides whether to persist.

This keeps the testable surface small: detection is unit-tested with
hand-crafted in-memory measurement lists, no fixture DB needed.

Why we don't enrol patients implicitly
--------------------------------------
A goal is opt-in. The clinic explicitly sets one when starting a plan.
Treatments without a measurable transformation goal (e.g. one-off
laser session for a small mole) should not produce progress alerts.
The active-goal partial unique index enforces "one open goal" — the
service surfaces ``GoalExists`` if a second is attempted.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Iterable, Optional
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.appointment import Appointment, AppointmentStatus
from app.db.models.progress import (
    MeasurementGoal,
    MeasurementGoalStatus,
    MeasurementSource,
    ProgressAlert,
    ProgressAlertStatus,
    ProgressAlertType,
    ProgressMeasurement,
)
from app.events import EventName, publish_event

logger = logging.getLogger(__name__)


# ─── Tuning knobs (HCOS §10 defaults) ──────────────────────────────────────
# These are deliberately small constants rather than DB rows. They
# represent clinical thresholds that change rarely and need code review
# when they do.

PLATEAU_WINDOW_DAYS         = 14
PLATEAU_WEIGHT_DELTA_KG_ABS = Decimal("0.30")  # < 300 g shift in window
NO_CHANGE_MIN_SESSIONS      = 3
NO_CHANGE_WEIGHT_DELTA_KG   = Decimal("0.50")
ADHERENCE_WINDOW_DAYS       = 30
ADHERENCE_THRESHOLD_PCT     = 60.0
RAPID_LOSS_KG_PER_WEEK_MAX  = Decimal("1.50")


# ─── Domain exception ──────────────────────────────────────────────────────

class ProgressError(Exception):
    """Domain-level exception that endpoints map to 4xx."""


class GoalExistsError(ProgressError):
    """A second ACTIVE goal was attempted while one already exists."""


# ─── Detection result struct ───────────────────────────────────────────────

class DetectedAlert:
    """In-memory alert candidate returned by ``detect_alerts``.

    Kept as a plain Python object (not Pydantic) because it's purely
    internal — never serialised, never received from the wire.
    """
    __slots__ = ("alert_type", "window_start", "window_end", "detail", "goal_id")

    def __init__(
        self,
        *,
        alert_type:   ProgressAlertType,
        window_start: date,
        window_end:   date,
        detail:       dict[str, Any],
        goal_id:      Optional[UUID] = None,
    ) -> None:
        self.alert_type   = alert_type
        self.window_start = window_start
        self.window_end   = window_end
        self.detail       = detail
        self.goal_id      = goal_id

    def __repr__(self) -> str:
        return (f"DetectedAlert({self.alert_type.value}, "
                f"{self.window_start}..{self.window_end}, {self.detail})")


# ─── Service ───────────────────────────────────────────────────────────────

class ProgressService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── Measurements ───────────────────────────────────────────────────────

    async def record_measurement(
        self,
        *,
        patient_id:     UUID,
        branch_id:      UUID,
        measured_on:    date,
        source:         MeasurementSource,
        weight_kg:      Optional[Decimal] = None,
        height_cm:      Optional[Decimal] = None,
        body_fat_pct:   Optional[Decimal] = None,
        measurements_jsonb: Optional[dict[str, Any]] = None,
        appointment_id: Optional[UUID] = None,
        recorded_by:    Optional[UUID] = None,
        note:           Optional[str]  = None,
    ) -> ProgressMeasurement:
        """Insert a single measurement. Idempotent on (patient, day, source).

        On duplicate the existing row is updated rather than raising:
        capturing weight on Monday morning and then updating it because
        the patient was wearing shoes is a legitimate retry.
        """
        existing = await self._find_for_day(patient_id, measured_on, source)
        if existing is not None:
            # Update-in-place semantics. The audit_log trigger (P1-06)
            # records the diff on every UPDATE, so no history is lost.
            if weight_kg    is not None: existing.weight_kg    = weight_kg
            if height_cm    is not None: existing.height_cm    = height_cm
            if body_fat_pct is not None: existing.body_fat_pct = body_fat_pct
            if measurements_jsonb is not None:
                # Merge rather than replace — partial updates should not
                # clear keys the caller didn't mention.
                merged = dict(existing.measurements_jsonb or {})
                merged.update(measurements_jsonb)
                existing.measurements_jsonb = merged
            if note is not None:
                existing.note = note
            existing.appointment_id = appointment_id or existing.appointment_id
            existing.recorded_by    = recorded_by    or existing.recorded_by
            existing.updated_at     = datetime.now(timezone.utc)
            await self.db.flush()
            return existing

        row = ProgressMeasurement(
            patient_id     = patient_id,
            branch_id      = branch_id,
            appointment_id = appointment_id,
            measured_on    = measured_on,
            weight_kg      = weight_kg,
            height_cm      = height_cm,
            body_fat_pct   = body_fat_pct,
            measurements_jsonb = measurements_jsonb or {},
            source         = source,
            recorded_by    = recorded_by,
            note           = note,
        )
        self.db.add(row)

        try:
            await self.db.flush()
        except IntegrityError:
            # Concurrent insert raced past our pre-check. Re-fetch and
            # treat as the update path.
            await self.db.rollback()
            existing = await self._find_for_day(patient_id, measured_on, source)
            if existing is None:
                # Should be impossible given the unique constraint, but
                # surface clearly if it happens.
                raise ProgressError("concurrent insert collision")
            return existing

        # Opportunistic detection — see module docstring.
        await self._post_capture_detect(row)
        return row

    async def list_measurements(
        self,
        patient_id: UUID,
        *,
        limit:  int = 50,
        offset: int = 0,
    ) -> list[ProgressMeasurement]:
        stmt = (
            select(ProgressMeasurement)
            .where(ProgressMeasurement.patient_id == patient_id)
            .order_by(ProgressMeasurement.measured_on.desc(),
                      ProgressMeasurement.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self.db.execute(stmt)).scalars().all())

    # ── Goals ──────────────────────────────────────────────────────────────

    async def get_active_goal(self, patient_id: UUID) -> Optional[MeasurementGoal]:
        stmt = (
            select(MeasurementGoal)
            .where(
                MeasurementGoal.patient_id == patient_id,
                MeasurementGoal.status == MeasurementGoalStatus.ACTIVE,
            )
            .limit(1)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def set_goal(
        self,
        *,
        patient_id:  UUID,
        branch_id:   UUID,
        start_date:  date,
        target_date: date,
        target_jsonb:   dict[str, Any],
        baseline_jsonb: Optional[dict[str, Any]] = None,
        description: Optional[str] = None,
        created_by:  Optional[UUID] = None,
    ) -> MeasurementGoal:
        existing = await self.get_active_goal(patient_id)
        if existing is not None:
            raise GoalExistsError(
                "patient already has an active goal — close it first"
            )

        # If no baseline was provided, snapshot the most recent
        # measurement values for the keys the goal cares about.
        if not baseline_jsonb:
            baseline_jsonb = await self._snapshot_baseline(patient_id, target_jsonb.keys())

        goal = MeasurementGoal(
            patient_id   = patient_id,
            branch_id    = branch_id,
            start_date   = start_date,
            target_date  = target_date,
            target_jsonb = target_jsonb,
            baseline_jsonb = baseline_jsonb,
            description  = description,
            created_by   = created_by,
        )
        self.db.add(goal)
        await self.db.flush()
        return goal

    async def close_goal(
        self,
        goal_id: UUID,
        *,
        status: MeasurementGoalStatus,
        reason: Optional[str] = None,
    ) -> MeasurementGoal:
        if status not in (MeasurementGoalStatus.ACHIEVED, MeasurementGoalStatus.ABANDONED):
            raise ProgressError("close_goal only accepts ACHIEVED or ABANDONED")

        goal = await self.db.get(MeasurementGoal, goal_id)
        if goal is None:
            raise ProgressError("goal not found")
        if goal.status != MeasurementGoalStatus.ACTIVE:
            raise ProgressError(f"goal is already {goal.status.value}")

        goal.status        = status
        goal.closed_at     = datetime.now(timezone.utc)
        goal.closed_reason = reason
        await self.db.flush()
        return goal

    # ── Trend assembly ─────────────────────────────────────────────────────

    async def compute_trend(
        self,
        patient_id: UUID,
        *,
        window_days: int = 90,
    ) -> dict[str, Any]:
        """Return a structure ready to feed ``TrendResponse``.

        Kept dict-shaped so the router can call ``TrendResponse.model_validate``
        without us touching Pydantic in the service layer.
        """
        today        = date.today()
        window_start = today - timedelta(days=window_days)

        stmt = (
            select(ProgressMeasurement)
            .where(
                ProgressMeasurement.patient_id == patient_id,
                ProgressMeasurement.measured_on >= window_start,
            )
            .order_by(ProgressMeasurement.measured_on.asc())
        )
        rows = list((await self.db.execute(stmt)).scalars().all())

        points = [self._to_trend_point(r) for r in rows]

        weight_rows = [r for r in rows if r.weight_kg is not None]
        first_w = weight_rows[0].weight_kg if weight_rows else None
        last_w  = weight_rows[-1].weight_kg if weight_rows else None
        delta_w = (last_w - first_w) if (first_w is not None and last_w is not None) else None
        delta_pct = (
            float(delta_w) / float(first_w) * 100.0
            if delta_w is not None and first_w not in (None, 0)
            else None
        )

        attended, scheduled, adherence_pct = await self._adherence(
            patient_id, window_start, today
        )

        goal = await self.get_active_goal(patient_id)
        goal_progress_pct = (
            self._goal_progress(goal, last_w, rows) if goal else None
        )

        return {
            "patient_id":   patient_id,
            "window_start": window_start,
            "window_end":   today,
            "points":       points,
            "summary": {
                "first_weight_kg": first_w,
                "last_weight_kg":  last_w,
                "weight_delta_kg": delta_w,
                "weight_delta_pct": round(delta_pct, 1) if delta_pct is not None else None,
                "sessions_attended":  attended,
                "sessions_scheduled": scheduled,
                "adherence_pct":      adherence_pct,
                "goal_progress_pct":  goal_progress_pct,
            },
            "active_goal": goal,
        }

    # ── Detection (pure) ──────────────────────────────────────────────────

    def detect_alerts(
        self,
        *,
        measurements: list[ProgressMeasurement],
        sessions_attended:  int,
        sessions_scheduled: int,
        active_goal: Optional[MeasurementGoal],
        today: Optional[date] = None,
    ) -> list[DetectedAlert]:
        """Return alert candidates for the inputs. No DB writes.

        ``measurements`` must be in ascending ``measured_on`` order.
        """
        today = today or date.today()
        out: list[DetectedAlert] = []

        weight_series = [m for m in measurements if m.weight_kg is not None]

        # ── Plateau ────────────────────────────────────────────────────────
        # No measurable weight change over PLATEAU_WINDOW_DAYS, with at
        # least two weight readings inside the window.
        plateau_window_start = today - timedelta(days=PLATEAU_WINDOW_DAYS)
        window_weights = [m for m in weight_series
                          if m.measured_on >= plateau_window_start]
        if len(window_weights) >= 2:
            w_min = min(m.weight_kg for m in window_weights)
            w_max = max(m.weight_kg for m in window_weights)
            spread = w_max - w_min
            if spread < PLATEAU_WEIGHT_DELTA_KG_ABS:
                out.append(DetectedAlert(
                    alert_type   = ProgressAlertType.PLATEAU,
                    window_start = plateau_window_start,
                    window_end   = today,
                    detail = {
                        "weight_delta_kg": float(spread),
                        "days":            PLATEAU_WINDOW_DAYS,
                        "readings":        len(window_weights),
                    },
                    goal_id = active_goal.id if active_goal else None,
                ))

        # ── No change across N sessions ───────────────────────────────────
        # Distinct from plateau because it's session-count based, not
        # calendar based. Captures the case where a clinic books quickly
        # but sees zero shift session-on-session.
        if len(weight_series) >= NO_CHANGE_MIN_SESSIONS:
            tail = weight_series[-NO_CHANGE_MIN_SESSIONS:]
            spread = max(m.weight_kg for m in tail) - min(m.weight_kg for m in tail)
            if spread < NO_CHANGE_WEIGHT_DELTA_KG:
                out.append(DetectedAlert(
                    alert_type   = ProgressAlertType.NO_CHANGE,
                    window_start = tail[0].measured_on,
                    window_end   = tail[-1].measured_on,
                    detail = {
                        "sessions":         NO_CHANGE_MIN_SESSIONS,
                        "weight_delta_kg":  float(spread),
                    },
                    goal_id = active_goal.id if active_goal else None,
                ))

        # ── Rapid loss (safety) ───────────────────────────────────────────
        # Unsafe rate of loss — clinical concern, escalate to doctor.
        if len(weight_series) >= 2:
            first, last = weight_series[0], weight_series[-1]
            days = (last.measured_on - first.measured_on).days
            if days >= 7:
                loss = first.weight_kg - last.weight_kg   # positive = loss
                if loss > 0:
                    kg_per_week = (loss * Decimal(7)) / Decimal(days)
                    if kg_per_week > RAPID_LOSS_KG_PER_WEEK_MAX:
                        out.append(DetectedAlert(
                            alert_type   = ProgressAlertType.RAPID_LOSS,
                            window_start = first.measured_on,
                            window_end   = last.measured_on,
                            detail = {
                                "kg_per_week":  float(kg_per_week),
                                "total_kg":     float(loss),
                                "days":         days,
                            },
                            goal_id = active_goal.id if active_goal else None,
                        ))

        # ── Adherence ─────────────────────────────────────────────────────
        if sessions_scheduled > 0:
            pct = (sessions_attended / sessions_scheduled) * 100.0
            if pct < ADHERENCE_THRESHOLD_PCT:
                out.append(DetectedAlert(
                    alert_type   = ProgressAlertType.ADHERENCE_LOW,
                    window_start = today - timedelta(days=ADHERENCE_WINDOW_DAYS),
                    window_end   = today,
                    detail = {
                        "attended":  sessions_attended,
                        "scheduled": sessions_scheduled,
                        "percent":   round(pct, 1),
                    },
                    goal_id = active_goal.id if active_goal else None,
                ))

        # ── Goal achieved ──────────────────────────────────────────────────
        if active_goal and weight_series:
            progress_pct = self._goal_progress(
                active_goal,
                weight_series[-1].weight_kg,
                measurements,
            )
            if progress_pct is not None and progress_pct >= 100.0:
                out.append(DetectedAlert(
                    alert_type   = ProgressAlertType.GOAL_ACHIEVED,
                    window_start = active_goal.start_date,
                    window_end   = today,
                    detail = {
                        "progress_pct": progress_pct,
                        "target":       dict(active_goal.target_jsonb or {}),
                    },
                    goal_id = active_goal.id,
                ))

        return out

    # ── Alert persistence + dispatch ───────────────────────────────────────

    async def persist_alerts(
        self,
        *,
        patient_id: UUID,
        branch_id:  UUID,
        candidates: list[DetectedAlert],
    ) -> list[ProgressAlert]:
        """Upsert candidates as OPEN alerts. Returns the rows newly created
        (existing ones are not re-published)."""
        newly_created: list[ProgressAlert] = []
        for c in candidates:
            row = ProgressAlert(
                patient_id   = patient_id,
                branch_id    = branch_id,
                goal_id      = c.goal_id,
                alert_type   = c.alert_type,
                status       = ProgressAlertStatus.OPEN,
                window_start_date = c.window_start,
                window_end_date   = c.window_end,
                detail_jsonb = c.detail,
            )
            self.db.add(row)
            try:
                await self.db.flush()
                newly_created.append(row)
            except IntegrityError:
                # Duplicate via unique constraint — already raised.
                await self.db.rollback()
                continue

        # Publish a domain event for each newly created alert. Caller
        # commits as part of its unit of work.
        for row in newly_created:
            await publish_event(
                self.db,
                EventName.PROGRESS_ALERT_RAISED,
                branch_id   = row.branch_id,
                entity_id   = row.id,
                entity_type = "ProgressAlert",
                payload = {
                    "alert_id":     str(row.id),
                    "patient_id":   str(row.patient_id),
                    "branch_id":    str(row.branch_id),
                    "alert_type":   row.alert_type.value,
                    "window_start": row.window_start_date.isoformat(),
                    "window_end":   row.window_end_date.isoformat(),
                    "detail":       row.detail_jsonb or {},
                },
            )
        return newly_created

    async def acknowledge_alert(
        self,
        alert_id: UUID,
        *,
        new_status: ProgressAlertStatus,
        user_id:    Optional[UUID] = None,
        reason:     Optional[str]  = None,
    ) -> ProgressAlert:
        row = await self.db.get(ProgressAlert, alert_id)
        if row is None:
            raise ProgressError("alert not found")
        if row.status != ProgressAlertStatus.OPEN:
            raise ProgressError(f"alert is already {row.status.value}")
        row.status           = new_status
        row.acknowledged_by  = user_id
        row.acknowledged_at  = datetime.now(timezone.utc)
        row.dismissed_reason = reason
        await self.db.flush()
        return row

    async def list_open_alerts_for_branch(
        self,
        branch_id: UUID,
        *,
        limit: int = 100,
    ) -> list[ProgressAlert]:
        stmt = (
            select(ProgressAlert)
            .where(
                ProgressAlert.branch_id == branch_id,
                ProgressAlert.status    == ProgressAlertStatus.OPEN,
            )
            .order_by(ProgressAlert.created_at.desc())
            .limit(limit)
        )
        return list((await self.db.execute(stmt)).scalars().all())

    # ── Internal helpers ──────────────────────────────────────────────────

    async def _find_for_day(
        self,
        patient_id: UUID,
        measured_on: date,
        source:     MeasurementSource,
    ) -> Optional[ProgressMeasurement]:
        stmt = select(ProgressMeasurement).where(
            ProgressMeasurement.patient_id  == patient_id,
            ProgressMeasurement.measured_on == measured_on,
            ProgressMeasurement.source      == source,
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def _snapshot_baseline(
        self,
        patient_id: UUID,
        keys: Iterable[str],
    ) -> dict[str, Any]:
        keys = list(keys)
        if not keys:
            return {}

        latest = (await self.db.execute(
            select(ProgressMeasurement)
            .where(ProgressMeasurement.patient_id == patient_id)
            .order_by(ProgressMeasurement.measured_on.desc())
            .limit(1)
        )).scalar_one_or_none()

        if latest is None:
            return {}

        baseline: dict[str, Any] = {}
        for k in keys:
            if k == "weight_kg" and latest.weight_kg is not None:
                baseline[k] = float(latest.weight_kg)
            elif k == "body_fat_pct" and latest.body_fat_pct is not None:
                baseline[k] = float(latest.body_fat_pct)
            elif k == "bmi":
                # Computed at read time; only useful as a baseline if
                # both weight + height are known.
                if latest.weight_kg and latest.height_cm:
                    h = float(latest.height_cm) / 100.0
                    if h > 0:
                        baseline[k] = round(float(latest.weight_kg) / (h * h), 2)
            else:
                v = (latest.measurements_jsonb or {}).get(k)
                if v is not None:
                    baseline[k] = v
        return baseline

    async def _adherence(
        self,
        patient_id: UUID,
        start: date,
        end:   date,
    ) -> tuple[int, int, Optional[float]]:
        stmt = select(Appointment).where(
            Appointment.patient_id == patient_id,
            func.date(Appointment.scheduled_at) >= start,
            func.date(Appointment.scheduled_at) <= end,
        )
        appts = list((await self.db.execute(stmt)).scalars().all())
        if not appts:
            return 0, 0, None
        scheduled = len(appts)
        attended  = sum(1 for a in appts if a.status == AppointmentStatus.COMPLETED)
        pct = round((attended / scheduled) * 100.0, 1)
        return attended, scheduled, pct

    def _to_trend_point(self, row: ProgressMeasurement) -> dict[str, Any]:
        bmi = None
        if row.weight_kg is not None and row.height_cm is not None:
            h = float(row.height_cm) / 100.0
            if h > 0:
                bmi = round(float(row.weight_kg) / (h * h), 2)
        return {
            "measured_on":        row.measured_on,
            "source":             row.source.value if hasattr(row.source, "value") else row.source,
            "weight_kg":          row.weight_kg,
            "bmi":                bmi,
            "body_fat_pct":       row.body_fat_pct,
            "measurements_jsonb": row.measurements_jsonb or {},
        }

    def _goal_progress(
        self,
        goal: MeasurementGoal,
        latest_weight: Optional[Decimal],
        all_measurements: list[ProgressMeasurement],
    ) -> Optional[float]:
        """Return percent achieved (0..100+) across the goal's tracked keys.

        For each key in ``target_jsonb``:
          baseline → target → current
          progress = (baseline - current) / (baseline - target)  if losing
                   = (current - baseline) / (target - baseline)  if gaining

        Averaged across keys. Returns None if no key has both a baseline
        and a current reading.
        """
        target   = goal.target_jsonb or {}
        baseline = goal.baseline_jsonb or {}
        if not target:
            return None

        latest_measurements = (
            all_measurements[-1].measurements_jsonb
            if all_measurements else {}
        ) or {}

        per_key_pcts: list[float] = []

        def _direction_pct(b: float, t: float, c: float) -> float:
            denom = t - b
            if denom == 0:
                return 100.0 if c == t else 0.0
            raw = ((c - b) / denom) * 100.0
            # Cap at 100 — exceeding the target is "achieved", not 130%.
            return max(0.0, min(raw, 100.0))

        for key, target_val in target.items():
            base_val = baseline.get(key)
            if base_val is None:
                continue
            if key == "weight_kg":
                current = float(latest_weight) if latest_weight is not None else None
            elif key == "bmi":
                # Computed; skip if not derivable.
                current = None
            elif key == "body_fat_pct":
                current = None
                # Walk backwards through measurements for the most recent
                # non-null body_fat_pct.
                for m in reversed(all_measurements):
                    if m.body_fat_pct is not None:
                        current = float(m.body_fat_pct)
                        break
            else:
                v = latest_measurements.get(key)
                current = float(v) if v is not None else None

            if current is None:
                continue
            per_key_pcts.append(_direction_pct(float(base_val), float(target_val), current))

        if not per_key_pcts:
            return None
        return round(sum(per_key_pcts) / len(per_key_pcts), 1)

    async def _post_capture_detect(self, row: ProgressMeasurement) -> None:
        """Opportunistic detection on capture.

        Cheap path — only checks alerts that could *plausibly* become true
        because of THIS row (goal achieved, plateau just broken). The
        full nightly sweep is the comprehensive path; this is for
        latency on the things a customer/staff member will see right
        away in the UI.
        """
        # Skip when this row has no weight signal — nothing to fast-detect.
        if row.weight_kg is None and not row.measurements_jsonb:
            return

        # Pull a small window for goal-progress detection only.
        window_start = row.measured_on - timedelta(days=PLATEAU_WINDOW_DAYS * 2)
        stmt = (
            select(ProgressMeasurement)
            .where(
                ProgressMeasurement.patient_id  == row.patient_id,
                ProgressMeasurement.measured_on >= window_start,
            )
            .order_by(ProgressMeasurement.measured_on.asc())
        )
        recent = list((await self.db.execute(stmt)).scalars().all())
        goal   = await self.get_active_goal(row.patient_id)

        # Limit detection to GOAL_ACHIEVED on this fast path; PLATEAU /
        # NO_CHANGE / ADHERENCE belong to the nightly sweep where we
        # have all the appointment context.
        candidates: list[DetectedAlert] = []
        if goal:
            full = self.detect_alerts(
                measurements      = recent,
                sessions_attended = 0,
                sessions_scheduled = 0,
                active_goal       = goal,
                today             = row.measured_on,
            )
            candidates = [c for c in full
                          if c.alert_type == ProgressAlertType.GOAL_ACHIEVED]

        if candidates:
            await self.persist_alerts(
                patient_id = row.patient_id,
                branch_id  = row.branch_id,
                candidates = candidates,
            )
