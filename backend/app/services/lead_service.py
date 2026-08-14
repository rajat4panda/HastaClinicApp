"""
Lead service — S4.3.

Encapsulates the business rules around the lead lifecycle:

  - Stage transitions are explicit, validated, and produce activity log rows.
  - Owner assignment produces an activity row.
  - Conversion to Patient is transactional: a new patients row is created,
    the lead is marked WON with a back-pointer, and an activity row is
    appended — all in one commit.
  - Deduplication on phone within a branch: re-submitting the same lead
    returns the existing one instead of creating a copy.

What this service deliberately does NOT do
------------------------------------------
- It does not send WhatsApp / SMS notifications. That's a Celery task
  triggered by the API layer after the service returns. Keeping the
  service synchronous + side-effect-free makes it testable without
  mocking the comms client.
- It does not check permissions. The API layer handles role checks. The
  service trusts the user_id it's given.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.branch import Branch
from app.db.models.lead import (
    Lead,
    LeadActivity,
    LeadActivityType,
    LeadLostReason,
    LeadStage,
)
from app.db.models.patient import Patient
from app.db.models.user import User


# Stage-machine: which transitions are legal. Asymmetric on purpose.
# - You can always move forward.
# - You can move back from QUALIFIED → CONTACTED (mistake correction).
# - You CANNOT un-win or un-lose a lead. Mistakes there get a new lead
#   created via duplicate-merge instead.
ALLOWED_TRANSITIONS: dict[LeadStage, set[LeadStage]] = {
    LeadStage.NEW:       {LeadStage.CONTACTED, LeadStage.LOST},
    LeadStage.CONTACTED: {LeadStage.QUALIFIED, LeadStage.LOST, LeadStage.NEW},
    LeadStage.QUALIFIED: {LeadStage.CONSULTED, LeadStage.LOST, LeadStage.CONTACTED},
    LeadStage.CONSULTED: {LeadStage.WON, LeadStage.LOST, LeadStage.QUALIFIED},
    LeadStage.WON:       set(),
    LeadStage.LOST:      set(),
}


class LeadError(Exception):
    """Domain-level exception that endpoints map to 4xx."""


class LeadService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── CREATE ─────────────────────────────────────────────────────────────

    async def create_lead(
        self,
        *,
        full_name: str,
        phone: str,
        email: str | None = None,
        branch_id: UUID | None = None,
        source: str = "unknown",
        utm_source: str | None = None,
        utm_medium: str | None = None,
        utm_campaign: str | None = None,
        utm_term: str | None = None,
        utm_content: str | None = None,
        gclid: str | None = None,
        fbclid: str | None = None,
        fbp: str | None = None,
        fbc: str | None = None,
        referrer: str | None = None,
        landing_url: str | None = None,
        interested_service_ids: list[UUID] | None = None,
        notes: str | None = None,
        owner_id: UUID | None = None,
        source_callback_request_id: UUID | None = None,
        actor_user_id: UUID | None = None,
    ) -> tuple[Lead, bool]:
        """
        Create a Lead, deduplicating on (branch_id, phone).

        Returns (lead, created) where created=False means an existing
        lead was found and returned instead of creating a new one. This
        lets the API return 200 OK with a clear `was_duplicate` flag
        rather than 409 — the public intake should be permissive.

        Attribution policy on duplicate: we DO NOT overwrite the
        existing lead's attribution. First-touch wins. If a lead first
        arrived via "google_ad / campaign_brand" and later via "walk_in",
        we want the campaign credit to stay on the campaign. Last-touch
        attribution is calculable from the activity log if anyone wants
        it later.
        """
        existing = await self._find_by_phone(branch_id, phone)
        if existing is not None:
            return existing, False

        # Any non-null attribution-bearing field flips the marker. We
        # use this to cheaply distinguish "tracked" vs "direct" leads
        # without ORing nine columns at query time.
        has_attribution = any(v is not None for v in (
            utm_source, utm_medium, utm_campaign, utm_term, utm_content,
            gclid, fbclid, fbp, fbc, referrer, landing_url,
        ))

        lead = Lead(
            full_name = full_name,
            phone     = phone,
            email     = email,
            branch_id = branch_id,
            source    = source,
            utm_source   = utm_source,
            utm_medium   = utm_medium,
            utm_campaign = utm_campaign,
            utm_term     = utm_term,
            utm_content  = utm_content,
            gclid        = gclid,
            fbclid       = fbclid,
            fbp          = fbp,
            fbc          = fbc,
            referrer     = referrer,
            landing_url  = landing_url,
            attribution_captured_at = (
                datetime.now(timezone.utc) if has_attribution else None
            ),
            interested_service_ids = (
                ",".join(str(s) for s in interested_service_ids)
                if interested_service_ids else None
            ),
            notes    = notes,
            owner_id = owner_id,
            stage    = LeadStage.NEW,
            source_callback_request_id = source_callback_request_id,
        )
        self.db.add(lead)
        await self.db.flush()

        await self._record_activity(
            lead=lead,
            user_id=actor_user_id,
            activity_type=LeadActivityType.CREATED,
            channel=None,
            summary=f"Created from source={source}",
        )
        if owner_id is not None:
            await self._record_activity(
                lead=lead,
                user_id=actor_user_id,
                activity_type=LeadActivityType.ASSIGNED,
                channel=None,
                summary=f"Assigned to owner={owner_id} at creation",
            )

        await self._rescore(lead)        # S12-01

        # ── S17-A: auto-allocation ────────────────────────────────────────
        # Only when no explicit owner was given. Runs AFTER _rescore so
        # min_score criteria see the real score, and BEFORE the single
        # commit so lead + assignment + activity land atomically. The
        # engine swallows its own errors (returns None) — lead intake can
        # never fail because an allocation rule is misconfigured.
        if lead.owner_id is None:
            from app.services.allocation_service import AllocationService
            await AllocationService(self.db).auto_assign_lead(lead)

        await self.db.commit()
        await self.db.refresh(lead)
        return lead, True

    # ── UPDATE / ASSIGN ────────────────────────────────────────────────────

    async def update_lead(
        self,
        lead_id: UUID,
        *,
        actor_user_id: UUID | None,
        **fields: Any,
    ) -> Lead:
        lead = await self._get_or_404(lead_id)

        old_owner = lead.owner_id

        # Normalize a list[UUID] interested_service_ids back to CSV.
        if "interested_service_ids" in fields and fields["interested_service_ids"] is not None:
            fields["interested_service_ids"] = ",".join(
                str(s) for s in fields["interested_service_ids"]
            )

        for k, v in fields.items():
            if v is None:
                continue   # don't clobber existing fields with None
            setattr(lead, k, v)

        # Re-assignment is a recorded activity.
        if "owner_id" in fields and fields["owner_id"] != old_owner:
            await self._record_activity(
                lead=lead,
                user_id=actor_user_id,
                activity_type=LeadActivityType.ASSIGNED,
                channel=None,
                summary=f"Owner changed from {old_owner} to {fields['owner_id']}",
            )

        await self._rescore(lead)        # S12-01
        await self.db.commit()
        await self.db.refresh(lead)
        return lead

    # ── TRANSITION ────────────────────────────────────────────────────────

    async def transition_stage(
        self,
        lead_id: UUID,
        *,
        new_stage: LeadStage | str,
        actor_user_id: UUID | None,
        summary: str | None = None,
    ) -> Lead:
        if isinstance(new_stage, str):
            try:
                new_stage = LeadStage(new_stage)
            except ValueError as exc:
                raise LeadError(f"invalid stage {new_stage!r}") from exc

        lead = await self._get_or_404(lead_id)
        old_stage = lead.stage

        # Same-stage no-ops are tolerated (idempotent UI clicks).
        if old_stage == new_stage:
            return lead

        # Validate against the state machine.
        allowed = ALLOWED_TRANSITIONS[old_stage]
        if new_stage not in allowed:
            raise LeadError(
                f"transition {old_stage.value} → {new_stage.value} not allowed; "
                f"valid from here: {sorted(s.value for s in allowed) or '(terminal)'}"
            )

        # Special-case stages that need extra fields.
        if new_stage == LeadStage.WON:
            raise LeadError(
                "use POST /leads/{id}/convert to mark WON — it creates "
                "the patient record and sets the back-pointer atomically"
            )
        if new_stage == LeadStage.LOST:
            raise LeadError(
                "use POST /leads/{id}/lost to mark LOST — it captures the reason"
            )

        # Apply the stage change + timestamp.
        lead.stage = new_stage
        self._stamp_for_stage(lead, new_stage)

        await self._record_activity(
            lead=lead,
            user_id=actor_user_id,
            activity_type=LeadActivityType.STAGE_CHANGE,
            channel=None,
            summary=summary or f"{old_stage.value} → {new_stage.value}",
        )

        await self._rescore(lead)        # S12-01
        await self.db.commit()
        await self.db.refresh(lead)
        return lead

    # ── LOST ──────────────────────────────────────────────────────────────

    async def mark_lost(
        self,
        lead_id: UUID,
        *,
        reason: str | LeadLostReason,
        notes: str | None = None,
        actor_user_id: UUID | None,
    ) -> Lead:
        if isinstance(reason, str):
            try:
                reason = LeadLostReason(reason)
            except ValueError as exc:
                raise LeadError(f"invalid lost reason {reason!r}") from exc

        lead = await self._get_or_404(lead_id)
        if lead.stage == LeadStage.LOST:
            return lead
        if lead.stage == LeadStage.WON:
            raise LeadError("cannot mark WON lead as LOST — create a new lead")

        lead.stage      = LeadStage.LOST
        lead.lost_at    = datetime.now(timezone.utc)
        lead.lost_reason = reason
        lead.lost_notes  = notes

        await self._record_activity(
            lead=lead,
            user_id=actor_user_id,
            activity_type=LeadActivityType.LOST,
            channel=None,
            summary=f"LOST — {reason.value}" + (f": {notes}" if notes else ""),
        )

        await self._rescore(lead)        # S12-01 (will score to 0 per WON/LOST override)
        await self.db.commit()
        await self.db.refresh(lead)
        return lead

    # ── CONVERT TO PATIENT ────────────────────────────────────────────────

    async def convert_to_patient(
        self,
        lead_id: UUID,
        *,
        branch_id: UUID,
        actor_user_id: UUID | None,
        first_name: str | None = None,
        last_name:  str | None = None,
        dob: str | None = None,
        gender: str | None = None,
        address: str | None = None,
        medical_history: dict[str, Any] | None = None,
    ) -> tuple[Lead, Patient]:
        """
        Convert a Lead to a Patient. Single transaction:
        - Inserts a Patient row using the lead's contact + caller-supplied details.
        - Marks the Lead as WON, sets won_at and converted_patient_id.
        - Logs CONVERTED activity.

        If a Patient with the same (branch_id, phone) already exists, we
        do NOT create a duplicate — we link the existing one to the lead
        and still mark WON. This handles the case where a walk-in lead
        comes in and the patient was already registered manually.
        """
        from datetime import date as _date

        lead = await self._get_or_404(lead_id)
        if lead.stage == LeadStage.WON:
            raise LeadError("lead is already WON")

        # Allow LOST → WON path explicitly: rare but legitimate (customer
        # came back after we'd given up). We just don't enforce the
        # state machine here because conversion is special.

        # Names: lead full_name may be "Ramesh Iyer" — split at last space
        # if caller didn't override.
        if first_name is None or last_name is None:
            parts = (lead.full_name or "").rsplit(" ", 1)
            auto_first = parts[0] if parts else ""
            auto_last  = parts[1] if len(parts) > 1 else "(unknown)"
            first_name = first_name or auto_first or "(unknown)"
            last_name  = last_name  or auto_last

        # Date parsing.
        dob_value: _date | None = None
        if dob:
            try:
                dob_value = datetime.strptime(dob, "%Y-%m-%d").date()
            except ValueError as exc:
                raise LeadError("dob must be YYYY-MM-DD") from exc

        # Dedup: existing patient with same (branch, phone)?
        existing_patient = (await self.db.execute(
            select(Patient)
            .where(Patient.branch_id == branch_id)
            .where(Patient.phone == lead.phone)
        )).scalar_one_or_none()

        if existing_patient is not None:
            patient = existing_patient
        else:
            # HAC code from the DB function — same as the cutover importer.
            from sqlalchemy import text
            hac = (await self.db.execute(text("SELECT generate_hac_code()"))).scalar_one()

            patient = Patient(
                branch_id    = branch_id,
                hac_code     = hac,
                first_name   = first_name,
                last_name    = last_name,
                phone        = lead.phone,
                email        = lead.email,
                dob          = dob_value,
                gender       = (gender or "").upper() or None,
                address      = address,
                medical_history = medical_history or {
                    "allergies": [], "conditions": [], "medications": [],
                    "surgical_history": [], "notes": "",
                },
            )
            self.db.add(patient)
            await self.db.flush()

        lead.stage                = LeadStage.WON
        lead.won_at               = datetime.now(timezone.utc)
        lead.converted_patient_id = patient.id

        await self._record_activity(
            lead=lead,
            user_id=actor_user_id,
            activity_type=LeadActivityType.CONVERTED,
            channel=None,
            summary=(
                f"Converted to existing patient {patient.hac_code}"
                if existing_patient is not None
                else f"Converted to new patient {patient.hac_code}"
            ),
        )

        await self._rescore(lead)        # S12-01 (scores to 0 per WON override)
        await self.db.commit()
        await self.db.refresh(lead)
        await self.db.refresh(patient)
        return lead, patient

    # ── ACTIVITY (manual) ─────────────────────────────────────────────────

    async def add_activity(
        self,
        lead_id: UUID,
        *,
        activity_type: str | LeadActivityType,
        channel: str | None,
        summary: str | None,
        actor_user_id: UUID | None,
    ) -> LeadActivity:
        if isinstance(activity_type, str):
            try:
                activity_type = LeadActivityType(activity_type)
            except ValueError as exc:
                raise LeadError(f"invalid activity_type {activity_type!r}") from exc

        lead = await self._get_or_404(lead_id)

        # CONTACTED activities also update the timestamp fields on the lead
        # so the pipeline view can flag "stale" leads without joining.
        if activity_type == LeadActivityType.CONTACTED:
            now = datetime.now(timezone.utc)
            lead.last_contacted_at = now
            if lead.first_contacted_at is None:
                lead.first_contacted_at = now
            # Auto-transition NEW → CONTACTED on first contact recorded.
            if lead.stage == LeadStage.NEW:
                lead.stage = LeadStage.CONTACTED

        activity = await self._record_activity(
            lead=lead,
            user_id=actor_user_id,
            activity_type=activity_type,
            channel=channel,
            summary=summary,
        )

        await self._rescore(lead)        # S12-01 (every touch updates the score)
        await self.db.commit()
        await self.db.refresh(activity)
        return activity

    # ── QUERIES ───────────────────────────────────────────────────────────

    async def get_lead(self, lead_id: UUID) -> Lead | None:
        return await self.db.get(Lead, lead_id)

    async def list_leads(
        self,
        *,
        branch_id: UUID | None = None,
        stage: LeadStage | str | None = None,
        owner_id: UUID | None = None,
        source: str | None = None,
        q: str | None = None,
        sort_by: str = "created_at",
        limit: int = 50,
        offset: int = 0,
    ) -> list[Lead]:
        # S12-01: sort by score DESC when requested. Ties broken by
        # created_at DESC so deterministic ordering survives equal scores.
        if sort_by == "score":
            stmt = select(Lead).order_by(Lead.score.desc(), Lead.created_at.desc())
        else:
            stmt = select(Lead).order_by(Lead.created_at.desc())
        if branch_id is not None:
            stmt = stmt.where(Lead.branch_id == branch_id)
        if stage is not None:
            if isinstance(stage, str):
                stage = LeadStage(stage)
            stmt = stmt.where(Lead.stage == stage)
        if owner_id is not None:
            stmt = stmt.where(Lead.owner_id == owner_id)
        if source is not None:
            stmt = stmt.where(Lead.source == source)
        # S8 — name-only fuzzy search for the typeahead. Phone is
        # encrypted and so can't be ILIKE'd at the DB layer; if we ever
        # add phone search it needs to go via a search-token table
        # (S9+ territory).
        if q is not None and q.strip():
            pattern = f"%{q.strip()}%"
            stmt = stmt.where(Lead.full_name.ilike(pattern))
        stmt = stmt.limit(limit).offset(offset)
        return list((await self.db.execute(stmt)).scalars().all())

    async def pipeline_summary(self, *, branch_id: UUID | None) -> dict[str, int]:
        """Returns {stage_name: count}. Missing stages get count=0."""
        stmt = select(Lead.stage, func.count(Lead.id)).group_by(Lead.stage)
        if branch_id is not None:
            stmt = stmt.where(Lead.branch_id == branch_id)
        rows = (await self.db.execute(stmt)).all()
        counts = {s.value: 0 for s in LeadStage}
        for stage, n in rows:
            counts[stage.value if isinstance(stage, LeadStage) else stage] = n
        return counts

    # ── INTERNAL ──────────────────────────────────────────────────────────

    async def _get_or_404(self, lead_id: UUID) -> Lead:
        lead = await self.db.get(Lead, lead_id)
        if lead is None:
            raise LeadError(f"lead {lead_id} not found")
        return lead

    async def _find_by_phone(self, branch_id: UUID | None, phone: str) -> Lead | None:
        # Note: phone is encrypted, so we cannot WHERE phone = :phone directly.
        # We have to load + decrypt within branch scope. This is fine at
        # current scale (single branch, low thousands of leads) — for
        # larger deployments we'd add an indexed phone_hash sidecar.
        stmt = select(Lead)
        if branch_id is not None:
            stmt = stmt.where(Lead.branch_id == branch_id)
        else:
            stmt = stmt.where(Lead.branch_id.is_(None))
        rows = (await self.db.execute(stmt)).scalars().all()
        for r in rows:
            if r.phone == phone:
                return r
        return None

    def _stamp_for_stage(self, lead: Lead, new_stage: LeadStage) -> None:
        now = datetime.now(timezone.utc)
        if new_stage == LeadStage.CONTACTED:
            if lead.first_contacted_at is None:
                lead.first_contacted_at = now
            lead.last_contacted_at = now
        elif new_stage == LeadStage.QUALIFIED:
            lead.qualified_at = now
        elif new_stage == LeadStage.CONSULTED:
            lead.consulted_at = now

    async def _record_activity(
        self,
        *,
        lead: Lead,
        user_id: UUID | None,
        activity_type: LeadActivityType,
        channel: str | None,
        summary: str | None,
    ) -> LeadActivity:
        activity = LeadActivity(
            lead_id = lead.id,
            user_id = user_id,
            activity_type = activity_type,
            channel = channel,
            summary = summary,
            occurred_at = datetime.now(timezone.utc),
        )
        self.db.add(activity)
        await self.db.flush()
        return activity

    # ── Score recompute hook (S12-01) ──────────────────────────────────────
    # Called before commit in every mutation. Lazy import to avoid any
    # chance of a circular dependency (the scoring service imports
    # ``Lead`` and ``LeadActivity`` from the same module the lead service
    # lives next to). Cheap: a single SELECT for activities + arithmetic.
    async def _rescore(self, lead: Lead) -> None:
        from app.services.lead_scoring_service import LeadScoringService
        await LeadScoringService(self.db).recompute(lead)

    # ── Helpers used by the public intake (branch_code lookup) ────────────

    async def resolve_branch_by_code(self, code: str | None) -> UUID | None:
        if not code:
            return None
        result = await self.db.execute(
            select(Branch.id).where(Branch.code == code.upper())
        )
        return result.scalar_one_or_none()
