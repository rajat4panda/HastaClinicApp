"""
Staff API Router — /api/v1/staff

GET    /staff                         List staff for current branch
GET    /staff/{id}                    Staff member detail + schedule
PATCH  /staff/{id}                    Update staff member (name, phone, active)
GET    /staff/{id}/availability       Availability for a specific date
PUT    /staff/{id}/schedule           Upsert weekly schedule

GET    /staff/rooms                   List rooms
POST   /staff/rooms                   Create room
PATCH  /staff/rooms/{id}              Update room

GET    /staff/equipment               List equipment
POST   /staff/equipment               Create equipment item
PATCH  /staff/equipment/{id}          Update equipment item

GET    /staff/leaves                  List leaves (filterable by user, date range)
POST   /staff/leaves                  Create leave entry
PATCH  /staff/leaves/{id}/approve     Approve / reject leave
DELETE /staff/leaves/{id}             Delete leave entry
"""
from __future__ import annotations

import datetime
from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User, UserRole
from app.staff.schemas import (
    EquipmentCreate, EquipmentResponse, EquipmentUpdate,
    RoomCreate, RoomResponse, RoomUpdate,
    StaffAvailabilityResponse, StaffLeaveCreate, StaffLeaveResponse,
    StaffLeaveApprove, StaffMemberResponse, StaffMemberUpdate,
    StaffScheduleResponse, StaffScheduleUpsert,
)
from app.staff.service import StaffService

router = APIRouter(prefix="/staff", tags=["Staff & Resources"])

_ADMIN_ROLES  = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR]
_ALL_ROLES    = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.DOCTOR,
                 UserRole.FRONT_DESK, UserRole.CASHIER, UserRole.INVENTORY_MGR]

SessionDep  = Annotated[AsyncSession, Depends(get_db)]
BranchIdDep = Annotated[UUID, Depends(get_branch_id)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _svc(session: SessionDep) -> StaffService:
    return StaffService(session)


# ── Staff members ──────────────────────────────────────────────────────────────

@router.get(
    "",
    response_model=list[StaffMemberResponse],
    dependencies=[Depends(require_roles(*_ALL_ROLES))],
)
async def list_staff(
    branch_id: BranchIdDep,
    role:      Optional[str] = Query(None, description="Filter by role"),
    svc:       StaffService  = Depends(_svc),
) -> list[StaffMemberResponse]:
    return await svc.list_staff(branch_id, role=role)


# ── Rooms ──────────────────────────────────────────────────────────────────────

@router.get(
    "/rooms",
    response_model=list[RoomResponse],
    dependencies=[Depends(require_roles(*_ALL_ROLES))],
)
async def list_rooms(
    branch_id: BranchIdDep,
    svc:       StaffService = Depends(_svc),
) -> list[RoomResponse]:
    return await svc.list_rooms(branch_id)


@router.post(
    "/rooms",
    response_model=RoomResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*_ADMIN_ROLES))],
)
async def create_room(
    body:      RoomCreate,
    branch_id: BranchIdDep,
    svc:       StaffService = Depends(_svc),
) -> RoomResponse:
    return await svc.create_room(branch_id, body)


@router.patch(
    "/rooms/{room_id}",
    response_model=RoomResponse,
    dependencies=[Depends(require_roles(*_ADMIN_ROLES))],
)
async def update_room(
    room_id:   UUID,
    body:      RoomUpdate,
    branch_id: BranchIdDep,
    svc:       StaffService = Depends(_svc),
) -> RoomResponse:
    return await svc.update_room(room_id, branch_id, body)


# ── Equipment ──────────────────────────────────────────────────────────────────

@router.get(
    "/equipment",
    response_model=list[EquipmentResponse],
    dependencies=[Depends(require_roles(*_ALL_ROLES))],
)
async def list_equipment(
    branch_id: BranchIdDep,
    svc:       StaffService = Depends(_svc),
) -> list[EquipmentResponse]:
    return await svc.list_equipment(branch_id)


@router.post(
    "/equipment",
    response_model=EquipmentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*_ADMIN_ROLES))],
)
async def create_equipment(
    body:      EquipmentCreate,
    branch_id: BranchIdDep,
    svc:       StaffService = Depends(_svc),
) -> EquipmentResponse:
    return await svc.create_equipment(branch_id, body)


@router.patch(
    "/equipment/{equip_id}",
    response_model=EquipmentResponse,
    dependencies=[Depends(require_roles(*_ADMIN_ROLES))],
)
async def update_equipment(
    equip_id:  UUID,
    body:      EquipmentUpdate,
    branch_id: BranchIdDep,
    svc:       StaffService = Depends(_svc),
) -> EquipmentResponse:
    return await svc.update_equipment(equip_id, branch_id, body)


