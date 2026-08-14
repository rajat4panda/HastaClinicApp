"""
PatientRepository — all DB access for the patient domain.

Design principles:
  - Every public method accepts `branch_id` (UUID) to enforce data isolation.
  - SUPER_ADMIN cross-branch queries pass branch_id=None explicitly.
  - HAC code generation delegates to the PostgreSQL `generate_hac_code()` function
    defined in migration 003 — no application-side sequencing.
  - Duplicate detection checks phone + email within the same branch.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import Text, and_, cast, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.patient import Patient


class PatientRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── HAC generation ────────────────────────────────────────────────────────

    async def next_hac_code(self) -> str:
        """Call the Postgres `generate_hac_code()` function defined in migration."""
        result = await self._session.execute(text("SELECT generate_hac_code()"))
        return result.scalar_one()

    # ── Create ────────────────────────────────────────────────────────────────

    async def create(
        self,
        *,
        branch_id: UUID,
        first_name: str,
        last_name: str,
        phone: str,
        hac_code: str,
        dob: Optional[object] = None,
        gender: Optional[str] = None,
        email: Optional[str] = None,
        address: Optional[str] = None,
        medical_history: Optional[dict] = None,
        created_by: Optional[UUID] = None,
    ) -> Patient:
        patient = Patient(
            branch_id=branch_id,
            hac_code=hac_code,
            first_name=first_name.strip(),
            last_name=last_name.strip(),
            phone=phone.strip(),
            dob=dob,
            gender=gender,
            email=email.strip().lower() if email else None,
            address=address,
            medical_history=medical_history
            or {"allergies": [], "conditions": [], "medications": [], "surgical_history": [], "notes": ""},
            created_by=created_by,
        )
        self._session.add(patient)
        await self._session.flush()  # populate .id before returning
        return patient

    # ── Read — single ─────────────────────────────────────────────────────────

    async def get_by_id(self, patient_id: UUID, branch_id: Optional[UUID] = None) -> Optional[Patient]:
        """Fetch a patient. Scoped to branch unless branch_id is None (SUPER_ADMIN)."""
        stmt = select(Patient).where(Patient.id == patient_id)
        if branch_id is not None:
            stmt = stmt.where(Patient.branch_id == branch_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_hac_code(self, hac_code: str, branch_id: Optional[UUID] = None) -> Optional[Patient]:
        stmt = select(Patient).where(Patient.hac_code == hac_code.upper())
        if branch_id is not None:
            stmt = stmt.where(Patient.branch_id == branch_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_phone(self, phone: str, branch_id: UUID) -> Optional[Patient]:
        result = await self._session.execute(
            select(Patient).where(
                and_(Patient.phone == phone, Patient.branch_id == branch_id)
            )
        )
        return result.scalar_one_or_none()

    # ── Duplicate detection ───────────────────────────────────────────────────

    async def find_duplicates(
        self,
        *,
        branch_id: UUID,
        phone: str,
        email: Optional[str] = None,
        exclude_patient_id: Optional[UUID] = None,
    ) -> list[Patient]:
        """
        Return existing patients that share the same phone OR email
        within the branch. Used for pre-registration duplicate checks.
        """
        conditions = [Patient.branch_id == branch_id]

        phone_or_email = [Patient.phone == phone]
        if email:
            phone_or_email.append(Patient.email == email.lower())

        conditions.append(or_(*phone_or_email))

        if exclude_patient_id:
            from sqlalchemy import not_
            conditions.append(Patient.id != exclude_patient_id)

        stmt = select(Patient).where(and_(*conditions))
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    # ── Read — list / search ──────────────────────────────────────────────────

    async def list_patients(
        self,
        *,
        branch_id: Optional[UUID],
        page: int = 1,
        page_size: int = 20,
        search: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> tuple[list[Patient], int]:
        """
        Returns (items, total_count).

        `search` is matched against: first_name, last_name, phone, email, hac_code
        using a case-insensitive ILIKE.
        """
        stmt = select(Patient)
        count_stmt = select(func.count()).select_from(Patient)

        filters = []
        if branch_id is not None:
            filters.append(Patient.branch_id == branch_id)
        if is_active is not None:
            filters.append(Patient.is_active == is_active)

        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    cast(Patient.first_name, Text).ilike(pattern),
                    cast(Patient.last_name, Text).ilike(pattern),
                    Patient.phone.ilike(pattern),
                    Patient.email.ilike(pattern),
                    Patient.hac_code.ilike(pattern),
                    # search by full name concatenation
                    func.concat(Patient.first_name, " ", Patient.last_name).ilike(pattern),
                )
            )

        if filters:
            stmt = stmt.where(and_(*filters))
            count_stmt = count_stmt.where(and_(*filters))

        # count
        total: int = (await self._session.execute(count_stmt)).scalar_one()

        # paginate
        offset = (page - 1) * page_size
        stmt = stmt.order_by(Patient.created_at.desc()).offset(offset).limit(page_size)

        result = await self._session.execute(stmt)
        return list(result.scalars().all()), total

    # ── Update ────────────────────────────────────────────────────────────────

    async def update(
        self,
        patient: Patient,
        **fields,
    ) -> Patient:
        """Apply arbitrary field updates to a patient and flush."""
        for key, value in fields.items():
            if hasattr(patient, key) and value is not None:
                setattr(patient, key, value)
        await self._session.flush()
        return patient

    async def update_medical_history(
        self,
        patient: Patient,
        medical_history: dict,
    ) -> Patient:
        patient.medical_history = medical_history
        await self._session.flush()
        return patient

    async def record_consent(
        self,
        patient: Patient,
        *,
        signature_url: str,
        signed_at: Optional[datetime] = None,
    ) -> Patient:
        patient.consent_signature_url = signature_url
        patient.consent_signed_at = signed_at or datetime.now(timezone.utc)
        await self._session.flush()
        return patient

    async def set_active(self, patient: Patient, *, is_active: bool) -> Patient:
        patient.is_active = is_active
        await self._session.flush()
        return patient
