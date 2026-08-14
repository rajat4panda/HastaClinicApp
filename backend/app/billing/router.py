"""
Billing API Router — Step 10 additions.

This file REPLACES backend/app/billing/router.py.
It keeps all existing endpoints unchanged and appends 5 new POS endpoints:

  POST /invoices/{id}/apply-gift-card    Apply gift card discount to draft invoice
  POST /invoices/{id}/apply-promo        Apply promo code discount to draft invoice
  POST /invoices/{id}/credit-note        Create credit note against paid invoice
  POST /pos/checkout                     Quick POS: create+finalize+pay in one call
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, get_current_user, require_roles
from app.db.models.user import User, UserRole

from .schemas import (
    CancelInvoiceRequest,
    CreateInvoiceFromEncounterRequest,
    CreateInvoiceRequest,
    DayReconciliationSummary,
    FinanceExceptionResponse,
    InvoiceListResponse,
    InvoiceResponse,
    PaymentRequest,
    PaymentResponse,
    PaymentTransactionListResponse,
    PdfInfoResponse,
    ReconciliationCloseRequest,
    UpdateInvoiceRequest,
)
from .pos_schemas import (
    ApplyGiftCardRequest, ApplyPromoCodeRequest, ApplyWalletResponse,
    CreditNoteRequest, CreditNoteResponse,
    QuickPOSRequest, QuickPOSResponse,
)
from .service import BillingService
from .pos_service import (
    apply_gift_card, apply_promo_code,
    create_credit_note, quick_pos_checkout,
)

router = APIRouter(tags=["Billing"])

_ALLOWED     = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.DOCTOR, UserRole.FRONT_DESK, UserRole.CASHIER]
_PAY_ALLOWED = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR, UserRole.CASHIER, UserRole.FRONT_DESK]

SessionDep  = Annotated[AsyncSession, Depends(get_db)]
BranchIdDep = Annotated[UUID, Depends(get_branch_id)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _svc(session: SessionDep) -> BillingService:
    return BillingService(session)


# ══════════════════════════════════════════════════════════════════════════════
# EXISTING ENDPOINTS (unchanged)
# ══════════════════════════════════════════════════════════════════════════════

@router.post('/invoices', response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_roles(*_ALLOWED))])
async def create_invoice(body: CreateInvoiceRequest, branch_id: BranchIdDep, svc: BillingService = Depends(_svc)):
    return await svc.create_invoice(branch_id, body)


@router.post('/invoices/from-encounter/{encounter_id}', response_model=InvoiceResponse,
             status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles(*_ALLOWED))])
async def create_invoice_from_encounter(encounter_id: UUID, body: CreateInvoiceFromEncounterRequest,
                                        branch_id: BranchIdDep, svc: BillingService = Depends(_svc)):
    return await svc.create_invoice_from_encounter(encounter_id, branch_id, body)


@router.get('/invoices', response_model=InvoiceListResponse, dependencies=[Depends(require_roles(*_ALLOWED))])
async def list_invoices(branch_id: BranchIdDep, page: int = Query(1, ge=1),
                        page_size: int = Query(20, ge=1, le=100),
                        search: str | None = Query(None),
                        inv_status: str | None = Query(None, alias='status'),
                        svc: BillingService = Depends(_svc)):
    return await svc.list_invoices(branch_id, page=page, page_size=page_size, search=search, status=inv_status)


@router.get('/invoices/{invoice_id}', response_model=InvoiceResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def get_invoice(invoice_id: UUID, branch_id: BranchIdDep, svc: BillingService = Depends(_svc)):
    return await svc.get_invoice(invoice_id, branch_id)


@router.get('/invoices/{invoice_id}/pdf', response_model=PdfInfoResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def get_invoice_pdf(invoice_id: UUID, branch_id: BranchIdDep, svc: BillingService = Depends(_svc)):
    return await svc.get_invoice_pdf_info(invoice_id, branch_id)


@router.put('/invoices/{invoice_id}', response_model=InvoiceResponse,
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def update_invoice(invoice_id: UUID, body: UpdateInvoiceRequest,
                         branch_id: BranchIdDep, svc: BillingService = Depends(_svc)):
    return await svc.update_invoice(invoice_id, branch_id, body)


@router.post('/invoices/{invoice_id}/finalize', response_model=InvoiceResponse,
             dependencies=[Depends(require_roles(*_PAY_ALLOWED))])
async def finalize_invoice(invoice_id: UUID, branch_id: BranchIdDep, svc: BillingService = Depends(_svc)):
    return await svc.finalize_invoice(invoice_id, branch_id)


@router.post('/invoices/{invoice_id}/share', status_code=202,
             dependencies=[Depends(require_roles(*_PAY_ALLOWED))])
async def share_invoice(invoice_id: UUID, branch_id: BranchIdDep, svc: BillingService = Depends(_svc)):
    """P3-14 — Enqueue WhatsApp invoice delivery. Returns 202 Accepted immediately."""
    return await svc.share_invoice(invoice_id, branch_id)


@router.get('/invoices/{invoice_id}/pdf-file',
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def serve_invoice_pdf(invoice_id: UUID, branch_id: BranchIdDep, svc: BillingService = Depends(_svc)):
    """P3-13 — Stream the generated PDF from local uploads directory."""
    from fastapi.responses import FileResponse
    import os
    invoice = await svc.repo.get_invoice(invoice_id, branch_id)
    if not invoice:
        from fastapi import HTTPException as FHE
        raise FHE(status_code=404, detail='Invoice not found')
    pdf_path = f"/app/uploads/invoices/{invoice_id}.pdf"
    if not os.path.exists(pdf_path):
        from fastapi import HTTPException as FHE
        raise FHE(status_code=404, detail='PDF not yet generated. Try again in a few seconds.')
    filename = f"invoice-{invoice.invoice_number.replace('/', '-')}.pdf"
    return FileResponse(pdf_path, media_type='application/pdf', filename=filename)


@router.post('/invoices/{invoice_id}/cancel', response_model=InvoiceResponse,
             dependencies=[Depends(require_roles(*_PAY_ALLOWED))])
async def cancel_invoice(invoice_id: UUID, body: CancelInvoiceRequest,
                         branch_id: BranchIdDep, svc: BillingService = Depends(_svc)):
    return await svc.cancel_invoice(invoice_id, branch_id, body)


@router.post('/invoices/{invoice_id}/payments', response_model=PaymentResponse,
             status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles(*_PAY_ALLOWED))])
async def record_payment(invoice_id: UUID, body: PaymentRequest, branch_id: BranchIdDep,
                         current_user: CurrentUser, svc: BillingService = Depends(_svc)):
    return await svc.record_payment(invoice_id, branch_id, body, current_user)


@router.get('/invoices/{invoice_id}/payments', response_model=list[PaymentResponse],
            dependencies=[Depends(require_roles(*_ALLOWED))])
async def list_invoice_payments(invoice_id: UUID, branch_id: BranchIdDep, svc: BillingService = Depends(_svc)):
    return await svc.list_payments(invoice_id, branch_id)


@router.get('/payments/transactions', response_model=PaymentTransactionListResponse,
            dependencies=[Depends(require_roles(*_PAY_ALLOWED))])
async def list_payment_transactions(branch_id: BranchIdDep,
                                    date_value: str | None = Query(None, alias='date'),
                                    payment_method: str | None = Query(None),
                                    status_value: str | None = Query(None, alias='status'),
                                    page: int = Query(1, ge=1),
                                    page_size: int = Query(20, ge=1, le=100),
                                    svc: BillingService = Depends(_svc)):
    recon_date = date.fromisoformat(date_value) if date_value else datetime.now(timezone.utc).date()
    return await svc.list_payment_transactions(branch_id, recon_date, page=page, page_size=page_size,
                                               payment_method=payment_method, status=status_value)


@router.get('/payments/reconciliation/summary', response_model=DayReconciliationSummary,
            dependencies=[Depends(require_roles(*_PAY_ALLOWED))])
async def payment_reconciliation_summary(branch_id: BranchIdDep,
                                         date_value: str | None = Query(None, alias='date'),
                                         svc: BillingService = Depends(_svc)):
    recon_date = date.fromisoformat(date_value) if date_value else datetime.now(timezone.utc).date()
    return await svc.get_day_reconciliation_summary(branch_id, recon_date)


@router.get('/payments/reconciliation/exceptions', response_model=list[FinanceExceptionResponse],
            dependencies=[Depends(require_roles(*_PAY_ALLOWED))])
async def payment_reconciliation_exceptions(branch_id: BranchIdDep,
                                            date_value: str | None = Query(None, alias='date'),
                                            svc: BillingService = Depends(_svc)):
    recon_date = date.fromisoformat(date_value) if date_value else datetime.now(timezone.utc).date()
    return await svc.list_finance_exceptions(branch_id, recon_date)


@router.post('/payments/reconciliation/close', response_model=DayReconciliationSummary,
             dependencies=[Depends(require_roles(*_PAY_ALLOWED))])
async def close_payment_reconciliation(body: ReconciliationCloseRequest, branch_id: BranchIdDep,
                                       current_user: CurrentUser,
                                       date_value: str | None = Query(None, alias='date'),
                                       svc: BillingService = Depends(_svc)):
    recon_date = date.fromisoformat(date_value) if date_value else datetime.now(timezone.utc).date()
    return await svc.close_day_reconciliation(branch_id, recon_date, body, current_user)


@router.get('/payments/reconciliations', response_model=list[DayReconciliationSummary],
            dependencies=[Depends(require_roles(*_PAY_ALLOWED))])
async def list_recent_reconciliations(branch_id: BranchIdDep, days: int = Query(7, ge=1, le=31),
                                      svc: BillingService = Depends(_svc)):
    return await svc.list_reconciliations(branch_id, days=days)


# ══════════════════════════════════════════════════════════════════════════════
# STEP 10: NEW POS ENDPOINTS
# ══════════════════════════════════════════════════════════════════════════════

@router.post(
    '/invoices/{invoice_id}/apply-gift-card',
    response_model=ApplyWalletResponse,
    dependencies=[Depends(require_roles(*_PAY_ALLOWED))],
    summary="Apply gift card discount to a draft/confirmed invoice",
)
async def apply_gift_card_endpoint(
    invoice_id:   UUID,
    body:         ApplyGiftCardRequest,
    branch_id:    BranchIdDep,
    current_user: CurrentUser,
    svc: BillingService = Depends(_svc),
) -> ApplyWalletResponse:
    return await apply_gift_card(svc, invoice_id, branch_id, body, current_user)


@router.post(
    '/invoices/{invoice_id}/apply-promo',
    response_model=ApplyWalletResponse,
    dependencies=[Depends(require_roles(*_PAY_ALLOWED))],
    summary="Apply promo code discount to a draft/confirmed invoice",
)
async def apply_promo_endpoint(
    invoice_id: UUID,
    body:       ApplyPromoCodeRequest,
    branch_id:  BranchIdDep,
    svc: BillingService = Depends(_svc),
) -> ApplyWalletResponse:
    return await apply_promo_code(svc, invoice_id, branch_id, body)


@router.post(
    '/invoices/{invoice_id}/credit-note',
    response_model=CreditNoteResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*_PAY_ALLOWED))],
    summary="Create a credit note against a confirmed/paid invoice",
)
async def create_credit_note_endpoint(
    invoice_id:   UUID,
    body:         CreditNoteRequest,
    branch_id:    BranchIdDep,
    current_user: CurrentUser,
    svc: BillingService = Depends(_svc),
) -> CreditNoteResponse:
    return await create_credit_note(svc, invoice_id, branch_id, body, current_user)


@router.post(
    '/pos/checkout',
    response_model=QuickPOSResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(*_PAY_ALLOWED))],
    summary="Quick POS checkout — create, apply discounts, finalize, and pay in one call",
)
async def quick_pos_endpoint(
    body:         QuickPOSRequest,
    branch_id:    BranchIdDep,
    current_user: CurrentUser,
    svc: BillingService = Depends(_svc),
) -> QuickPOSResponse:
    return await quick_pos_checkout(svc, branch_id, body, current_user)
