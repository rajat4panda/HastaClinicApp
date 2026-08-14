"""
Customer Invoices API — Step C6.
Mounted under /api/v1/customer/invoices/*

Endpoints:
  GET  /           → Paginated list of the customer's invoices
  GET  /{id}       → Invoice detail with line items
"""
from __future__ import annotations

import math
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.customer.deps import get_current_customer
from app.core.database import get_db
from app.db.models.customer import Customer
from app.db.models.customer_patient import CustomerPatient
from app.db.models.invoice import Invoice, InvoiceItem, InvoiceStatus
from app.db.models.patient import Patient

router = APIRouter(prefix="/invoices", tags=["Customer — Invoices"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class InvoiceLineItem(BaseModel):
    id:          UUID
    description: str
    quantity:    float
    unit_price:  float
    amount:      float
    item_type:   str

    model_config = {"from_attributes": True}


class InvoiceSummary(BaseModel):
    id:             UUID
    invoice_number: str
    invoice_date:   str
    due_date:       Optional[str]
    total_amount:   float
    amount_paid:    float
    balance_due:    float
    status:         str
    pdf_url:        Optional[str]

    model_config = {"from_attributes": True}


class InvoiceDetail(InvoiceSummary):
    subtotal:       float
    discount_amount: float
    cgst_amount:    float
    sgst_amount:    float
    igst_amount:    float
    total_tax:      float
    notes:          Optional[str]
    items:          List[InvoiceLineItem]


class InvoiceListResponse(BaseModel):
    items:     List[InvoiceSummary]
    total:     int
    page:      int
    page_size: int
    pages:     int


# ── Helpers ───────────────────────────────────────────────────────────────────

def _to_float(v) -> float:
    try:
        return float(v) if v is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


def _to_summary(inv: Invoice) -> InvoiceSummary:
    return InvoiceSummary(
        id             = inv.id,
        invoice_number = inv.invoice_number,
        invoice_date   = str(inv.invoice_date),
        due_date       = str(inv.due_date) if inv.due_date else None,
        total_amount   = _to_float(inv.total_amount),
        amount_paid    = _to_float(inv.amount_paid),
        balance_due    = _to_float(inv.balance_due),
        status         = inv.status.value if hasattr(inv.status, "value") else str(inv.status),
        pdf_url        = inv.pdf_url,
    )


def _to_detail(inv: Invoice) -> InvoiceDetail:
    items = [
        InvoiceLineItem(
            id          = it.id,
            description = it.description or "",
            quantity    = _to_float(it.quantity),
            unit_price  = _to_float(it.unit_price),
            amount      = _to_float(it.amount),
            item_type   = it.item_type.value if hasattr(it.item_type, "value") else str(it.item_type),
        )
        for it in (inv.items or [])
    ]
    return InvoiceDetail(
        id              = inv.id,
        invoice_number  = inv.invoice_number,
        invoice_date    = str(inv.invoice_date),
        due_date        = str(inv.due_date) if inv.due_date else None,
        total_amount    = _to_float(inv.total_amount),
        amount_paid     = _to_float(inv.amount_paid),
        balance_due     = _to_float(inv.balance_due),
        status          = inv.status.value if hasattr(inv.status, "value") else str(inv.status),
        pdf_url         = inv.pdf_url,
        subtotal        = _to_float(inv.subtotal),
        discount_amount = _to_float(inv.discount_amount),
        cgst_amount     = _to_float(inv.cgst_amount),
        sgst_amount     = _to_float(inv.sgst_amount),
        igst_amount     = _to_float(inv.igst_amount),
        total_tax       = _to_float(inv.total_tax),
        notes           = inv.notes,
        items           = items,
    )


async def _get_linked_patient_ids(db: AsyncSession, customer: Customer) -> list[UUID]:
    """Return every patient-record UUID linked to this customer.

    See ``app/api/v1/customer/appointments.py::_get_linked_patient_ids``
    for the design rationale — a customer may be a patient at multiple
    branches, so a single FK would silently drop data. P1-07 added the
    ``customer_patients`` join table to model this correctly.
    """
    result = await db.execute(
        select(CustomerPatient.patient_id).where(CustomerPatient.customer_id == customer.id)
    )
    return [row[0] for row in result.all()]


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get(
    "",
    response_model=InvoiceListResponse,
    summary="List customer's invoices",
)
async def list_my_invoices(
    page:      int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    db:        AsyncSession = Depends(get_db),
    customer:  Customer     = Depends(get_current_customer),
):
    patient_ids = await _get_linked_patient_ids(db, customer)
    if not patient_ids:
        return InvoiceListResponse(items=[], total=0, page=1, page_size=page_size, pages=0)

    result = await db.execute(
        select(Invoice)
        .where(
            and_(
                Invoice.patient_id.in_(patient_ids),
                Invoice.status != InvoiceStatus.DRAFT,   # don't show unfinalised drafts
            )
        )
        .order_by(Invoice.invoice_date.desc())
    )
    all_items = result.scalars().all()
    total     = len(all_items)
    pages     = max(1, math.ceil(total / page_size))
    offset    = (page - 1) * page_size
    page_rows = all_items[offset : offset + page_size]

    return InvoiceListResponse(
        items     = [_to_summary(inv) for inv in page_rows],
        total     = total,
        page      = page,
        page_size = page_size,
        pages     = pages,
    )


@router.get(
    "/{invoice_id}",
    response_model=InvoiceDetail,
    summary="Get invoice detail with line items",
)
async def get_my_invoice(
    invoice_id: UUID,
    db:         AsyncSession = Depends(get_db),
    customer:   Customer     = Depends(get_current_customer),
):
    patient_ids = await _get_linked_patient_ids(db, customer)
    if not patient_ids:
        raise HTTPException(status_code=404, detail="Invoice not found")

    result = await db.execute(
        select(Invoice)
        .options(selectinload(Invoice.items))
        .where(
            and_(
                Invoice.id         == invoice_id,
                Invoice.patient_id.in_(patient_ids),
                Invoice.status     != InvoiceStatus.DRAFT,
            )
        )
    )
    inv = result.scalars().first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")

    return _to_detail(inv)
