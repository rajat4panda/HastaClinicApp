"""
Recommendation engine — orchestration service (S15-03).

The service does six things:

1. ``eligible_patients_for_branch``  — apply the per-branch eligibility
                                       gate (strict by default, configurable)
2. ``build_patient_context``         — fetch everything the scorers need
3. ``recompute_for_patient``         — run rule + CF scorers, blend, persist
4. ``snooze`` / ``dismiss``          — staff-driven lifecycle transitions
5. ``handle_invoice_finalized``      — conversion-tracking pathway
6. ``list_for_patient`` / ``branch_summary`` / ``conversion_report`` — reads

Why orchestration is separate from scoring
------------------------------------------
The scorers in ``recommendation_rules.py`` and ``recommendation_cf.py``
are pure — they don't know what an OPEN row looks like, don't speak
to the DB, can't enforce idempotency. This module is where the
"pure outputs become persisted side-effects" happens. The split keeps
the scorers unit-testable in isolation.

Why one row per (patient, type, item)
-------------------------------------
The composite unique on ``recommendations`` is the engine's
idempotency contract. Re-running the daily sweep on a patient updates
existing rows in place (score, reason, factors) rather than spamming
duplicates. The same rec resurfaces in the UI; the score may move
slightly day to day; the interaction history stays intact.

Why we keep CONVERTED rows around forever
-----------------------------------------
They're the conversion-tracking dataset. The Reports page reads them
to compute "of NEXT_PACKAGE recs from June, 23% converted within 30
days." Deleting CONVERTED rows would destroy the only feedback signal
the engine has — every rec is the question, every conversion is the
answer.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.appointment import Appointment, AppointmentStatus
from app.db.models.branch import Branch
from app.db.models.invoice import Invoice, InvoiceItem
from app.db.models.package import (
    Package, PackageStatus, PatientPackage,
)
from app.db.models.patient import Patient
from app.db.models.progress import (
    MeasurementGoal, MeasurementGoalStatus,
    ProgressAlert, ProgressAlertStatus, ProgressMeasurement,
)
from app.db.models.recommendation import (
    CfItemSimilarity,
    Recommendation,
    RecommendationConfidence,
    RecommendationInteraction,
    RecommendationInteractionKind,
    RecommendationSource,
    RecommendationStatus,
    RecommendationType,
)
from app.db.models.service import Service, ServiceCategory
from app.events import EventName, publish_event   # S15 — RECOMMENDATION_GENERATED
from app.services.recommendation_cf import (
    CfCandidate,
    CfPair,
    blend_rule_and_cf,
    reason_for_cf_candidate,
)
from app.services.recommendation_cf import score_for_patient as cf_score
from app.services.recommendation_cf import score_for_patient_blended       # S15.9
from app.services.recommendation_rules import (
    AppointmentSummary,
    GoalAchievedContext,
    PackageContext,
    PatientContext,
    ProgressAlertContext,
    ScoredRec,
    ServiceRef,
    confidence_for,
)
from app.services.recommendation_rules import score_for_patient as rule_score


logger = logging.getLogger(__name__)


# ─── Domain exceptions ─────────────────────────────────────────────────────


class RecommendationError(Exception):
    """Domain-level exception that endpoints map to 4xx."""


class PatientIneligibleError(RecommendationError):
    """The patient does not meet the branch's eligibility threshold."""


class RecNotFoundError(RecommendationError):
    """The recommendation does not exist or is on a different branch."""


# ─── Service ───────────────────────────────────────────────────────────────


