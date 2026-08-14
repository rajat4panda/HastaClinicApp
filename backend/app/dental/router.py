from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User, UserRole

from .schemas import CreateDentalCourseRequest, DentalCourseResponse, UpdateDentalCourseStatusRequest, UpdateMilestoneStatusRequest
from .service import DentalService

router = APIRouter(prefix="/dental", tags=["Dental"])
SessionDep = Annotated[AsyncSession, Depends(get_db)]
BranchIdDep = Annotated[UUID, Depends(get_branch_id)]
CurrentUser = Annotated[User, Depends(get_current_user)]

_ALLOWED = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.DOCTOR, UserRole.FRONT_DESK]


def _svc(session: SessionDep) -> DentalService:
    return DentalService(session)


@router.get('/courses', response_model=list[DentalCourseResponse], dependencies=[Depends(require_roles(*_ALLOWED))])
async def list_courses(branch_id: BranchIdDep, patient_id: UUID | None = Query(None), status: str | None = Query(None), svc: DentalService = Depends(_svc)):
    return await svc.list_courses(branch_id, patient_id, status)


@router.post('/courses', response_model=DentalCourseResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles(*_ALLOWED))])
async def create_course(body: CreateDentalCourseRequest, branch_id: BranchIdDep, current_user: CurrentUser, svc: DentalService = Depends(_svc)):
    return await svc.create_course(branch_id, body, current_user)


@router.get('/courses/{course_id}', response_model=DentalCourseResponse, dependencies=[Depends(require_roles(*_ALLOWED))])
async def get_course(course_id: UUID, branch_id: BranchIdDep, svc: DentalService = Depends(_svc)):
    return await svc.get_course(course_id, branch_id)


@router.put('/courses/{course_id}', response_model=DentalCourseResponse, dependencies=[Depends(require_roles(*_ALLOWED))])
async def update_course(course_id: UUID, body: CreateDentalCourseRequest, branch_id: BranchIdDep, current_user: CurrentUser, svc: DentalService = Depends(_svc)):
    return await svc.update_course(course_id, branch_id, body, current_user)


@router.patch('/courses/{course_id}/status', response_model=DentalCourseResponse, dependencies=[Depends(require_roles(*_ALLOWED))])
async def update_course_status(course_id: UUID, body: UpdateDentalCourseStatusRequest, branch_id: BranchIdDep, svc: DentalService = Depends(_svc)):
    return await svc.update_course_status(course_id, branch_id, body)


@router.patch('/courses/{course_id}/milestones/{milestone_id}', response_model=DentalCourseResponse, dependencies=[Depends(require_roles(*_ALLOWED))])
async def update_milestone_status(course_id: UUID, milestone_id: int, body: UpdateMilestoneStatusRequest, branch_id: BranchIdDep, svc: DentalService = Depends(_svc)):
    return await svc.update_milestone_status(course_id, milestone_id, branch_id, body)
