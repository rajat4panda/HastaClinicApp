"""
PatientService — orchestrates registration, duplicate detection, consent, and
medical history management for the patient domain.

All methods raise HTTPException with appropriate status codes so the router
stays thin — no business logic there.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.patient import Patient
from app.patients.repository import PatientRepository
from app.patients.schemas import (
    ConsentRecordRequest,
    DuplicateCheckResult,
    MedicalHistoryUpdateRequest,
    PatientCreateRequest,
    PatientDetail,
    PatientListResponse,
    PatientSummary,
    PatientUpdateRequest,
)


def _to_summary(p: Patient) -> PatientSummary:
    return PatientSummary(
        id=p.id,
        hac_code=p.hac_code,
        first_name=p.first_name,
        last_name=p.last_name,
        full_name=p.full_name,
        phone=p.phone,
        email=p.email,
        gender=p.gender,
        dob=p.dob,
        is_active=p.is_active,
        consent_signed_at=p.consent_signed_at,
        branch_id=p.branch_id,
        created_at=p.created_at,
    )


def _to_detail(p: Patient) -> PatientDetail:
    return PatientDetail(
        id=p.id,
        hac_code=p.hac_code,
        first_name=p.first_name,
        last_name=p.last_name,
        full_name=p.full_name,
        phone=p.phone,
        email=p.email,
        gender=p.gender,
        dob=p.dob,
        is_active=p.is_active,
        consent_signed_at=p.consent_signed_at,
        consent_signature_url=p.consent_signature_url,
        branch_id=p.branch_id,
        address=p.address,
        medical_history=p.medical_history or {},
        created_by=p.created_by,
        created_at=p.created_at,
        updated_at=p.updated_at,
        marketing_whatsapp_opted_out=getattr(p, "marketing_whatsapp_opted_out", False),  # S15.10
    )


class PatientService:
    def __init__(self, session: AsyncSession) -> None:
        self._repo = PatientRepository(session)
        self._session = session

    # ── Registration ──────────────────────────────────────────────────────────

    async def register_patient(
        self,
        *,
        branch_id: UUID,
        data: PatientCreateRequest,
        registered_by: UUID,
    ) -> PatientDetail:
        """
        Full registration flow:
          1. Duplicate check (phone + email within branch)
          2. HAC code generation via Postgres sequence
          3. Persist patient record
          4. Commit and return detail DTO
        """
        # 1 — duplicate check
        dupes = await self._repo.find_duplicates(
            branch_id=branch_id,
            phone=data.phone,
            email=data.email,
        )
        if dupes:
            existing = dupes[0]
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "PATIENT_DUPLICATE",
                    "message": f"A patient with the same phone/email already exists in this branch.",
                    "existing_hac": existing.hac_code,
                    "existing_id": str(existing.id),
                },
            )

        # 2 — HAC code
        hac_code = await self._repo.next_hac_code()

        # 3 — persist
        medical_history = None
        if data.medical_history:
            medical_history = data.medical_history.model_dump()

        patient = await self._repo.create(
            branch_id=branch_id,
            hac_code=hac_code,
            first_name=data.first_name,
            last_name=data.last_name,
            phone=data.phone,
            dob=data.dob,
            gender=data.gender,
            email=data.email,
            address=data.address,
            medical_history=medical_history,
            created_by=registered_by,
        )

        await self._session.commit()
        await self._session.refresh(patient)
        return _to_detail(patient)

    # ── Duplicate pre-check (before form submission) ──────────────────────────

    async def check_duplicates(
        self,
        *,
        branch_id: UUID,
        phone: str,
        email: Optional[str] = None,
        exclude_patient_id: Optional[UUID] = None,
    ) -> DuplicateCheckResult:
        matches = await self._repo.find_duplicates(
            branch_id=branch_id,
            phone=phone,
            email=email,
            exclude_patient_id=exclude_patient_id,
        )
        return DuplicateCheckResult(
            has_duplicate=bool(matches),
            matches=[_to_summary(p) for p in matches],
            message=(
                f"Found {len(matches)} potential duplicate(s)" if matches else "No duplicates found"
            ),
        )

    # ── Retrieve ──────────────────────────────────────────────────────────────

    async def get_patient(
        self,
        patient_id: UUID,
        branch_id: Optional[UUID],
    ) -> PatientDetail:
        patient = await self._repo.get_by_id(patient_id, branch_id=branch_id)
        if not patient:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
        return _to_detail(patient)

    async def list_patients(
        self,
        *,
        branch_id: Optional[UUID],
        page: int = 1,
        page_size: int = 20,
        search: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> PatientListResponse:
        page_size = min(max(page_size, 1), 100)
        page = max(page, 1)

        items, total = await self._repo.list_patients(
            branch_id=branch_id,
            page=page,
            page_size=page_size,
            search=search,
            is_active=is_active,
        )
        return PatientListResponse(
            items=[_to_summary(p) for p in items],
            total=total,
            page=page,
            page_size=page_size,
            pages=math.ceil(total / page_size) if total else 0,
        )

    # ── Update demographics ───────────────────────────────────────────────────

    async def update_patient(
        self,
        patient_id: UUID,
        branch_id: Optional[UUID],
        data: PatientUpdateRequest,
    ) -> PatientDetail:
        patient = await self._repo.get_by_id(patient_id, branch_id=branch_id)
        if not patient:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

        update_fields = data.model_dump(exclude_none=True)
        if update_fields:
            patient = await self._repo.update(patient, **update_fields)

        await self._session.commit()
        await self._session.refresh(patient)
        return _to_detail(patient)

    # ── Medical history ───────────────────────────────────────────────────────

    async def update_medical_history(
        self,
        patient_id: UUID,
        branch_id: Optional[UUID],
        data: MedicalHistoryUpdateRequest,
    ) -> PatientDetail:
        patient = await self._repo.get_by_id(patient_id, branch_id=branch_id)
        if not patient:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

        patient = await self._repo.update_medical_history(patient, data.model_dump())
        await self._session.commit()
        await self._session.refresh(patient)
        return _to_detail(patient)


    async def set_patient_status(
        self,
        patient_id: UUID,
        branch_id: Optional[UUID],
        *,
        is_active: bool,
    ) -> PatientDetail:
        patient = await self._repo.get_by_id(patient_id, branch_id=branch_id)
        if not patient:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

        patient = await self._repo.set_active(patient, is_active=is_active)
        await self._session.commit()
        await self._session.refresh(patient)
        return _to_detail(patient)

    # ── Consent ───────────────────────────────────────────────────────────────

    async def record_consent(
        self,
        patient_id: UUID,
        branch_id: Optional[UUID],
        data: ConsentRecordRequest,
    ) -> PatientDetail:
        patient = await self._repo.get_by_id(patient_id, branch_id=branch_id)
        if not patient:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

        if patient.consent_signed_at:
            # Allow re-signing (e.g., updated consent form) — just overwrite
            pass

        patient = await self._repo.record_consent(
            patient,
            signature_url=data.signature_url,
            signed_at=data.signed_at,
        )
        await self._session.commit()
        await self._session.refresh(patient)
        return _to_detail(patient)

    # ── Soft-delete / reactivate ──────────────────────────────────────────────

    async def set_active_status(
        self,
        patient_id: UUID,
        branch_id: Optional[UUID],
        *,
        is_active: bool,
    ) -> PatientDetail:
        patient = await self._repo.get_by_id(patient_id, branch_id=branch_id)
        if not patient:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

        patient = await self._repo.set_active(patient, is_active=is_active)
        await self._session.commit()
        await self._session.refresh(patient)
        return _to_detail(patient)
