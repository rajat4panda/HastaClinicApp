"""
Consent service — P3-16.

End-to-end business logic for capturing a per-treatment consent:

  1. Validate the payload (template or inline body must exist).
  2. Render the template body with patient + clinic variables (if given).
  3. Decode the signature PNG from base64 and write it to disk.
  4. INSERT an immutable ``patient_consents`` row.
  5. Enqueue the Celery task that renders the PDF snapshot.

Kept deliberately short; per-piece edge cases (rendering, DB, PDF) are
handled by ``templates.py``, ``repository.py`` and ``tasks/consent_tasks.py``.

File storage
------------
For this first cut we store signature PNGs and rendered PDFs on the local
shared volume — same pattern used by the invoice PDF flow in
``tasks/pdf_tasks.py`` and by the clinical photo flow in
``clinical/service.py``. When P3-02 lands (S3 + watermark + signed URLs),
both the signature write-path and the PDF write-path move behind the same
storage adapter with no public-API changes.
"""
from __future__ import annotations

import base64
import binascii
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.patient import Patient
from app.db.models.patient_consent import PatientConsent
from app.db.models.user import User, UserRole

from .repository import ConsentRepository
from .schemas import (
    ConsentKind,
    ConsentResponse,
    CreateConsentRequest,
)
from .templates import TEMPLATES, render_body


logger = logging.getLogger(__name__)


# Same uploads root as clinical / invoice flows so one volume mount covers all.
UPLOADS_ROOT   = Path(os.getenv("UPLOADS_DIR", "/app/uploads"))
CONSENTS_DIR   = UPLOADS_ROOT / "consents"

# Signature payload limits — a typical signature-pad PNG is 5–50 KB.
# 2 MB gives a lot of headroom without opening a DoS path.
_MAX_SIGNATURE_BYTES    = 2 * 1024 * 1024
_SIGNATURE_DATA_URL_PREFIX = "data:image/png;base64,"