class RecommendationService:
    """Orchestration entry point. Stateless — instantiate per-request."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── Eligibility gate ──────────────────────────────────────────────────

    async def is_patient_eligible(
        self,
        patient_id: UUID,
        branch: Optional[Branch] = None,
    ) -> tuple[bool, str | None]:
        """Return (eligible, reason). When False, ``reason`` explains why.

        Eligibility config lives on the branch row:
          * ``rec_min_completed_appointments`` (default 5)
          * ``rec_require_progress_measurement`` (default True)
        """
        if branch is None:
            patient = await self.db.get(Patient, patient_id)
            if patient is None:
                return (False, "patient not found")
            branch = await self.db.get(Branch, patient.branch_id)
            if branch is None:
                return (False, "branch not found")

        # Completed-appointment count
        count_q = select(func.count(Appointment.id)).where(
            Appointment.patient_id == patient_id,
            Appointment.status     == AppointmentStatus.COMPLETED,
        )
        completed_count = int((await self.db.execute(count_q)).scalar_one())
        min_required = getattr(branch, "rec_min_completed_appointments", 5)
        if completed_count < min_required:
            return (False,
                    f"requires {min_required} completed appointments "
                    f"(patient has {completed_count})")

        # Progress measurement gate
        require_progress = getattr(branch, "rec_require_progress_measurement", True)
        if require_progress:
            has_measurement_q = select(func.count(ProgressMeasurement.id)).where(
                ProgressMeasurement.patient_id == patient_id,
            )
            mcount = int((await self.db.execute(has_measurement_q)).scalar_one())
            if mcount < 1:
                return (False, "requires at least one progress measurement")

        return (True, None)

    async def eligible_patients_for_branch(
        self,
        branch_id: UUID,
        *,
        limit: Optional[int] = None,
    ) -> list[UUID]:
        """Walk the branch's patients and return the ids that pass the gate.

        Used by the daily sweep. Limit lets QA / dev runs cap the count.
        """
        branch = await self.db.get(Branch, branch_id)
        if branch is None:
            return []

        min_required = getattr(branch, "rec_min_completed_appointments", 5)
        require_progress = getattr(branch, "rec_require_progress_measurement", True)

        # One-shot query that joins appointment counts (and, if required,
        # progress measurement counts) and returns the patients that pass.
        completed_count_subq = (
            select(
                Appointment.patient_id.label("pid"),
                func.count(Appointment.id).label("appt_count"),
            )
            .where(Appointment.status == AppointmentStatus.COMPLETED)
            .group_by(Appointment.patient_id)
            .subquery()
        )

        q = (
            select(Patient.id)
            .join(completed_count_subq, completed_count_subq.c.pid == Patient.id)
            .where(
                Patient.branch_id == branch_id,
                completed_count_subq.c.appt_count >= min_required,
            )
        )

        if require_progress:
            measurement_count_subq = (
                select(
                    ProgressMeasurement.patient_id.label("pid"),
                    func.count(ProgressMeasurement.id).label("m_count"),
                )
                .group_by(ProgressMeasurement.patient_id)
                .subquery()
            )
            q = q.join(measurement_count_subq, measurement_count_subq.c.pid == Patient.id).where(
                measurement_count_subq.c.m_count >= 1
            )

        if limit:
            q = q.limit(limit)

        rows = (await self.db.execute(q)).all()
        return [r[0] for r in rows]

    # ── Context builder ──────────────────────────────────────────────────

    async def build_patient_context(
        self,
        patient_id: UUID,
        *,
        now: Optional[datetime] = None,
    ) -> Optional[PatientContext]:
        """Fetch everything the scorers need. Returns None if patient gone."""
        now = now or datetime.now(timezone.utc)

        patient = await self.db.get(Patient, patient_id)
        if patient is None:
            return None

        # ── Completed appointments + their service + category ─────────────
        appts_q = (
            select(
                Appointment.id,
                Appointment.service_id,
                Appointment.completed_at,
                Service.id.label("svc_id"),
                Service.name.label("svc_name"),
                Service.category_id.label("cat_id"),
                ServiceCategory.name.label("cat_name"),
            )
            .outerjoin(Service, Service.id == Appointment.service_id)
            .outerjoin(ServiceCategory, ServiceCategory.id == Service.category_id)
            .where(
                Appointment.patient_id == patient_id,
                Appointment.status     == AppointmentStatus.COMPLETED,
            )
            .order_by(Appointment.completed_at.desc())
        )
        appt_rows = (await self.db.execute(appts_q)).all()
        completed_appointments: list[AppointmentSummary] = []
        for r in appt_rows:
            completed_appointments.append(AppointmentSummary(
                appointment_id        = r.id,
                service_id            = r.svc_id,
                service_code          = None,    # Service model has no service_code; we use name
                service_category_id   = r.cat_id,
                service_category_name = r.cat_name,
                completed_at          = r.completed_at or r[0],  # fall back if completed_at missing
            ))

        last_appt = completed_appointments[0].completed_at if completed_appointments else None
        days_since_last = (now - last_appt).days if last_appt else None

        # ── Packages ────────────────────────────────────────────────────
        pkgs_q = (
            select(
                PatientPackage.id,
                PatientPackage.package_id,
                PatientPackage.sessions_total,
                PatientPackage.sessions_used,
                PatientPackage.status,
                PatientPackage.created_at,
                Package.name.label("pkg_name"),
            )
            .join(Package, Package.id == PatientPackage.package_id)
            .where(PatientPackage.patient_id == patient_id)
        )
        pkg_rows = (await self.db.execute(pkgs_q)).all()
        packages: list[PackageContext] = []
        for r in pkg_rows:
            status_val = r.status.value if hasattr(r.status, "value") else str(r.status)
            # PatientPackage has no explicit completed_at; approximate via
            # updated_at when status == COMPLETED. Good enough for the
            # "recently completed" rule's 21-day window.
            completed_at = None
            if status_val == "COMPLETED":
                completed_at = r.created_at + timedelta(days=1) if r.created_at else None
                # If we can get a better signal from the rec query, do it.
                try:
                    pp = await self.db.get(PatientPackage, r.id)
                    if pp and pp.updated_at:
                        completed_at = pp.updated_at
                except Exception:    # noqa: BLE001
                    pass
            packages.append(PackageContext(
                patient_package_id = r.id,
                package_id         = r.package_id,
                package_name       = r.pkg_name,
                sessions_total     = r.sessions_total,
                sessions_used      = r.sessions_used,
                status             = status_val,
                started_at         = r.created_at,
                completed_at       = completed_at,
            ))

        # ── Progress alerts ─────────────────────────────────────────────
        alerts_q = select(ProgressAlert).where(
            ProgressAlert.patient_id == patient_id,
            ProgressAlert.status == ProgressAlertStatus.OPEN,
        )
        alert_rows = list((await self.db.execute(alerts_q)).scalars().all())
        open_alerts = [
            ProgressAlertContext(
                alert_id   = a.id,
                alert_type = a.alert_type.value if hasattr(a.alert_type, "value") else str(a.alert_type),
                created_at = a.created_at,
            )
            for a in alert_rows
        ]

        # ── Recent goal achievements ─────────────────────────────────────
        goal_window_start = now - timedelta(days=21)
        goals_q = select(MeasurementGoal).where(
            MeasurementGoal.patient_id == patient_id,
            MeasurementGoal.status == MeasurementGoalStatus.ACHIEVED,
            MeasurementGoal.closed_at >= goal_window_start,
        )
        goal_rows = list((await self.db.execute(goals_q)).scalars().all())
        recent_goals_achieved = [
            GoalAchievedContext(
                goal_id     = g.id,
                closed_at   = g.closed_at,
                description = g.description,
            )
            for g in goal_rows if g.closed_at is not None
        ]

        # ── Any progress measurement at all? ────────────────────────────
        has_measurement_q = select(func.count(ProgressMeasurement.id)).where(
            ProgressMeasurement.patient_id == patient_id,
        )
        has_any_progress = int((await self.db.execute(has_measurement_q)).scalar_one()) > 0

        # ── Catalogue snapshot ──────────────────────────────────────────
        services_q = (
            select(
                Service.id, Service.name,
                Service.category_id,
                ServiceCategory.name.label("cat_name"),
            )
            .outerjoin(ServiceCategory, ServiceCategory.id == Service.category_id)
            .where(
                Service.branch_id == patient.branch_id,
                Service.is_active.is_(True),
            )
        )
        svc_rows = (await self.db.execute(services_q)).all()
        available_services = [
            ServiceRef(
                service_id    = r.id,
                name          = r.name,
                category_id   = r.category_id,
                category_name = r.cat_name,
            )
            for r in svc_rows
        ]

        return PatientContext(
            patient_id                  = patient.id,
            branch_id                   = patient.branch_id,
            full_name                   = patient.full_name,
            dob                         = patient.dob,
            completed_appointments      = completed_appointments,
            last_appointment_at         = last_appt,
            days_since_last_appointment = days_since_last,
            open_alerts                 = open_alerts,
            recent_goals_achieved       = recent_goals_achieved,
            has_any_progress_measurement = has_any_progress,
            packages                    = packages,
            available_services          = available_services,
            now                         = now,
        )

    # ── CF pairs fetch ───────────────────────────────────────────────────

    async def fetch_cf_pairs_for_context(
        self, ctx: PatientContext, *, top_k: int = 20,
    ) -> list[CfPair]:
        """Pull pre-computed similarity rows for the patient's consumed items.

        We fetch only the top-K per consumed item to keep the working set
        small — the scorer combines them into final candidates.
        """
        consumed_service_ids = {
            a.service_id for a in ctx.completed_appointments if a.service_id is not None
        }
        if not consumed_service_ids:
            return []

        q = (
            select(CfItemSimilarity)
            .where(
                CfItemSimilarity.branch_id == ctx.branch_id,
                CfItemSimilarity.item_a_id.in_(consumed_service_ids),
                CfItemSimilarity.item_a_kind == "service",            # S15.9
            )
            .order_by(
                CfItemSimilarity.item_a_id,
                CfItemSimilarity.similarity.desc(),
            )
        )
        rows = list((await self.db.execute(q)).scalars().all())

        # Apply top-K filter per item_a_id
        per_a: dict[UUID, list[CfItemSimilarity]] = {}
        for r in rows:
            arr = per_a.setdefault(r.item_a_id, [])
            if len(arr) < top_k:
                arr.append(r)

        out: list[CfPair] = []
        for arr in per_a.values():
            for r in arr:
                out.append(CfPair(
                    item_a_id   = r.item_a_id,
                    item_a_kind = r.item_a_kind,
                    item_b_id   = r.item_b_id,
                    item_b_kind = r.item_b_kind,
                    similarity  = r.similarity,
                ))
        return out

    async def fetch_cf_category_pairs_for_context(
        self, ctx: PatientContext, *, top_k: int = 20,
    ) -> list[CfPair]:
        """S15.9 — Pull category-layer similarity rows for the patient's
        consumed categories. Mirrors fetch_cf_pairs_for_context but
        keyed by category_id and filtered to ``item_a_kind='category'``.
        """
        consumed_category_ids = {
            a.service_category_id for a in ctx.completed_appointments
            if a.service_category_id is not None
        }
        if not consumed_category_ids:
            return []

        q = (
            select(CfItemSimilarity)
            .where(
                CfItemSimilarity.branch_id == ctx.branch_id,
                CfItemSimilarity.item_a_id.in_(consumed_category_ids),
                CfItemSimilarity.item_a_kind == "category",
            )
            .order_by(
                CfItemSimilarity.item_a_id,
                CfItemSimilarity.similarity.desc(),
            )
        )
        rows = list((await self.db.execute(q)).scalars().all())

        # Apply top-K filter per item_a_id (each consumed category gets
        # at most top_k neighbours).
        per_a: dict[UUID, list[CfItemSimilarity]] = {}
        for r in rows:
            arr = per_a.setdefault(r.item_a_id, [])
            if len(arr) < top_k:
                arr.append(r)

        out: list[CfPair] = []
        for arr in per_a.values():
            for r in arr:
                out.append(CfPair(
                    item_a_id   = r.item_a_id,
                    item_a_kind = r.item_a_kind,
                    item_b_id   = r.item_b_id,
                    item_b_kind = r.item_b_kind,
                    similarity  = r.similarity,
                ))
        return out

    # ── Recompute for one patient ────────────────────────────────────────

    async def recompute_for_patient(
        self,
        patient_id: UUID,
        *,
        force: bool = False,
        now: Optional[datetime] = None,
    ) -> list[Recommendation]:
        """Run scorers + persist. The most important method in this module.

        Returns the list of OPEN recommendations after the pass.
        """
        now = now or datetime.now(timezone.utc)

        # Eligibility gate first — strict by default. ``force`` bypasses
        # so a Branch Manager can recompute for any patient via the UI
        # (the UI surfaces the eligibility reason if they want to enable).
        if not force:
            eligible, reason = await self.is_patient_eligible(patient_id)
            if not eligible:
                raise PatientIneligibleError(reason or "ineligible")

        ctx = await self.build_patient_context(patient_id, now=now)
        if ctx is None:
            raise RecommendationError("patient not found")

        # ── Run both scorers ────────────────────────────────────────────
        rule_recs = rule_score(ctx)

        # CF candidates: convert into ScoredRec by joining against the
        # service catalogue for the name (the reason needs it). Skip when
        # we have no similarity data yet — the matrix may be uninitialised
        # on a new clinic.
        # S15.9 — Use the blended scorer to combine service+category signals.
        cf_pairs            = await self.fetch_cf_pairs_for_context(ctx)
        cf_category_pairs   = await self.fetch_cf_category_pairs_for_context(ctx)
        cf_candidates: list[CfCandidate] = []
        if cf_pairs or cf_category_pairs:
            consumed_items = [
                (a.service_id, "service")
                for a in ctx.completed_appointments if a.service_id is not None
            ]
            consumed_categories = list({
                a.service_category_id for a in ctx.completed_appointments
                if a.service_category_id is not None
            })
            # Build candidate_category_by_service from the catalogue.
            # Skips services without a category_id — they can still be
            # scored via the service layer.
            candidate_category_by_service: dict[UUID, UUID] = {
                s.service_id: s.category_id
                for s in ctx.available_services
                if s.category_id is not None
            }
            cf_candidates = score_for_patient_blended(
                consumed_items                = consumed_items,
                consumed_categories           = consumed_categories,
                service_pairs                 = cf_pairs,
                category_pairs                = cf_category_pairs,
                candidate_category_by_service = candidate_category_by_service,
                exclude                       = {p.package_id for p in ctx.packages
                                                 if p.status == "ACTIVE"},
                top_k                         = 10,
            )

        # Map service_id → ServiceRef for naming CF candidates
        services_by_id = {s.service_id: s for s in ctx.available_services}

        # Build ScoredRec entries for CF candidates with COMPLEMENTARY_SERVICE
        consumed_category_names = list({
            a.service_category_name for a in ctx.completed_appointments
            if a.service_category_name
        })
        cf_as_scored: list[ScoredRec] = []
        for c in cf_candidates:
            svc = services_by_id.get(c.item_id)
            if svc is None:
                continue  # candidate not in the catalogue any more — skip
            cf_as_scored.append(ScoredRec(
                recommendation_type = "COMPLEMENTARY_SERVICE",
                item_id             = c.item_id,
                item_kind           = c.item_kind,
                score               = c.score,
                reason              = reason_for_cf_candidate(svc.name, consumed_category_names),
                factors             = c.factors,
                ttl_days            = 30,
            ))

        # ── Blend rule + CF outputs ─────────────────────────────────────
        # Index everything by (type, item_id) and pick the max score.
        merged: dict[tuple[str, Optional[UUID]], ScoredRec] = {}
        for r in rule_recs:
            key = (r.recommendation_type, r.item_id)
            if key not in merged or r.score > merged[key].score:
                merged[key] = r

        for r in cf_as_scored:
            key = (r.recommendation_type, r.item_id)
            if key in merged:
                # If a rule already produced this exact (type, item), blend
                # the scores so a CF signal can boost a rule-emitted rec.
                blended = blend_rule_and_cf(merged[key].score, r.score)
                if blended != merged[key].score:
                    merged[key] = ScoredRec(
                        recommendation_type = merged[key].recommendation_type,
                        item_id             = merged[key].item_id,
                        item_kind           = merged[key].item_kind,
                        score               = blended,
                        reason              = merged[key].reason,
                        factors             = {**merged[key].factors, **r.factors, "blended": True},
                        ttl_days            = merged[key].ttl_days,
                    )
            else:
                merged[key] = r

        # ── Persist (upsert per (patient, type, item)) ──────────────────
        out: list[Recommendation] = []
        for (rec_type, item_id), scored in merged.items():
            source = self._source_of(scored, has_rule=any(
                (r.recommendation_type == rec_type and r.item_id == item_id)
                for r in rule_recs
            ), has_cf=any(
                (r.recommendation_type == rec_type and r.item_id == item_id)
                for r in cf_as_scored
            ))
            rec = await self._upsert_recommendation(
                patient_id  = ctx.patient_id,
                branch_id   = ctx.branch_id,
                rec_type    = rec_type,
                item_id     = scored.item_id,
                item_kind   = scored.item_kind,
                score       = scored.score,
                reason      = scored.reason,
                factors     = scored.factors,
                source      = source,
                ttl_days    = scored.ttl_days,
                now         = now,
            )
            out.append(rec)

        # ── Re-fetch OPEN recs for the response ─────────────────────────
        open_q = (
            select(Recommendation)
            .where(
                Recommendation.patient_id == ctx.patient_id,
                Recommendation.status.in_([RecommendationStatus.OPEN, RecommendationStatus.SNOOZED]),
            )
            .order_by(Recommendation.score.desc())
        )
        return list((await self.db.execute(open_q)).scalars().all())

    def _source_of(self, scored: ScoredRec, *, has_rule: bool, has_cf: bool) -> str:
        if has_rule and has_cf:
            return RecommendationSource.HYBRID.value
        if has_cf:
            return RecommendationSource.CF.value
        return RecommendationSource.RULE.value

    async def _upsert_recommendation(
        self,
        *,
        patient_id: UUID,
        branch_id:  UUID,
        rec_type:   str,
        item_id:    Optional[UUID],
        item_kind:  Optional[str],
        score:      Decimal,
        reason:     str,
        factors:    dict[str, Any],
        source:     str,
        ttl_days:   int,
        now:        datetime,
    ) -> Recommendation:
        """Idempotent insert/update on (patient_id, recommendation_type, item_id).

        Re-running the engine updates score/reason/factors in place.
        Dismissed and converted rows are NOT reset — once dismissed, a rec
        stays dismissed even if the engine would otherwise produce it again.
        """
        existing_q = select(Recommendation).where(
            Recommendation.patient_id          == patient_id,
            Recommendation.recommendation_type == RecommendationType(rec_type),
            Recommendation.item_id.is_(None) if item_id is None else (Recommendation.item_id == item_id),
        )
        existing = (await self.db.execute(existing_q)).scalar_one_or_none()
        confidence = confidence_for(score)

        if existing is not None:
            # Sticky terminal states — never overwrite.
            if existing.status in (RecommendationStatus.DISMISSED,
                                    RecommendationStatus.CONVERTED):
                return existing
            existing.score         = score
            existing.reason        = reason
            existing.factors_jsonb = factors
            existing.source        = RecommendationSource(source)
            existing.confidence    = RecommendationConfidence(confidence)
            existing.expires_at    = now + timedelta(days=ttl_days)
            existing.updated_at    = now
            # If it was EXPIRED and the engine still wants to surface it,
            # reopen it. SNOOZED rows stay SNOOZED — that's a staff choice.
            if existing.status == RecommendationStatus.EXPIRED:
                existing.status = RecommendationStatus.OPEN
            await self.db.flush()
            return existing

        rec = Recommendation(
            patient_id          = patient_id,
            branch_id           = branch_id,
            recommendation_type = RecommendationType(rec_type),
            status              = RecommendationStatus.OPEN,
            source              = RecommendationSource(source),
            confidence          = RecommendationConfidence(confidence),
            item_id             = item_id,
            item_kind           = item_kind,
            score               = score,
            reason              = reason,
            factors_jsonb       = factors,
            generated_at        = now,
            expires_at          = now + timedelta(days=ttl_days),
        )
        self.db.add(rec)
        try:
            await self.db.flush()
        except IntegrityError:
            await self.db.rollback()
            existing = (await self.db.execute(existing_q)).scalar_one_or_none()
            if existing is None:
                raise RecommendationError("concurrent insert collision")
            return existing

        # Log the GENERATED interaction for audit
        interaction = RecommendationInteraction(
            recommendation_id = rec.id,
            kind              = RecommendationInteractionKind.GENERATED,
            actor_user_id     = None,
            detail_jsonb      = {"source": source, "score": str(score)},
            occurred_at       = now,
        )
        self.db.add(interaction)
        await self.db.flush()

        # S15 — Publish the domain event for NEW HIGH-confidence recs only.
        # No subscribers in v1 (in-app only per the sprint scope); the event
        # exists so a future S15.5 WhatsApp upsell handler can subscribe
        # without backend changes. Skipping LOW/MEDIUM publication keeps the
        # event bus quiet during the daily sweep.
        if confidence == RecommendationConfidence.HIGH.value:
            await publish_event(
                self.db,
                EventName.RECOMMENDATION_GENERATED,
                branch_id   = branch_id,
                entity_id   = rec.id,
                entity_type = "Recommendation",
                payload     = {
                    "recommendation_id":   str(rec.id),
                    "patient_id":          str(patient_id),
                    "branch_id":           str(branch_id),
                    "recommendation_type": rec_type,
                },
            )
        return rec

    # ── Lifecycle transitions ────────────────────────────────────────────

    async def snooze(
        self,
        rec_id:    UUID,
        *,
        days:      int = 14,
        actor_id:  Optional[UUID] = None,
        note:      Optional[str]  = None,
    ) -> Recommendation:
        rec = await self.db.get(Recommendation, rec_id)
        if rec is None:
            raise RecNotFoundError("recommendation not found")
        if rec.status not in (RecommendationStatus.OPEN, RecommendationStatus.SNOOZED):
            raise RecommendationError(
                f"cannot snooze a recommendation in status {rec.status.value}"
            )
        now = datetime.now(timezone.utc)
        rec.status        = RecommendationStatus.SNOOZED
        rec.snoozed_until = now + timedelta(days=days)
        rec.updated_at    = now

        self.db.add(RecommendationInteraction(
            recommendation_id = rec.id,
            kind              = RecommendationInteractionKind.SNOOZED,
            actor_user_id     = actor_id,
            note              = note,
            detail_jsonb      = {"days": days, "until": rec.snoozed_until.isoformat()},
            occurred_at       = now,
        ))
        await self.db.flush()
        return rec

    async def dismiss(
        self,
        rec_id:    UUID,
        *,
        reason:    str,
        actor_id:  Optional[UUID] = None,
    ) -> Recommendation:
        if not reason or len(reason.strip()) < 3:
            raise RecommendationError("dismiss requires a non-trivial reason")
        rec = await self.db.get(Recommendation, rec_id)
        if rec is None:
            raise RecNotFoundError("recommendation not found")
        if rec.status == RecommendationStatus.CONVERTED:
            raise RecommendationError("cannot dismiss a converted recommendation")
        now = datetime.now(timezone.utc)
        rec.status       = RecommendationStatus.DISMISSED
        rec.dismissed_at = now
        rec.updated_at   = now

        self.db.add(RecommendationInteraction(
            recommendation_id = rec.id,
            kind              = RecommendationInteractionKind.DISMISSED,
            actor_user_id     = actor_id,
            note              = reason.strip(),
            detail_jsonb      = {},
            occurred_at       = now,
        ))
        await self.db.flush()
        return rec

    async def mark_shown(self, rec_ids: list[UUID]) -> None:
        """Stamp ``shown_at`` on a batch of rec rows.

        Called when the UI displays the Recommendations tab. We log a
        SHOWN interaction only the first time — subsequent views don't
        re-log to keep the audit table from exploding.
        """
        if not rec_ids:
            return
        now = datetime.now(timezone.utc)
        q = select(Recommendation).where(
            Recommendation.id.in_(rec_ids),
            Recommendation.shown_at.is_(None),
        )
        first_views = list((await self.db.execute(q)).scalars().all())
        for rec in first_views:
            rec.shown_at = now
            self.db.add(RecommendationInteraction(
                recommendation_id = rec.id,
                kind              = RecommendationInteractionKind.SHOWN,
                actor_user_id     = None,
                detail_jsonb      = {},
                occurred_at       = now,
            ))
        if first_views:
            await self.db.flush()

    # ── Snooze resurfacer (Beat job calls this) ─────────────────────────

    async def resurface_due_snoozes(self) -> int:
        """Move SNOOZED → OPEN where snoozed_until has passed. Returns count."""
        now = datetime.now(timezone.utc)
        q = select(Recommendation).where(
            Recommendation.status == RecommendationStatus.SNOOZED,
            Recommendation.snoozed_until <= now,
        )
        due = list((await self.db.execute(q)).scalars().all())
        for rec in due:
            rec.status        = RecommendationStatus.OPEN
            rec.snoozed_until = None
            rec.updated_at    = now
            self.db.add(RecommendationInteraction(
                recommendation_id = rec.id,
                kind              = RecommendationInteractionKind.RESURFACED,
                actor_user_id     = None,
                detail_jsonb      = {},
                occurred_at       = now,
            ))
        if due:
            await self.db.flush()
        return len(due)

    async def expire_overdue(self) -> int:
        """OPEN/SNOOZED rows past ``expires_at`` → EXPIRED. Returns count."""
        now = datetime.now(timezone.utc)
        q = select(Recommendation).where(
            Recommendation.status.in_([RecommendationStatus.OPEN, RecommendationStatus.SNOOZED]),
            Recommendation.expires_at.is_not(None),
            Recommendation.expires_at <= now,
        )
        overdue = list((await self.db.execute(q)).scalars().all())
        for rec in overdue:
            rec.status     = RecommendationStatus.EXPIRED
            rec.updated_at = now
        if overdue:
            await self.db.flush()
        return len(overdue)

    # ── Conversion tracking ─────────────────────────────────────────────

    async def handle_invoice_finalized(self, invoice_id: UUID) -> int:
        """Match invoice lines against the patient's OPEN/SNOOZED recs.

        For each matching pair, stamp the rec CONVERTED with the source
        invoice_item_id. Returns the count of recs converted.

        Match logic:
          * If the line's service_id matches a rec's item_id, that's a
            COMPLEMENTARY_SERVICE / POST_TREATMENT_FOLLOWUP /
            PLATEAU_RESPONSE / REENGAGEMENT / GOAL_REACHED_UPSELL /
            BIRTHDAY_OFFER hit.
          * If the line ties back to a package via package_id (or via the
            package_item_id chain), that's a NEXT_PACKAGE hit.
        Multiple recs may convert from one invoice.
        """
        invoice = await self.db.get(Invoice, invoice_id)
        if invoice is None:
            return 0

        # Fetch the invoice's items + the patient's open/snoozed recs.
        items_q = select(InvoiceItem).where(InvoiceItem.invoice_id == invoice_id)
        items = list((await self.db.execute(items_q)).scalars().all())
        if not items:
            return 0

        # We need the service_id behind each invoice item. InvoiceItem
        # doesn't link directly to Service; instead it carries
        # ``service_code`` and ``description``. For matching by item_id we
        # use the appointment link (Appointment.service_id) for service
        # recs, and the package_id directly for package recs.
        line_service_ids: set[UUID] = set()
        line_package_ids: set[UUID] = set()
        line_item_id_by_thing: dict[tuple[str, UUID], int] = {}
        for it in items:
            if it.package_id:
                line_package_ids.add(it.package_id)
                line_item_id_by_thing[("package", it.package_id)] = it.id
            if it.appointment_id:
                appt = await self.db.get(Appointment, it.appointment_id)
                if appt and appt.service_id:
                    line_service_ids.add(appt.service_id)
                    line_item_id_by_thing[("service", appt.service_id)] = it.id

        if not line_service_ids and not line_package_ids:
            return 0

        recs_q = select(Recommendation).where(
            Recommendation.patient_id == invoice.patient_id,
            Recommendation.status.in_([RecommendationStatus.OPEN,
                                       RecommendationStatus.SNOOZED]),
        )
        recs = list((await self.db.execute(recs_q)).scalars().all())

        now = datetime.now(timezone.utc)
        converted_count = 0
        for rec in recs:
            if rec.item_id is None:
                continue
            target_kind = rec.item_kind or "service"
            if target_kind == "service" and rec.item_id in line_service_ids:
                line_item_id = line_item_id_by_thing.get(("service", rec.item_id))
            elif target_kind == "package" and rec.item_id in line_package_ids:
                line_item_id = line_item_id_by_thing.get(("package", rec.item_id))
            else:
                continue

            rec.status                    = RecommendationStatus.CONVERTED
            rec.converted_at              = now
            rec.converted_invoice_id      = invoice.id
            rec.converted_invoice_item_id = line_item_id
            rec.updated_at                = now

            self.db.add(RecommendationInteraction(
                recommendation_id = rec.id,
                kind              = RecommendationInteractionKind.CONVERTED,
                actor_user_id     = None,
                detail_jsonb      = {
                    "invoice_id":         str(invoice.id),
                    "invoice_item_id":    line_item_id,
                    "days_since_generated": (now - rec.generated_at).days,
                },
                occurred_at       = now,
            ))
            converted_count += 1

        if converted_count:
            await self.db.flush()
        return converted_count

    # ── Reads ────────────────────────────────────────────────────────────

    async def list_for_patient(
        self,
        patient_id: UUID,
        *,
        include_history: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Recommendation]:
        """Return recs for one patient. By default OPEN + SNOOZED only."""
        statuses = [RecommendationStatus.OPEN, RecommendationStatus.SNOOZED]
        if include_history:
            statuses.extend([
                RecommendationStatus.DISMISSED, RecommendationStatus.CONVERTED,
                RecommendationStatus.EXPIRED,
            ])
        q = (
            select(Recommendation)
            .where(
                Recommendation.patient_id == patient_id,
                Recommendation.status.in_(statuses),
            )
            .order_by(Recommendation.score.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self.db.execute(q)).scalars().all())

    async def branch_summary(self, branch_id: UUID) -> dict[str, Any]:
        """Dashboard widget payload — open / HIGH / converted in 30d + top 5."""
        now = datetime.now(timezone.utc)
        thirty_days_ago = now - timedelta(days=30)

        open_count_q = select(func.count(Recommendation.id)).where(
            Recommendation.branch_id == branch_id,
            Recommendation.status == RecommendationStatus.OPEN,
        )
        open_count = int((await self.db.execute(open_count_q)).scalar_one())

        high_q = select(func.count(Recommendation.id)).where(
            Recommendation.branch_id == branch_id,
            Recommendation.status == RecommendationStatus.OPEN,
            Recommendation.confidence == RecommendationConfidence.HIGH,
        )
        high_count = int((await self.db.execute(high_q)).scalar_one())

        converted_q = select(func.count(Recommendation.id)).where(
            Recommendation.branch_id == branch_id,
            Recommendation.status == RecommendationStatus.CONVERTED,
            Recommendation.converted_at >= thirty_days_ago,
        )
        converted_30d = int((await self.db.execute(converted_q)).scalar_one())

        # Conversion rate: of recs *generated* in the window, what fraction
        # are CONVERTED now? We use generated_at (not converted_at) so
        # late conversions still count toward their cohort's rate.
        gen_q = select(func.count(Recommendation.id)).where(
            Recommendation.branch_id == branch_id,
            Recommendation.generated_at >= thirty_days_ago,
        )
        gen_total = int((await self.db.execute(gen_q)).scalar_one())

        gen_converted_q = select(func.count(Recommendation.id)).where(
            Recommendation.branch_id == branch_id,
            Recommendation.generated_at >= thirty_days_ago,
            Recommendation.status == RecommendationStatus.CONVERTED,
        )
        gen_converted = int((await self.db.execute(gen_converted_q)).scalar_one())

        conv_rate: Optional[Decimal] = None
        if gen_total > 0:
            conv_rate = (Decimal(gen_converted) / Decimal(gen_total) * Decimal(100)).quantize(Decimal("0.01"))

        # Top 5 by score
        top_q = (
            select(Recommendation)
            .where(
                Recommendation.branch_id == branch_id,
                Recommendation.status == RecommendationStatus.OPEN,
            )
            .order_by(Recommendation.score.desc())
            .limit(5)
        )
        top_recs = list((await self.db.execute(top_q)).scalars().all())

        return {
            "branch_id":          branch_id,
            "open_count":         open_count,
            "high_conf_count":    high_count,
            "converted_30d":      converted_30d,
            "conversion_rate_30d": conv_rate,
            "top_recs":           top_recs,
        }

    async def conversion_report(
        self,
        branch_id: UUID,
        *,
        period_days: int = 90,
    ) -> dict[str, Any]:
        """Per-type conversion rates over the last N days."""
        now = datetime.now(timezone.utc)
        window_start = now - timedelta(days=period_days)

        q = (
            select(
                Recommendation.recommendation_type,
                func.count(Recommendation.id).label("generated"),
                func.sum(
                    func.case(
                        (Recommendation.status == RecommendationStatus.CONVERTED, 1),
                        else_=0,
                    )
                ).label("converted"),
                func.avg(
                    func.case(
                        (
                            Recommendation.status == RecommendationStatus.CONVERTED,
                            func.extract(
                                "epoch",
                                Recommendation.converted_at - Recommendation.generated_at,
                            ) / 86400.0,
                        ),
                        else_=None,
                    )
                ).label("avg_days"),
            )
            .where(
                Recommendation.branch_id == branch_id,
                Recommendation.generated_at >= window_start,
            )
            .group_by(Recommendation.recommendation_type)
        )
        rows = (await self.db.execute(q)).all()

        out_rows: list[dict[str, Any]] = []
        for rt, gen, conv, avg in rows:
            gen_int = int(gen or 0)
            conv_int = int(conv or 0)
            conv_rate = None
            if gen_int > 0:
                conv_rate = (Decimal(conv_int) / Decimal(gen_int) * Decimal(100)).quantize(Decimal("0.01"))
            avg_days = None
            if avg is not None:
                avg_days = Decimal(str(round(float(avg), 2)))
            rt_val = rt.value if hasattr(rt, "value") else str(rt)
            out_rows.append({
                "recommendation_type": rt_val,
                "generated_count":     gen_int,
                "converted_count":     conv_int,
                "conversion_rate":     conv_rate,
                "avg_days_to_convert": avg_days,
            })
        out_rows.sort(key=lambda r: r["generated_count"], reverse=True)
        return {
            "branch_id":   branch_id,
            "period_days": period_days,
            "rows":        out_rows,
        }
