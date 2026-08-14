"""
Patient service — registration, update, search, consent.
All operations are branch-scoped.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories.branch_repo import BranchRepository
from app.db.repositories.patient_repo import PatientRepository
from app.schemas.patient import (
    ConsentUpdate,
    PatientCreate,
    PatientListResponse,
    PatientResponse,
    PatientUpdate,
)


class PatientService:
    def __init__(self, db: AsyncSession) -> None:
        self.db           = db
        self.patient_repo = PatientRepository(db)
        self.branch_repo  = BranchRepository(db)

    # ── Register ───────────────────────────────────────────────────────────────

    async def register(self, branch_id: UUID, payload: PatientCreate) -> PatientResponse:
        # Duplicate phone check within the branch
        if await self.patient_repo.phone_exists(payload.phone, branch_id):
            existing = await self.patient_repo.get_by_phone(payload.phone, branch_id)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Patient with this phone already registered. HAC: {existing.hac_code}",
            )

        branch_code = await self.branch_repo.get_code(branch_id)
        hac_code    = await self.patient_repo.generate_hac_code(branch_code)

        patient = await self.patient_repo.create(
            branch_id        = branch_id,
            hac_code         = hac_code,
            full_name        = payload.full_name,
            phone            = payload.phone,
            alt_phone        = payload.alt_phone,
            email            = str(payload.email) if payload.email else None,
            date_of_birth    = payload.date_of_birth,
            gender           = payload.gender,
            address          = payload.address,
            city             = payload.city,
            pincode          = payload.pincode,
            blood_group      = payload.blood_group,
            allergies        = payload.allergies,
            medical_history  = payload.medical_history,
            known_conditions = payload.known_conditions,
            referral_source  = payload.referral_source,
            consent_signed   = False,
        )
        return PatientResponse.model_validate(patient)

    # ── Get one ────────────────────────────────────────────────────────────────

    async def get(self, patient_id: UUID, branch_id: UUID) -> PatientResponse:
        patient = await self.patient_repo.get_by_id_and_branch(patient_id, branch_id)
        if not patient:
            raise HTTPException(status_code=404, detail="Patient not found")
        return PatientResponse.model_validate(patient)

    # ── Update ─────────────────────────────────────────────────────────────────

    async def update(
        self, patient_id: UUID, branch_id: UUID, payload: PatientUpdate
    ) -> PatientResponse:
        patient = await self.patient_repo.get_by_id_and_branch(patient_id, branch_id)
        if not patient:
            raise HTTPException(status_code=404, detail="Patient not found")

        # Phone uniqueness check if changing phone
        if payload.phone and payload.phone != patient.phone:
            if await self.patient_repo.phone_exists(payload.phone, branch_id, exclude_id=patient_id):
                raise HTTPException(
                    status_code=409,
                    detail="Another patient with this phone number already exists",
                )

        update_data = payload.model_dump(exclude_none=True)
        if not update_data:
            return PatientResponse.model_validate(patient)

        patient = await self.patient_repo.update(patient, **update_data)
        return PatientResponse.model_validate(patient)

    # ── Consent ────────────────────────────────────────────────────────────────

    async def record_consent(
        self, patient_id: UUID, branch_id: UUID, payload: ConsentUpdate
    ) -> PatientResponse:
        patient = await self.patient_repo.get_by_id_and_branch(patient_id, branch_id)
        if not patient:
            raise HTTPException(status_code=404, detail="Patient not found")

        patient = await self.patient_repo.update(
            patient,
            consent_signed        = True,
            consent_signed_at     = datetime.now(timezone.utc).isoformat(),
            consent_signature_url = payload.signature_data_url,
        )
        return PatientResponse.model_validate(patient)

    # ── List / Search ──────────────────────────────────────────────────────────

    async def list_patients(
        self,
        branch_id: UUID,
        query: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> PatientListResponse:
        if query:
            patients, total = await self.patient_repo.search(branch_id, query, page, size)
        else:
            patients, total = await self.patient_repo.list_paginated(branch_id, page, size)

        return PatientListResponse(
            items = [PatientResponse.model_validate(p) for p in patients],
            total = total,
            page  = page,
            size  = size,
            pages = max(1, math.ceil(total / size)),
        )
