"""
Patient API Router — /api/v1/patients

Endpoints
---------
POST   /                             Register new patient
GET    /                             List / search patients (branch-scoped)
GET    /duplicate-check              Pre-flight duplicate check
GET    /{patient_id}                 Patient full detail
PUT    /{patient_id}                 Update demographics
POST   /{patient_id}/consent         Record digital consent signature
PUT    /{patient_id}/medical-history Replace medical history
PATCH  /{patient_id}/status          Activate / deactivate patient

RBAC
----
All endpoints require authentication.
SUPER_ADMIN can access any branch.
BRANCH_MGR, FRONT_DESK, DOCTOR, CASHIER are scoped to their own branch.

The `get_branch_id` dependency returns None for SUPER_ADMIN (signals cross-branch),
or the user's branch_id for all other roles.
"""
from __future__ import annotations

from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User, UserRole
from app.db.session import get_async_session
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

# ── Role sets ─────────────────────────────────────────────────────────────────

_CLINICAL_ROLES = [
    UserRole.SUPER_ADMIN,
    UserRole.BRANCH_MGR,
    UserRole.FRONT_DESK,
    UserRole.DOCTOR,
    UserRole.CASHIER,
]
_WRITE_ROLES = [
    UserRole.SUPER_ADMIN,
    UserRole.BRANCH_MGR,
    UserRole.FRONT_DESK,
]
_ADMIN_ROLES = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR]


# ── Dependency shortcuts ──────────────────────────────────────────────────────

SessionDep = Annotated[AsyncSession, Depends(get_async_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]
BranchId = Annotated[Optional[UUID], Depends(get_branch_id)]


def _svc(session: SessionDep) -> PatientService:
    return PatientService(session)


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.post(
    "/",
    response_model=PatientDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new patient",
    dependencies=[Depends(require_roles(*_WRITE_ROLES))],
)
async def register_patient(
    body: PatientCreateRequest,
    current_user: CurrentUser,
    branch_id: BranchId,
    svc: PatientService = Depends(_svc),
) -> PatientDetail:
    """
    Register a new patient in the branch.

    - Performs a duplicate check on phone/email before persisting.
    - Generates a unique HAC code (format `HAC-YYYY-NNNNN`) via Postgres sequence.
    - Returns the full patient detail including the generated HAC code.
    """
    effective_branch = branch_id or body.model_fields_set  # SUPER_ADMIN must supply branch_id in body
    # For SUPER_ADMIN, branch_id dep returns None — they must belong to *some* branch context.
    # In practice SUPER_ADMIN registers within a specific branch; pass current_user.branch_id as fallback.
    effective_branch_id: UUID = branch_id or current_user.branch_id  # type: ignore[assignment]

    return await svc.register_patient(
        branch_id=effective_branch_id,
        data=body,
        registered_by=current_user.id,
    )


@router.get(
    "/",
    response_model=PatientListResponse,
    summary="List / search patients",
    dependencies=[Depends(require_roles(*_CLINICAL_ROLES))],
)
async def list_patients(
    branch_id: BranchId,
    search: Optional[str] = Query(None, description="Search name, phone, email, or HAC code"),
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(20, ge=1, le=100, description="Results per page"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    svc: PatientService = Depends(_svc),
) -> PatientListResponse:
    """
    Paginated patient list, scoped to the caller's branch.
    SUPER_ADMIN sees patients across all branches.
    """
    return await svc.list_patients(
        branch_id=branch_id,
        page=page,
        page_size=page_size,
        search=search,
        is_active=is_active,
    )


@router.get(
    "/duplicate-check",
    response_model=DuplicateCheckResult,
    summary="Pre-flight duplicate check before registration",
    dependencies=[Depends(require_roles(*_WRITE_ROLES))],
)
async def duplicate_check(
    branch_id: BranchId,
    current_user: CurrentUser,
    phone: str = Query(..., description="Phone number to check"),
    email: Optional[str] = Query(None, description="Email to check (optional)"),
    exclude_patient_id: Optional[UUID] = Query(None, description="Exclude this patient (for edit flows)"),
    svc: PatientService = Depends(_svc),
) -> DuplicateCheckResult:
    """
    Returns any existing patients in the branch with matching phone / email.
    Call this before presenting the registration confirmation to the user.
    """
    effective_branch_id: UUID = branch_id or current_user.branch_id  # type: ignore[assignment]
    return await svc.check_duplicates(
        branch_id=effective_branch_id,
        phone=phone,
        email=email,
        exclude_patient_id=exclude_patient_id,
    )


@router.get(
    "/{patient_id}",
    response_model=PatientDetail,
    summary="Get full patient detail",
    dependencies=[Depends(require_roles(*_CLINICAL_ROLES))],
)
async def get_patient(
    patient_id: UUID,
    branch_id: BranchId,
    svc: PatientService = Depends(_svc),
) -> PatientDetail:
    return await svc.get_patient(patient_id, branch_id=branch_id)


@router.put(
    "/{patient_id}",
    response_model=PatientDetail,
    summary="Update patient demographics",
    dependencies=[Depends(require_roles(*_WRITE_ROLES))],
)
async def update_patient(
    patient_id: UUID,
    body: PatientUpdateRequest,
    branch_id: BranchId,
    svc: PatientService = Depends(_svc),
) -> PatientDetail:
    return await svc.update_patient(patient_id, branch_id=branch_id, data=body)


@router.post(
    "/{patient_id}/consent",
    response_model=PatientDetail,
    summary="Record digital consent signature",
    dependencies=[Depends(require_roles(*_WRITE_ROLES))],
)
async def record_consent(
    patient_id: UUID,
    body: ConsentRecordRequest,
    branch_id: BranchId,
    svc: PatientService = Depends(_svc),
) -> PatientDetail:
    """
    Stores the URL of the uploaded consent signature and timestamps it.
    The actual file upload happens via a separate pre-signed URL flow
    (not part of this endpoint).
    """
    return await svc.record_consent(patient_id, branch_id=branch_id, data=body)


@router.put(
    "/{patient_id}/medical-history",
    response_model=PatientDetail,
    summary="Replace medical history",
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.DOCTOR))],
)
async def update_medical_history(
    patient_id: UUID,
    body: MedicalHistoryUpdateRequest,
    branch_id: BranchId,
    svc: PatientService = Depends(_svc),
) -> PatientDetail:
    """
    Full replacement of the medical_history JSONB document.
    Only DOCTOR, BRANCH_MGR, and SUPER_ADMIN may update clinical data.
    """
    return await svc.update_medical_history(patient_id, branch_id=branch_id, data=body)


@router.patch(
    "/{patient_id}/status",
    response_model=PatientDetail,
    summary="Activate or deactivate a patient",
    dependencies=[Depends(require_roles(*_ADMIN_ROLES))],
)
async def set_patient_status(
    patient_id: UUID,
    branch_id: BranchId,
    is_active: bool = Query(..., description="true = activate, false = deactivate"),
    svc: PatientService = Depends(_svc),
) -> PatientDetail:
    return await svc.set_active_status(patient_id, branch_id=branch_id, is_active=is_active)
