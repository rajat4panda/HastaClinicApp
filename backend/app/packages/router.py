from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, require_roles
from app.db.models.user import UserRole

from .schemas import PackageCreateRequest, PackageResponse, PackageUpdateRequest, PatientPackagePurchaseRequest, PatientPackageResponse, PatientPackageSessionConsumeRequest
from .service import PackageService

router = APIRouter(prefix='/packages', tags=['Packages'])
SessionDep = Annotated[AsyncSession, Depends(get_db)]
BranchIdDep = Annotated[UUID, Depends(get_branch_id)]
ALLOWED = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.DOCTOR, UserRole.FRONT_DESK, UserRole.CASHIER]


def _svc(session: SessionDep) -> PackageService:
    return PackageService(session)


@router.get('', response_model=list[PackageResponse], dependencies=[Depends(require_roles(*ALLOWED))])
async def list_packages(branch_id: BranchIdDep, category: str | None = Query(None), active_only: bool = Query(False), svc: PackageService = Depends(_svc)):
    return await svc.list_packages(branch_id, category=category, active_only=active_only)


@router.post('', response_model=PackageResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR))])
async def create_package(body: PackageCreateRequest, branch_id: BranchIdDep, svc: PackageService = Depends(_svc)):
    return await svc.create_package(branch_id, body)


@router.put('/{package_id}', response_model=PackageResponse, dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR))])
async def update_package(package_id: UUID, body: PackageUpdateRequest, branch_id: BranchIdDep, svc: PackageService = Depends(_svc)):
    return await svc.update_package(package_id, branch_id, body)


@router.get('/patient-entitlements', response_model=list[PatientPackageResponse], dependencies=[Depends(require_roles(*ALLOWED))])
async def list_patient_packages(branch_id: BranchIdDep, patient_id: UUID | None = Query(None), status: str | None = Query(None), svc: PackageService = Depends(_svc)):
    return await svc.list_patient_packages(branch_id, patient_id=patient_id, status=status)


@router.post('/patient-entitlements', response_model=PatientPackageResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles(*ALLOWED))])
async def purchase_package(body: PatientPackagePurchaseRequest, branch_id: BranchIdDep, svc: PackageService = Depends(_svc)):
    return await svc.purchase_package(branch_id, body)


@router.post('/patient-entitlements/{patient_package_id}/consume', response_model=PatientPackageResponse, dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.DOCTOR))])
async def consume_package_session(patient_package_id: UUID, body: PatientPackageSessionConsumeRequest, branch_id: BranchIdDep, svc: PackageService = Depends(_svc)):
    return await svc.consume_session(patient_package_id, branch_id, body)
