"""
Repository for ``PatientConsent`` rows — P3-16.

One of the repositories in ``app/db/repositories/`` style, but colocated
in the consents module to keep the vertical slice readable. All queries
are branch-scoped by the caller (service layer) — the repo itself takes
branch_id as a required parameter on list endpoints to make it
impossible to accidentally return cross-branch consents.
"""
from __future__ import annotations

from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.patient_consent import PatientConsent


class ConsentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # ── Writes ────────────────────────────────────────────────────────────

    async def insert(self, consent: PatientConsent) -> PatientConsent:
        """Insert a fresh consent row. Caller must flush/commit."""
        self.session.add(consent)
        await self.session.flush()
        return consent

    async def set_pdf_url(
        self,
        consent_id: UUID,
        pdf_url: str,
        pdf_sha256: str,
    ) -> None:
        """Populate the rendered-PDF fields. Called by the Celery task.

        The DB trigger from migration 046 enforces "set-once" semantics —
        if pdf_url is already non-null, the UPDATE fails with
        ``patient_consents.pdf_url already set; re-render blocked``.
        We keep our code path honest by not catching that error here.
        """
        from datetime import datetime, timezone

        consent = await self.get(consent_id)
        if consent is None:
            return
        consent.pdf_url         = pdf_url
        consent.pdf_sha256      = pdf_sha256
        consent.pdf_rendered_at = datetime.now(timezone.utc)
        await self.session.flush()

    # ── Reads ─────────────────────────────────────────────────────────────

    async def get(self, consent_id: UUID) -> Optional[PatientConsent]:
        q = select(PatientConsent).where(PatientConsent.id == consent_id)
        return (await self.session.execute(q)).scalar_one_or_none()

    async def get_for_branch(
        self, consent_id: UUID, branch_id: UUID
    ) -> Optional[PatientConsent]:
        q = select(PatientConsent).where(
            PatientConsent.id == consent_id,
            PatientConsent.branch_id == branch_id,
        )
        return (await self.session.execute(q)).scalar_one_or_none()

    async def list_by_patient(
        self,
        *,
        patient_id: UUID,
        branch_id: UUID,
        kind: Optional[str] = None,
        limit:  int = 50,
        offset: int = 0,
    ) -> tuple[list[PatientConsent], int]:
        base = select(PatientConsent).where(
            PatientConsent.patient_id == patient_id,
            PatientConsent.branch_id  == branch_id,
        )
        if kind:
            base = base.where(PatientConsent.kind == kind)

        count_q = select(func.count()).select_from(base.subquery())
        total   = (await self.session.execute(count_q)).scalar_one()

        page_q = (
            base.order_by(PatientConsent.signed_at.desc())
                .limit(limit)
                .offset(offset)
        )
        rows = (await self.session.execute(page_q)).scalars().all()
        return list(rows), int(total)

    async def exists_for_patient_kind(
        self, *, patient_id: UUID, branch_id: UUID, kind: str
    ) -> bool:
        """Quick check used by booking/clinical UI: has this patient ever
        signed a consent of this kind at this branch?"""
        q = select(func.count(PatientConsent.id)).where(
            PatientConsent.patient_id == patient_id,
            PatientConsent.branch_id  == branch_id,
            PatientConsent.kind       == kind,
        )
        count = (await self.session.execute(q)).scalar_one()
        return (count or 0) > 0
