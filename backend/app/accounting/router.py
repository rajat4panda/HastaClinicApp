"""
Accounting API Router — /api/v1/accounting  (Step 14)

Static paths before dynamic routes (no /{id} paths here):

GET  /accounting/dsr                   Daily Sales Report
GET  /accounting/gst-summary           Monthly GST breakdown
GET  /accounting/pl                    P&L for date range
GET  /accounting/chart-of-accounts     Static COA listing
GET  /accounting/journals              Journal ledger
POST /accounting/journals              Create manual journal entry
GET  /accounting/trial-balance         Trial balance at end of month
GET  /accounting/periods               List accounting periods
POST /accounting/periods/close         Close a month
"""
from __future__ import annotations

import datetime
from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response as FastAPIResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User, UserRole
from app.db.models.accounting import CHART_OF_ACCOUNTS
from app.accounting.service import AccountingService, get_dsr, get_gst_summary, get_pl

router = APIRouter(prefix="/accounting", tags=["Accounting"])

_ADMIN = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR]
_ALL   = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.CASHIER, UserRole.FRONT_DESK]

SessionDep  = Annotated[AsyncSession, Depends(get_db)]
BranchIdDep = Annotated[UUID, Depends(get_branch_id)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _svc(session: SessionDep) -> AccountingService:
    return AccountingService(session)


# ── Reports ───────────────────────────────────────────────────────────────────

@router.get("/dsr", dependencies=[Depends(require_roles(*_ALL))])
async def daily_sales_report(
    branch_id:  BranchIdDep,
    session:    SessionDep,
    date_value: str = Query(default=None, alias="date"),
) -> dict:
    """Daily Sales Report — collections, invoices, GST, appointments."""
    report_date = (datetime.date.fromisoformat(date_value)
                   if date_value else datetime.date.today())
    return await get_dsr(session, branch_id, report_date)


@router.get("/dsr/pdf", dependencies=[Depends(require_roles(*_ALL))])
async def daily_sales_report_pdf(
    branch_id:  BranchIdDep,
    session:    SessionDep,
    date_value: str = Query(default=None, alias="date"),
) -> FastAPIResponse:
    """Download DSR as a PDF file (WeasyPrint)."""
    from app.accounting.pdf import generate_dsr_pdf
    report_date = (datetime.date.fromisoformat(date_value)
                   if date_value else datetime.date.today())
    dsr_data  = await get_dsr(session, branch_id, report_date)
    pdf_bytes = generate_dsr_pdf(dsr_data, branch_name="HASTA Clinic")
    filename  = f"DSR_{report_date.isoformat()}.pdf"
    return FastAPIResponse(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/gst-summary", dependencies=[Depends(require_roles(*_ALL))])
async def gst_summary(
    branch_id: BranchIdDep,
    session:   SessionDep,
    year:  int = Query(default=None),
    month: int = Query(default=None),
) -> dict:
    """Monthly GST breakdown by rate — for GSTR filing."""
    today = datetime.date.today()
    y = year  or today.year
    m = month or today.month
    return await get_gst_summary(session, branch_id, y, m)


@router.get("/pl", dependencies=[Depends(require_roles(*_ADMIN))])
async def profit_and_loss(
    branch_id:  BranchIdDep,
    session:    SessionDep,
    from_date:  str = Query(alias="from"),
    to_date:    str = Query(alias="to"),
) -> dict:
    """Simple P&L — revenue, GST, COGS from GRN, gross profit."""
    return await get_pl(
        session, branch_id,
        datetime.date.fromisoformat(from_date),
        datetime.date.fromisoformat(to_date),
    )


# ── Chart of Accounts ─────────────────────────────────────────────────────────

@router.get("/chart-of-accounts",
            dependencies=[Depends(require_roles(*_ADMIN))])
async def chart_of_accounts() -> list[dict]:
    return [
        {"code": code, "name": name, "type": atype}
        for code, (name, atype) in sorted(CHART_OF_ACCOUNTS.items())
    ]


# ── Journal Entries ───────────────────────────────────────────────────────────

class JournalLinePayload:
    pass  # defined inline below via Pydantic-free dict validation


from pydantic import BaseModel

class JournalLineIn(BaseModel):
    account_code: str
    account_name: Optional[str] = None
    account_type: Optional[str] = None
    debit:        float = 0.0
    credit:       float = 0.0
    description:  Optional[str] = None
    gst_rate:     Optional[float] = None
    tax_type:     Optional[str] = None


class JournalEntryIn(BaseModel):
    entry_date:   str                     # YYYY-MM-DD
    description:  str
    lines:        list[JournalLineIn]
    notes:        Optional[str] = None


@router.get("/journals", dependencies=[Depends(require_roles(*_ADMIN))])
async def list_journals(
    branch_id:  BranchIdDep,
    from_date:  Optional[str] = Query(None, alias="from"),
    to_date:    Optional[str] = Query(None, alias="to"),
    entry_type: Optional[str] = Query(None),
    limit:      int           = Query(100, ge=1, le=500),
    svc: AccountingService = Depends(_svc),
) -> list[dict]:
    fd = datetime.date.fromisoformat(from_date) if from_date else None
    td = datetime.date.fromisoformat(to_date)   if to_date   else None
    return await svc.list_journals(branch_id, fd, td, entry_type, limit)


@router.post("/journals", dependencies=[Depends(require_roles(*_ADMIN))])
async def create_journal_entry(
    body:         JournalEntryIn,
    branch_id:    BranchIdDep,
    current_user: CurrentUser,
    svc: AccountingService = Depends(_svc),
) -> dict:
    return await svc.create_journal(
        branch_id=branch_id,
        entry_date=datetime.date.fromisoformat(body.entry_date),
        description=body.description,
        lines=[l.model_dump() for l in body.lines],
        user_id=current_user.id,
        notes=body.notes,
    )


# ── Trial balance ─────────────────────────────────────────────────────────────

@router.get("/trial-balance", dependencies=[Depends(require_roles(*_ADMIN))])
async def trial_balance(
    branch_id: BranchIdDep,
    year:  int = Query(default=None),
    month: int = Query(default=None),
    svc: AccountingService = Depends(_svc),
) -> list[dict]:
    today = datetime.date.today()
    y = year  or today.year
    m = month or today.month
    return await svc.get_trial_balance(branch_id, y, m)


# ── Accounting periods ────────────────────────────────────────────────────────

class ClosePeriodIn(BaseModel):
    year:  int
    month: int
    notes: Optional[str] = None


@router.get("/periods", dependencies=[Depends(require_roles(*_ADMIN))])
async def list_periods(
    branch_id: BranchIdDep,
    svc: AccountingService = Depends(_svc),
) -> list[dict]:
    return await svc.list_periods(branch_id)


@router.post("/periods/close", dependencies=[Depends(require_roles(*_ADMIN))])
async def close_period(
    body:         ClosePeriodIn,
    branch_id:    BranchIdDep,
    current_user: CurrentUser,
    svc: AccountingService = Depends(_svc),
) -> dict:
    return await svc.close_period(branch_id, body.year, body.month, current_user.id)
