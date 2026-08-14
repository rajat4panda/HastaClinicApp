"""
Reports API Router — /api/v1/reports  (P4-01, P4-09)

Endpoints:
  GET  /reports/                      List available reports
  POST /reports/{name}/export         Download PDF/CSV/XLSX

Permissions:
  All roles with access to financial data can view. Enforced by
  require_roles() — matching the pattern used in app.accounting.router.
"""
from __future__ import annotations

import datetime
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User, UserRole
from app.reports.base import (
    ExportFormat,
    file_extension,
    get_adapter,
    mime_type,
)
from app.reports.services import REPORT_REGISTRY


router = APIRouter(prefix="/reports", tags=["reports"])

SessionDep = Annotated[AsyncSession, Depends(get_db)]
BranchDep  = Annotated[UUID,         Depends(get_branch_id)]
UserDep    = Annotated[User,         Depends(get_current_user)]

# Roles allowed to view reports (matches accounting router conventions)
_REPORT_ROLES = (
    UserRole.SUPER_ADMIN,
    UserRole.BRANCH_MGR,
    UserRole.CASHIER,
    UserRole.FRONT_DESK,
    UserRole.INVENTORY_MGR,
)


@router.get("/", dependencies=[Depends(require_roles(*_REPORT_ROLES))])
async def list_reports() -> dict:
    """Return the catalogue of available reports."""
    return {
        "reports": [
            {"name": name, "title": svc.title}
            for name, svc in REPORT_REGISTRY.items()
        ]
    }


@router.post(
    "/{report_name}/export",
    dependencies=[Depends(require_roles(*_REPORT_ROLES))],
    responses={
        200: {"description": "Binary file — PDF, CSV, or XLSX"},
        404: {"description": "Unknown report name"},
        422: {"description": "Invalid date range or format"},
    },
)
async def export_report(
    report_name: str,
    branch_id:   BranchDep,
    session:     SessionDep,
    fmt:       ExportFormat = Query(ExportFormat.PDF, alias="format"),
    date_from: date         = Query(..., description="Start date (YYYY-MM-DD)"),
    date_to:   date         = Query(..., description="End date (YYYY-MM-DD)"),
):
    svc = REPORT_REGISTRY.get(report_name)
    if not svc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown report '{report_name}'. Available: {list(REPORT_REGISTRY)}",
        )

    if date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="date_from must be on or before date_to",
        )

    try:
        result = await svc.run(
            session=session,
            branch_id=branch_id,
            date_from=date_from,
            date_to=date_to,
        )
    except Exception as exc:
        # Log and surface as 500; individual report bugs shouldn't leak SQL errors
        import logging
        logging.getLogger("app.reports").exception("Report %s failed", report_name)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Report generation failed: {type(exc).__name__}",
        )

    adapter = get_adapter(fmt)
    try:
        payload = adapter.render(result)
    except Exception as exc:
        import logging
        logging.getLogger("app.reports").exception("Export render failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Export rendering failed: {type(exc).__name__}",
        )

    filename = f"{report_name}_{date_from}_{date_to}.{file_extension(fmt)}"
    return Response(
        content=payload,
        media_type=mime_type(fmt),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