# ── Leaves ─────────────────────────────────────────────────────────────────────

@router.get(
    "/leaves",
    response_model=list[StaffLeaveResponse],
    dependencies=[Depends(require_roles(*_ALL_ROLES))],
)
async def list_leaves(
    branch_id: BranchIdDep,
    user_id:   Optional[UUID]          = Query(None),
    from_date: Optional[datetime.date] = Query(None),
    to_date:   Optional[datetime.date] = Query(None),
    svc:       StaffService            = Depends(_svc),
) -> list[StaffLeaveResponse]:
    return await svc.list_leaves(branch_id, user_id, from_date, to_date)


@router.post(
    "/leaves",
    response_model=StaffLeaveResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*_ADMIN_ROLES))],
)
async def create_leave(
    body:      StaffLeaveCreate,
    branch_id: BranchIdDep,
    svc:       StaffService     = Depends(_svc),
) -> StaffLeaveResponse:
    return await svc.create_leave(branch_id, body)


@router.patch(
    "/leaves/{leave_id}/approve",
    response_model=StaffLeaveResponse,
    dependencies=[Depends(require_roles(*_ADMIN_ROLES))],
)
async def approve_leave(
    leave_id:     UUID,
    body:         StaffLeaveApprove,
    branch_id:    BranchIdDep,
    current_user: CurrentUser,
    svc:          StaffService = Depends(_svc),
) -> StaffLeaveResponse:
    return await svc.approve_leave(leave_id, branch_id, body.approved, current_user.id)


@router.delete(
    "/leaves/{leave_id}",
    dependencies=[Depends(require_roles(*_ADMIN_ROLES))],
)
async def delete_leave(
    leave_id:  UUID,
    branch_id: BranchIdDep,
    svc:       StaffService = Depends(_svc),
) -> Response:
    await svc.delete_leave(leave_id, branch_id)
    return Response(status_code=204)


# ── Staff member detail (dynamic /{user_id} routes — must be declared LAST so
# ──   FastAPI doesn't match /staff/rooms, /staff/equipment, /staff/leaves
# ──   against /{user_id} and try to parse "rooms" as a UUID) ──────────────────

@router.get(
    "/{user_id}",
    response_model=StaffMemberResponse,
    dependencies=[Depends(require_roles(*_ALL_ROLES))],
)
async def get_staff_member(
    user_id:   UUID,
    branch_id: BranchIdDep,
    svc:       StaffService = Depends(_svc),
) -> StaffMemberResponse:
    return await svc.get_staff_member(user_id, branch_id)


@router.patch(
    "/{user_id}",
    response_model=StaffMemberResponse,
    dependencies=[Depends(require_roles(*_ADMIN_ROLES))],
)
async def update_staff_member(
    user_id:   UUID,
    body:      StaffMemberUpdate,
    branch_id: BranchIdDep,
    svc:       StaffService = Depends(_svc),
) -> StaffMemberResponse:
    return await svc.update_staff_member(user_id, branch_id, body)


@router.get(
    "/{user_id}/availability",
    response_model=StaffAvailabilityResponse,
    dependencies=[Depends(require_roles(*_ALL_ROLES))],
)
async def get_availability(
    user_id:   UUID,
    branch_id: BranchIdDep,
    date:      datetime.date = Query(..., description="YYYY-MM-DD"),
    svc:       StaffService  = Depends(_svc),
) -> StaffAvailabilityResponse:
    return await svc.get_availability(branch_id, user_id, date)


@router.get(
    "/{user_id}/schedule",
    response_model=list[StaffScheduleResponse],
    dependencies=[Depends(require_roles(*_ALL_ROLES))],
)
async def get_schedule(
    user_id:   UUID,
    branch_id: BranchIdDep,
    svc:       StaffService = Depends(_svc),
) -> list[StaffScheduleResponse]:
    return await svc.get_schedules(user_id, branch_id)


@router.put(
    "/{user_id}/schedule",
    response_model=list[StaffScheduleResponse],
    dependencies=[Depends(require_roles(*_ADMIN_ROLES))],
)
async def upsert_schedule(
    user_id:   UUID,
    body:      StaffScheduleUpsert,
    branch_id: BranchIdDep,
    svc:       StaffService = Depends(_svc),
) -> list[StaffScheduleResponse]:
    return await svc.upsert_schedules(user_id, branch_id, body)
