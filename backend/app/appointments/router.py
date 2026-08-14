"""
Appointments API Router — /api/v1/appointments

POST   /                         Book new appointment
GET    /                         List / filter appointments
GET    /queue                    Queue board for today (or given date)
GET    /{id}                     Appointment detail
PATCH  /{id}/status              Transition status (state machine)
POST   /{id}/reschedule          Reschedule to new slot
"""
from __future__ import annotations

import datetime
from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.core.redis_client import get_redis
from app.db.models.user import User, UserRole
from app.appointments.schemas import (
    AppointmentCreateRequest,
    AppointmentListResponse,
    AppointmentResponse,
    QueueBoardResponse,
    RescheduleRequest,
    StatusTransitionRequest,
    AssignDoctorRequest,
    CheckInRequest,
    StartConsultationResponse,
    DoctorOption,
)
from app.appointments.service import AppointmentService

router = APIRouter(prefix="/appointments", tags=["Appointments"])

# ── Role sets ─────────────────────────────────────────────────────────────────
_ALL_CLINICAL   = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.DOCTOR,
                   UserRole.FRONT_DESK, UserRole.CASHIER]
_BOOKING_ROLES  = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.FRONT_DESK]
_DOCTOR_ROLES   = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.DOCTOR]

# ── Dependencies ──────────────────────────────────────────────────────────────
SessionDep  = Annotated[AsyncSession, Depends(get_db)]
RedisDep    = Annotated[Redis,         Depends(get_redis)]
BranchIdDep = Annotated[UUID,          Depends(get_branch_id)]
CurrentUser = Annotated[User,          Depends(get_current_user)]


def _svc(session: SessionDep, redis: RedisDep) -> AppointmentService:
    return AppointmentService(session, redis)


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post(
    "/",
    response_model=AppointmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Book a new appointment",
    dependencies=[Depends(require_roles(*_BOOKING_ROLES))],
)
async def book_appointment(
    body:      AppointmentCreateRequest,
    branch_id: BranchIdDep,
    svc:       AppointmentService = Depends(_svc),
) -> AppointmentResponse:
    """
    Books a slot with conflict check + Redis slot lock.
    Assigns a queue token automatically.
    """
    return await svc.book(branch_id=branch_id, data=body)


@router.get(
    "/",
    response_model=AppointmentListResponse,
    summary="List appointments with filters",
    dependencies=[Depends(require_roles(*_ALL_CLINICAL))],
)
async def list_appointments(
    branch_id:  BranchIdDep,
    date:       Optional[datetime.date] = Query(None, description="Exact date — overrides range when set"),
    date_from:  Optional[datetime.date] = Query(None, description="Range start (inclusive); ignored if `date` is set"),
    date_to:    Optional[datetime.date] = Query(None, description="Range end (inclusive); ignored if `date` is set"),
    doctor_id:  Optional[UUID]          = Query(None),
    patient_id: Optional[UUID]          = Query(None),
    appt_status: Optional[str]          = Query(None, alias="status"),
    page:       int                     = Query(1, ge=1),
    # Range queries can return ~30+ rows × ~12 doctors × N days; bumped
    # cap from 100 → 500 so the calendar grid loads in one round-trip.
    page_size:  int                     = Query(20, ge=1, le=500),
    svc:        AppointmentService      = Depends(_svc),
) -> AppointmentListResponse:
    return await svc.list_appointments(
        branch_id=branch_id,
        page=page,
        page_size=page_size,
        date=date,
        date_from=date_from,
        date_to=date_to,
        doctor_id=doctor_id,
        patient_id=patient_id,
        status=appt_status,
    )


@router.get(
    "/doctors",
    response_model=list[DoctorOption],
    summary="List active doctors for current branch",
    dependencies=[Depends(require_roles(*_ALL_CLINICAL))],
)
async def list_doctors(
    branch_id: BranchIdDep,
    svc: AppointmentService = Depends(_svc),
) -> list[DoctorOption]:
    items = await svc.list_doctors(branch_id)
    return [DoctorOption(**item) for item in items]


