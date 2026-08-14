"""
Analytics API Router — /api/v1/analytics  (Step 16)

All endpoints require BRANCH_MGR or SUPER_ADMIN role.
All queries run against existing tables — no analytics-specific tables.

GET /analytics/dashboard            KPI cards + quick lists
GET /analytics/revenue/trend        Daily revenue (last N days)
GET /analytics/appointments/status  Appointment counts by status (today / date)
GET /analytics/appointments/doctor  Appointments per doctor (last 30 days)
GET /analytics/services/mix         Revenue by item type (last 30 days)
GET /analytics/services/top         Top N services by revenue
GET /analytics/patients/retention   New / returning / lapsed counts
GET /analytics/utilisation          Appointment heatmap by DOW × hour
"""
from __future__ import annotations

import datetime
from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, require_roles
from app.db.models.user import UserRole
from app.analytics.service import AnalyticsService
from app.analytics.ad_attribution import AdAttributionAnalytics

router = APIRouter(prefix="/analytics", tags=["Analytics"])

# Allow doctors + managers to view analytics
_ALLOWED = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.DOCTOR]

SessionDep  = Annotated[AsyncSession, Depends(get_db)]
BranchIdDep = Annotated[UUID, Depends(get_branch_id)]


def _svc(session: SessionDep) -> AnalyticsService:
    return AnalyticsService(session)


@router.get("/dashboard", dependencies=[Depends(require_roles(*_ALLOWED))])
async def dashboard_kpis(
    branch_id: BranchIdDep,
    svc: AnalyticsService = Depends(_svc),
) -> dict:
    """All KPI cards for the dashboard — single fast endpoint."""
    return await svc.dashboard_kpis(branch_id)


@router.get("/crm", dependencies=[Depends(require_roles(*_ALLOWED))])
async def crm_summary(
    branch_id: BranchIdDep,
    svc: AnalyticsService = Depends(_svc),
) -> dict:
    """S17-B — month-to-date lead pipeline pulse for the dashboard CRM tile."""
    return await svc.crm_summary(branch_id)


@router.get("/revenue/trend", dependencies=[Depends(require_roles(*_ALLOWED))])
async def revenue_trend(
    branch_id: BranchIdDep,
    days:      int = Query(30, ge=7, le=365),
    svc: AnalyticsService = Depends(_svc),
) -> list[dict]:
    """Daily revenue for the last N days (for line chart)."""
    return await svc.revenue_trend(branch_id, days)


@router.get("/appointments/status", dependencies=[Depends(require_roles(*_ALLOWED))])
async def appointments_by_status(
    branch_id:  BranchIdDep,
    date_value: Optional[str] = Query(None, alias="date"),
    svc: AnalyticsService = Depends(_svc),
) -> list[dict]:
    """Appointment counts by status for a given date (default: today)."""
    target = (
        datetime.date.fromisoformat(date_value)
        if date_value else None
    )
    return await svc.appointments_by_status(branch_id, target)


@router.get("/appointments/doctor", dependencies=[Depends(require_roles(*_ALLOWED))])
async def appointments_by_doctor(
    branch_id: BranchIdDep,
    days:      int = Query(30, ge=7, le=365),
    svc: AnalyticsService = Depends(_svc),
) -> list[dict]:
    """Appointments per doctor over the past N days (for bar chart)."""
    return await svc.appointments_by_doctor(branch_id, days)


@router.get("/services/mix", dependencies=[Depends(require_roles(*_ALLOWED))])
async def service_mix(
    branch_id: BranchIdDep,
    days:      int = Query(30, ge=7, le=365),
    svc: AnalyticsService = Depends(_svc),
) -> list[dict]:
    """Revenue breakdown by service type (for pie chart)."""
    return await svc.service_mix(branch_id, days)


@router.get("/services/top", dependencies=[Depends(require_roles(*_ALLOWED))])
async def top_services(
    branch_id: BranchIdDep,
    limit:     int = Query(10, ge=3, le=25),
    days:      int = Query(30, ge=7, le=365),
    svc: AnalyticsService = Depends(_svc),
) -> list[dict]:
    """Top N services by revenue (for bar chart)."""
    return await svc.top_services(branch_id, limit, days)


@router.get("/patients/retention", dependencies=[Depends(require_roles(*_ALLOWED))])
async def patient_retention(
    branch_id: BranchIdDep,
    svc: AnalyticsService = Depends(_svc),
) -> dict:
    """New / returning / lapsed patient segmentation."""
    return await svc.patient_retention(branch_id)


@router.get("/utilisation", dependencies=[Depends(require_roles(*_ALLOWED))])
async def utilisation_heatmap(
    branch_id: BranchIdDep,
    days:      int = Query(90, ge=14, le=365),
    svc: AnalyticsService = Depends(_svc),
) -> list[dict]:
    """Appointment heatmap — counts by day-of-week × hour."""
    return await svc.utilisation_heatmap(branch_id, days)


# ─── S6: Ad attribution ─────────────────────────────────────────────────────


def _ads_svc(session: SessionDep) -> AdAttributionAnalytics:
    return AdAttributionAnalytics(session)


def _default_window(days: int) -> tuple[datetime.date, datetime.date]:
    """Common helper — end = today, start = today - days. Inclusive."""
    end = datetime.date.today()
    return end - datetime.timedelta(days=days - 1), end


@router.get("/ads/cpl", dependencies=[Depends(require_roles(*_ALLOWED))])
async def ads_cpl(
    branch_id: BranchIdDep,
    days: int = Query(30, ge=1, le=365),
    start: Optional[datetime.date] = Query(None),
    end:   Optional[datetime.date] = Query(None),
    svc: AdAttributionAnalytics = Depends(_ads_svc),
) -> list[dict]:
    """CPL per campaign over a date window.

    Either pass `days` (default 30) for a rolling window, or pass
    `start` and `end` explicitly. Explicit beats rolling.
    """
    if start is None or end is None:
        start, end = _default_window(days)
    return await svc.cpl_by_campaign(start=start, end=end, branch_id=branch_id)


@router.get("/ads/funnel", dependencies=[Depends(require_roles(*_ALLOWED))])
async def ads_funnel(
    branch_id: BranchIdDep,
    days: int = Query(30, ge=1, le=365),
    start: Optional[datetime.date] = Query(None),
    end:   Optional[datetime.date] = Query(None),
    svc: AdAttributionAnalytics = Depends(_ads_svc),
) -> list[dict]:
    """Pipeline funnel grouped by source over a date window."""
    if start is None or end is None:
        start, end = _default_window(days)
    return await svc.funnel_by_source(start=start, end=end, branch_id=branch_id)


@router.get("/ads/roi", dependencies=[Depends(require_roles(*_ALLOWED))])
async def ads_roi(
    branch_id: BranchIdDep,
    days: int = Query(30, ge=1, le=365),
    start: Optional[datetime.date] = Query(None),
    end:   Optional[datetime.date] = Query(None),
    svc: AdAttributionAnalytics = Depends(_ads_svc),
) -> dict:
    """Top-line ROI numbers over a date window."""
    if start is None or end is None:
        start, end = _default_window(days)
    return await svc.roi_summary(start=start, end=end, branch_id=branch_id)
