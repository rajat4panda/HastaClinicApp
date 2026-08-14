"""
Patient API routes aligned with the active frontend contract.

This router accepts patient registration payloads with first_name/last_name and
returns list/detail DTOs compatible with the frontend patient module.
"""
from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, require_roles, get_current_user
from app.db.models.user import User, UserRole
from app.patients.schemas import (
    ConsentRecordRequest,
    DuplicateCheckResult,
    MedicalHistoryUpdateRequest,
    PatientCreateRequest,
    PatientDetail,
    PatientListResponse,
    PatientUpdateRequest,
)
from app.patients.service import PatientService

router = APIRouter(prefix="/patients", tags=["Patients"])

PATIENT_READ_ROLES = (
    UserRole.SUPER_ADMIN,
    UserRole.BRANCH_MGR,
    UserRole.DOCTOR,
    UserRole.FRONT_DESK,
    UserRole.CASHIER,
)
PATIENT_WRITE_ROLES = (
    UserRole.SUPER_ADMIN,
    UserRole.BRANCH_MGR,
    UserRole.FRONT_DESK,
)
PATIENT_CLINICAL_WRITE_ROLES = (
    UserRole.SUPER_ADMIN,
    UserRole.BRANCH_MGR,
    UserRole.DOCTOR,
)


def _service(db: AsyncSession = Depends(get_db)) -> PatientService:
    return PatientService(db)


@router.post(
    "",
    response_model=PatientDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new patient",
)
async def register_patient(
    payload: PatientCreateRequest,
    branch_id: UUID = Depends(get_branch_id),
    current_user: User = Depends(require_roles(*PATIENT_WRITE_ROLES)),
    service: PatientService = Depends(_service),
) -> PatientDetail:
    return await service.register_patient(
        branch_id=branch_id,
        data=payload,
        registered_by=current_user.id,
    )


@router.get(
    "",
    response_model=PatientListResponse,
    summary="List or search patients",
)
async def list_patients(
    search: str | None = Query(None, description="Search by name, phone, email, or HAC code"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    is_active: bool | None = Query(None),
    branch_id: UUID = Depends(get_branch_id),
    _: User = Depends(require_roles(*PATIENT_READ_ROLES)),
    service: PatientService = Depends(_service),
) -> PatientListResponse:
    return await service.list_patients(
        branch_id=branch_id,
        search=search,
        page=page,
        page_size=page_size,
        is_active=is_active,
    )


@router.get(
    "/duplicate-check",
    response_model=DuplicateCheckResult,
    summary="Pre-flight duplicate check before registration",
)
async def duplicate_check(
    phone: str = Query(...),
    email: str | None = Query(None),
    exclude_patient_id: UUID | None = Query(None),
    branch_id: UUID = Depends(get_branch_id),
    _: User = Depends(require_roles(*PATIENT_WRITE_ROLES)),
    service: PatientService = Depends(_service),
) -> DuplicateCheckResult:
    return await service.check_duplicates(
        branch_id=branch_id,
        phone=phone,
        email=email,
        exclude_patient_id=exclude_patient_id,
    )


@router.get(
    "/{patient_id}",
    response_model=PatientDetail,
    summary="Get a single patient",
)
async def get_patient(
    patient_id: UUID,
    branch_id: UUID = Depends(get_branch_id),
    _: User = Depends(require_roles(*PATIENT_READ_ROLES)),
    service: PatientService = Depends(_service),
) -> PatientDetail:
    return await service.get_patient(patient_id, branch_id)


@router.put(
    "/{patient_id}",
    response_model=PatientDetail,
    summary="Update patient details",
)
async def update_patient(
    patient_id: UUID,
    payload: PatientUpdateRequest,
    branch_id: UUID = Depends(get_branch_id),
    _: User = Depends(require_roles(*PATIENT_WRITE_ROLES)),
    service: PatientService = Depends(_service),
) -> PatientDetail:
    return await service.update_patient(patient_id, branch_id, payload)


@router.post(
    "/{patient_id}/consent",
    response_model=PatientDetail,
    summary="Record digital consent",
)
async def record_consent(
    patient_id: UUID,
    payload: ConsentRecordRequest,
    branch_id: UUID = Depends(get_branch_id),
    _: User = Depends(require_roles(*PATIENT_WRITE_ROLES)),
    service: PatientService = Depends(_service),
) -> PatientDetail:
    return await service.record_consent(patient_id, branch_id, payload)


@router.put(
    "/{patient_id}/medical-history",
    response_model=PatientDetail,
    summary="Replace medical history",
)
async def update_medical_history(
    patient_id: UUID,
    payload: MedicalHistoryUpdateRequest,
    branch_id: UUID = Depends(get_branch_id),
    _: User = Depends(require_roles(*PATIENT_CLINICAL_WRITE_ROLES)),
    service: PatientService = Depends(_service),
) -> PatientDetail:
    return await service.update_medical_history(patient_id, branch_id, payload)


@router.patch(
    "/{patient_id}/status",
    response_model=PatientDetail,
    summary="Activate or deactivate a patient",
)
async def set_patient_status(
    patient_id: UUID,
    is_active: bool = Query(...),
    branch_id: UUID = Depends(get_branch_id),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR)),
    service: PatientService = Depends(_service),
) -> PatientDetail:
    return await service.set_patient_status(patient_id, branch_id, is_active=is_active)


# ── S16.6 — Marketing consent history ───────────────────────────────────────


@router.get(
    "/{patient_id}/marketing-consent-history",
    summary="Marketing preference audit trail for a patient (S16.6)",
)
async def get_marketing_consent_history(
    patient_id: UUID,
    branch_id: UUID = Depends(get_branch_id),
    _: User = Depends(require_roles(*PATIENT_CLINICAL_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """Return up to 200 most-recent audit rows from
    ``marketing_preference_audit`` for this patient.

    Staff use:
      * "Why didn't this patient get the campaign?" — opt-out events
        appear here with the timestamp + source
      * DPDP §6 audit requests — defensible record of when each
        consent state changed and via which channel
    """
    from sqlalchemy import select as _select
    from app.db.models.marketing import MarketingPreferenceAudit
    from app.db.models.patient import Patient

    # Verify the patient belongs to the branch — keeps cross-branch
    # leakage off the read endpoint.
    pt = await db.get(Patient, patient_id)
    if pt is None or pt.branch_id != branch_id:
        raise HTTPException(status_code=404, detail="Patient not found")

    rows = (await db.execute(
        _select(MarketingPreferenceAudit)
        .where(MarketingPreferenceAudit.patient_id == patient_id)
        .order_by(MarketingPreferenceAudit.changed_at.desc())
        .limit(200)
    )).scalars().all()

    return [
        {
            "id":               str(r.id),
            "channel":          r.channel,
            "was_opted_out":    r.was_opted_out,
            "became_opted_out": r.became_opted_out,
            "source":           r.source,
            "actor_user_id":    str(r.actor_user_id) if r.actor_user_id else None,
            "customer_id":      str(r.customer_id)    if r.customer_id    else None,
            "ip":               r.ip,
            "user_agent":       r.user_agent,
            "note":             r.note,
            "changed_at":       r.changed_at.isoformat() if r.changed_at else None,
        }
        for r in rows
    ]