@router.get(
    "/queue",
    response_model=QueueBoardResponse,
    summary="Live queue board for a branch",
    dependencies=[Depends(require_roles(*_ALL_CLINICAL))],
)
async def get_queue(
    branch_id: BranchIdDep,
    date:      Optional[datetime.date] = Query(None, description="Defaults to today"),
    svc:       AppointmentService      = Depends(_svc),
) -> QueueBoardResponse:
    return await svc.get_queue(branch_id=branch_id, date=date)


@router.get(
    "/{appt_id}",
    response_model=AppointmentResponse,
    summary="Get appointment detail",
    dependencies=[Depends(require_roles(*_ALL_CLINICAL))],
)
async def get_appointment(
    appt_id:   UUID,
    branch_id: BranchIdDep,
    svc:       AppointmentService = Depends(_svc),
) -> AppointmentResponse:
    return await svc.get_appointment(appt_id, branch_id=branch_id)



@router.post(
    "/{appt_id}/assign-doctor",
    response_model=AppointmentResponse,
    summary="Assign doctor to appointment",
    dependencies=[Depends(require_roles(*_BOOKING_ROLES))],
)
async def assign_doctor(
    appt_id: UUID,
    body: AssignDoctorRequest,
    branch_id: BranchIdDep,
    svc: AppointmentService = Depends(_svc),
) -> AppointmentResponse:
    return await svc.assign_doctor(appt_id, branch_id=branch_id, data=body)


@router.post(
    "/{appt_id}/check-in",
    response_model=AppointmentResponse,
    summary="Check in patient for appointment",
    dependencies=[Depends(require_roles(*_BOOKING_ROLES))],
)
async def check_in_appointment(
    appt_id: UUID,
    body: CheckInRequest,
    branch_id: BranchIdDep,
    current_user: CurrentUser,
    svc: AppointmentService = Depends(_svc),
) -> AppointmentResponse:
    return await svc.check_in(appt_id, branch_id=branch_id, data=body, current_user=current_user)


@router.post(
    "/{appt_id}/start-consultation",
    response_model=StartConsultationResponse,
    summary="Start consultation from checked-in appointment",
    dependencies=[Depends(require_roles(*_DOCTOR_ROLES))],
)
async def start_consultation(
    appt_id: UUID,
    branch_id: BranchIdDep,
    current_user: CurrentUser,
    svc: AppointmentService = Depends(_svc),
) -> StartConsultationResponse:
    return await svc.start_consultation(appt_id, branch_id=branch_id, current_user=current_user)


@router.patch(
    "/{appt_id}/status",
    response_model=AppointmentResponse,
    summary="Transition appointment status (state machine)",
    dependencies=[Depends(require_roles(*_ALL_CLINICAL))],
)
async def transition_status(
    appt_id:   UUID,
    body:      StatusTransitionRequest,
    branch_id: BranchIdDep,
    svc:       AppointmentService = Depends(_svc),
) -> AppointmentResponse:
    """
    Enforces the 7-state machine:
    BOOKED → CONFIRMED → CHECKED_IN → IN_PROGRESS → COMPLETED
                       ↘ CANCELLED | NO_SHOW
    """
    return await svc.transition_status(appt_id, branch_id=branch_id, data=body)


@router.post(
    "/{appt_id}/reschedule",
    response_model=AppointmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Reschedule to a new slot",
    dependencies=[Depends(require_roles(*_BOOKING_ROLES))],
)
async def reschedule_appointment(
    appt_id:   UUID,
    body:      RescheduleRequest,
    branch_id: BranchIdDep,
    svc:       AppointmentService = Depends(_svc),
) -> AppointmentResponse:
    """
    Cancels the original appointment and creates a new one linked via
    rescheduled_from. New slot gets conflict check + fresh queue token.
    """
    return await svc.reschedule(appt_id, branch_id=branch_id, data=body)
