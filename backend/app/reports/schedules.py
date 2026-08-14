"""
Scheduled Report Delivery — CRUD API.

Mounted at /api/v1/reports/schedules (aliased share prefix with the reports
router, but distinct paths so there's no conflict).

Endpoints:
  GET    /reports/schedules            List schedules for current branch
  POST   /reports/schedules            Create
  PATCH  /reports/schedules/{id}       Toggle active / update time / recipients
  DELETE /reports/schedules/{id}       Delete
"""
# Deliberately NOT using ``from __future__ import annotations``: FastAPI
# 0.115's is_body_allowed_for_status_code check evaluates the function's
# return annotation strictly. With PEP 563 mode active, ``-> None``
# becomes the string ``"None"`` and the check no longer recognises it
# as "no body", incorrectly rejecting valid 204 endpoints.
from datetime import datetime
from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User, UserRole
from app.db.models.report_schedule import ReportSchedule
from app.reports.services import REPORT_REGISTRY


router = APIRouter(prefix="/reports/schedules", tags=["reports"])

SessionDep = Annotated[AsyncSession, Depends(get_db)]
BranchDep  = Annotated[UUID,         Depends(get_branch_id)]
UserDep    = Annotated[User,         Depends(get_current_user)]

_MANAGER_ROLES = (UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR)


# ─────────────────────────────────────────────────────────────────────────────
# Schemas
# ─────────────────────────────────────────────────────────────────────────────

class ScheduleCreate(BaseModel):
    report_name: str
    format:      str
    frequency:   str
    send_time:   str = "21:00"
    recipients:  list[EmailStr]

    @field_validator("report_name")
    @classmethod
    def _report_known(cls, v: str) -> str:
        if v not in REPORT_REGISTRY:
            raise ValueError(f"Unknown report_name: {v}")
        return v

    @field_validator("format")
    @classmethod
    def _format_valid(cls, v: str) -> str:
        v = v.upper()
        if v not in ("PDF", "CSV", "XLSX"):
            raise ValueError("format must be PDF, CSV, or XLSX")
        return v

    @field_validator("frequency")
    @classmethod
    def _freq_valid(cls, v: str) -> str:
        v = v.upper()
        if v not in ("DAILY", "WEEKLY", "MONTHLY"):
            raise ValueError("frequency must be DAILY, WEEKLY, or MONTHLY")
        return v

    @field_validator("send_time")
    @classmethod
    def _time_valid(cls, v: str) -> str:
        try:
            h_s, m_s = v.split(":")
            h, m = int(h_s), int(m_s)
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError
        except (ValueError, AttributeError):
            raise ValueError("send_time must be HH:MM 24-hour")
        return f"{h:02d}:{m:02d}"

    @field_validator("recipients")
    @classmethod
    def _has_recipients(cls, v: list) -> list:
        if not v:
            raise ValueError("At least one recipient required")
        return [str(e) for e in v]


class SchedulePatch(BaseModel):
    is_active:  Optional[bool]      = None
    send_time:  Optional[str]       = None
    recipients: Optional[list[EmailStr]] = None
    frequency:  Optional[str]       = None
    format:     Optional[str]       = None

    @field_validator("send_time")
    @classmethod
    def _time_valid(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        return ScheduleCreate._time_valid.__func__(cls, v)  # type: ignore[attr-defined]


def _to_dict(s: ReportSchedule) -> dict:
    return {
        "id":            str(s.id),
        "branch_id":     str(s.branch_id),
        "report_name":   s.report_name,
        "format":        s.format,
        "frequency":     s.frequency,
        "send_time":     s.send_time,
        "recipients":    list(s.recipients or []),
        "is_active":     s.is_active,
        "last_sent_at":  s.last_sent_at.isoformat() if s.last_sent_at else None,
        "last_error":    s.last_error,
        "created_at":    s.created_at.isoformat() if s.created_at else None,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get(
    "",
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR,
                                        UserRole.CASHIER, UserRole.FRONT_DESK,
                                        UserRole.INVENTORY_MGR))],
)
async def list_schedules(session: SessionDep, branch_id: BranchDep) -> dict:
    rows = (
        await session.execute(
            select(ReportSchedule)
            .where(ReportSchedule.branch_id == branch_id)
            .order_by(ReportSchedule.report_name, ReportSchedule.send_time)
        )
    ).scalars().all()
    return {"schedules": [_to_dict(r) for r in rows]}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*_MANAGER_ROLES))],
)
async def create_schedule(
    payload:   ScheduleCreate,
    session:   SessionDep,
    branch_id: BranchDep,
    current:   UserDep,
) -> dict:
    schedule = ReportSchedule(
        branch_id=branch_id,
        created_by_id=current.id,
        report_name=payload.report_name,
        format=payload.format,
        frequency=payload.frequency,
        send_time=payload.send_time,
        recipients=payload.recipients,
        is_active=True,
    )
    session.add(schedule)
    await session.flush()
    await session.refresh(schedule)
    return _to_dict(schedule)


@router.patch(
    "/{schedule_id}",
    dependencies=[Depends(require_roles(*_MANAGER_ROLES))],
)
async def update_schedule(
    schedule_id: UUID,
    payload:     SchedulePatch,
    session:     SessionDep,
    branch_id:   BranchDep,
) -> dict:
    schedule = await session.get(ReportSchedule, schedule_id)
    if not schedule or schedule.branch_id != branch_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND)

    updates = payload.model_dump(exclude_none=True)
    if "format" in updates:
        updates["format"] = updates["format"].upper()
        if updates["format"] not in ("PDF", "CSV", "XLSX"):
            raise HTTPException(422, "Invalid format")
    if "frequency" in updates:
        updates["frequency"] = updates["frequency"].upper()
        if updates["frequency"] not in ("DAILY", "WEEKLY", "MONTHLY"):
            raise HTTPException(422, "Invalid frequency")
    if "recipients" in updates:
        updates["recipients"] = [str(e) for e in updates["recipients"]]

    for k, v in updates.items():
        setattr(schedule, k, v)
    schedule.updated_at = datetime.utcnow()

    await session.flush()
    await session.refresh(schedule)
    return _to_dict(schedule)


@router.delete(
    "/{schedule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_roles(*_MANAGER_ROLES))],
)
async def delete_schedule(
    schedule_id: UUID,
    session:     SessionDep,
    branch_id:   BranchDep,
) -> None:
    schedule = await session.get(ReportSchedule, schedule_id)
    if not schedule or schedule.branch_id != branch_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    await session.execute(
        delete(ReportSchedule).where(ReportSchedule.id == schedule_id)
    )