class ConsentService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repo = ConsentRepository(session)

    # ── Create ────────────────────────────────────────────────────────────

    async def create_consent(
        self,
        *,
        branch_id:    UUID,
        current_user: User,
        payload:      CreateConsentRequest,
        ip_address:   Optional[str] = None,
        user_agent:   Optional[str] = None,
    ) -> ConsentResponse:
        # 1. Resolve the patient + confirm same branch.
        patient = await self._load_patient(payload.patient_id, branch_id)

        # 2. Resolve the body — template render OR pre-rendered.
        body_html = self._resolve_body(
            payload=payload,
            patient_name=payload.patient_name_at_signing,
            clinic_name=patient.branch.name if patient.branch else "",
        )

        # 3. Decode and persist the signature image.
        consent_id = uuid4()
        signature_bytes = self._decode_signature(payload.signature_image_base64)
        signature_path  = self._write_signature(consent_id, signature_bytes)
        signature_url   = f"/api/v1/consents/{consent_id}/signature"

        # 4. Build the row and insert. created_at / signed_at explicit (the
        #    model carries them as non-NULL columns without server defaults).
        now = datetime.now(timezone.utc)
        consent = PatientConsent(
            id                       = consent_id,
            branch_id                = branch_id,
            patient_id               = payload.patient_id,
            appointment_id           = payload.appointment_id,
            kind                     = payload.kind.value,
            treatment_label          = payload.treatment_label.strip(),
            body_html                = body_html,
            signed_by_user_id        = current_user.id,
            patient_name_at_signing  = payload.patient_name_at_signing.strip(),
            signature_image_url      = signature_url,
            ip_address               = ip_address,
            user_agent               = (user_agent or "")[:500] or None,
            signed_at                = now,
            created_at               = now,
        )
        await self.repo.insert(consent)
        await self.session.commit()

        # 5. Enqueue PDF rendering. Done outside the transaction so a
        #    broker outage cannot roll back the legally-signed consent.
        self._enqueue_pdf_render(consent.id)

        logger.info(
            "consent.created id=%s patient=%s kind=%s by=%s sig_bytes=%d",
            consent.id, patient.id, consent.kind, current_user.id, len(signature_bytes),
        )
        return self._to_response(consent)

    # ── Read ──────────────────────────────────────────────────────────────

    async def get(self, consent_id: UUID, branch_id: UUID) -> ConsentResponse:
        consent = await self.repo.get_for_branch(consent_id, branch_id)
        if not consent:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Consent not found",
            )
        return self._to_response(consent)

    async def list_by_patient(
        self,
        *,
        patient_id: UUID,
        branch_id:  UUID,
        kind:       Optional[ConsentKind] = None,
        limit:      int = 50,
        offset:     int = 0,
    ) -> tuple[list[ConsentResponse], int]:
        rows, total = await self.repo.list_by_patient(
            patient_id = patient_id,
            branch_id  = branch_id,
            kind       = kind.value if kind else None,
            limit      = limit,
            offset     = offset,
        )
        return [self._to_response(c) for c in rows], total

    async def signature_path(self, consent_id: UUID, branch_id: UUID) -> Path:
        """Resolve the on-disk path for serving a signature, with access check."""
        consent = await self.repo.get_for_branch(consent_id, branch_id)
        if not consent:
            raise HTTPException(status_code=404, detail="Consent not found")
        path = CONSENTS_DIR / f"{consent.id}.png"
        if not path.exists():
            raise HTTPException(status_code=404, detail="Signature file missing")
        return path

    async def pdf_path(self, consent_id: UUID, branch_id: UUID) -> Path:
        """Resolve the on-disk path for serving the rendered PDF."""
        consent = await self.repo.get_for_branch(consent_id, branch_id)
        if not consent:
            raise HTTPException(status_code=404, detail="Consent not found")
        if not consent.pdf_url:
            # PDF still rendering — 409 lets the client retry.
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="PDF not yet rendered",
            )
        path = CONSENTS_DIR / f"{consent.id}.pdf"
        if not path.exists():
            raise HTTPException(status_code=404, detail="PDF file missing")
        return path

    # ── Helpers ───────────────────────────────────────────────────────────

    async def _load_patient(self, patient_id: UUID, branch_id: UUID) -> Patient:
        from sqlalchemy import select
        q = select(Patient).where(
            Patient.id == patient_id,
            Patient.branch_id == branch_id,
        )
        patient = (await self.session.execute(q)).scalar_one_or_none()
        if not patient:
            raise HTTPException(status_code=404, detail="Patient not found in branch")
        return patient

    def _resolve_body(
        self,
        *,
        payload: CreateConsentRequest,
        patient_name: str,
        clinic_name:  str,
    ) -> str:
        if payload.body_html:
            body = payload.body_html.strip()
            if not body:
                raise HTTPException(status_code=422, detail="body_html cannot be blank")
            return body

        if not payload.template_code:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Either template_code or body_html must be provided",
            )

        template = TEMPLATES.get(payload.template_code)
        if template is None:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown consent template '{payload.template_code}'. "
                       f"Available: {sorted(TEMPLATES)}",
            )
        if template.kind != payload.kind:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Template '{template.code}' is for kind {template.kind.value}, "
                    f"but request kind is {payload.kind.value}"
                ),
            )

        today = datetime.now(timezone.utc).strftime("%d %b %Y")
        return render_body(
            payload.template_code,
            patient_name    = patient_name,
            clinic_name     = clinic_name,
            treatment_label = payload.treatment_label.strip(),
            today           = today,
        )

    @staticmethod
    def _decode_signature(payload: str) -> bytes:
        raw = payload.strip()
        if raw.startswith(_SIGNATURE_DATA_URL_PREFIX):
            raw = raw[len(_SIGNATURE_DATA_URL_PREFIX):]
        try:
            data = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(
                status_code=422, detail="signature_image_base64 is not valid base64",
            )
        if len(data) > _MAX_SIGNATURE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Signature exceeds {_MAX_SIGNATURE_BYTES} bytes",
            )
        # PNG signature: 89 50 4E 47 0D 0A 1A 0A — reject anything else.
        if data[:8] != b"\x89PNG\r\n\x1a\n":
            raise HTTPException(
                status_code=422, detail="Signature must be a PNG image",
            )
        return data

    @staticmethod
    def _write_signature(consent_id: UUID, data: bytes) -> Path:
        CONSENTS_DIR.mkdir(parents=True, exist_ok=True)
        path = CONSENTS_DIR / f"{consent_id}.png"
        path.write_bytes(data)
        return path

    @staticmethod
    def _enqueue_pdf_render(consent_id: UUID) -> None:
        """Push a PDF-render job onto Celery. Swallow broker errors with a
        loud log — the consent row is already durable, so a missed enqueue
        just means a catch-up sweep needs to pick it up later. We do NOT
        want an unavailable Redis to fail a POST that succeeded in Postgres.
        """
        try:
            from app.tasks.consent_tasks import generate_consent_pdf
            generate_consent_pdf.delay(str(consent_id))
        except Exception:
            logger.exception(
                "consent.pdf_enqueue_failed id=%s — row committed, "
                "pdf will be produced by the next catch-up sweep",
                consent_id,
            )

    @staticmethod
    def _to_response(row: PatientConsent) -> ConsentResponse:
        return ConsentResponse(
            id                      = row.id,
            branch_id               = row.branch_id,
            patient_id              = row.patient_id,
            appointment_id          = row.appointment_id,
            kind                    = ConsentKind(row.kind),
            treatment_label         = row.treatment_label,
            patient_name_at_signing = row.patient_name_at_signing,
            signature_image_url     = row.signature_image_url,
            signed_by_user_id       = row.signed_by_user_id,
            signed_at               = row.signed_at,
            ip_address              = row.ip_address,
            pdf_url                 = row.pdf_url,
            pdf_rendered_at         = row.pdf_rendered_at,
            pdf_ready               = row.pdf_url is not None,
        )


# ── Permission sets (mirrors clinical/router.py idioms) ──────────────────────

CREATE_ROLES = (
    UserRole.SUPER_ADMIN,
    UserRole.BRANCH_MGR,
    UserRole.DOCTOR,
    UserRole.FRONT_DESK,
)

READ_ROLES = (
    UserRole.SUPER_ADMIN,
    UserRole.BRANCH_MGR,
    UserRole.DOCTOR,
    UserRole.FRONT_DESK,
    UserRole.CASHIER,
)
