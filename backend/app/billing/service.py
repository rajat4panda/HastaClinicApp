from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from math import ceil
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.invoice import Invoice, InvoiceItem, InvoiceItemType, InvoiceStatus
from app.db.models.payment import (
    DayClosureStatus,
    DayEndReconciliation,
    Payment,
    PaymentMode,
    PaymentSplit,
    PaymentStatus,
    ReconciliationStatus,
)
from app.db.models.user import User
from .repository import BillingRepository
from .schemas import (
    CancelInvoiceRequest,
    CreateInvoiceFromEncounterRequest,
    CreateInvoiceRequest,
    DayReconciliationSummary,
    FinanceExceptionResponse,
    InvoiceLineItemResponse,
    InvoiceListResponse,
    InvoiceResponse,
    PaymentRequest,
    PaymentResponse,
    PaymentSplitRequest,
    PaymentSplitResponse,
    PaymentTransactionListResponse,
    PaymentTransactionResponse,
    PdfInfoResponse,
    ReconciliationCloseRequest,
    UpdateInvoiceRequest,
)

Q = Decimal('0.01')
REF_REQUIRED = {PaymentMode.CARD, PaymentMode.UPI, PaymentMode.BANK_TRANSFER}


def D(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(Q, rounding=ROUND_HALF_UP)


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _calc_item(payload):
    qty = D(payload.quantity)
    unit = D(payload.unitPrice)
    discount_pct = D(payload.discountPct)
    gst_pct = D(payload.gstPct)
    gross = (qty * unit).quantize(Q)
    discount_amt = (gross * discount_pct / Decimal('100')).quantize(Q)
    taxable = (gross - discount_amt).quantize(Q)
    gst_amt = (taxable * gst_pct / Decimal('100')).quantize(Q)
    cgst = (gst_amt / Decimal('2')).quantize(Q)
    sgst = (gst_amt - cgst).quantize(Q)
    total = (taxable + gst_amt).quantize(Q)
    return dict(gross=gross, discount_amt=discount_amt, taxable=taxable, cgst=cgst, sgst=sgst, igst=Decimal('0.00'), total=total)


class BillingService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = BillingRepository(session)

    async def _new_invoice_number(self, branch_id: UUID, branch_code: str) -> str:
        seq = await self.repo.next_invoice_sequence(branch_id)
        return f"INV-{branch_code}-{datetime.now(timezone.utc).strftime('%Y%m')}-{seq:05d}"

    async def _new_receipt_number(self, branch_id: UUID, branch_code: str, business_date: date) -> str:
        seq = await self.repo.next_receipt_sequence(branch_id, business_date)
        return f"RCP-{branch_code}-{business_date.strftime('%Y%m%d')}-{seq:05d}"

    def _resolve_business_date(self, payment_date: str | None) -> date:
        if payment_date:
            return date.fromisoformat(payment_date)
        return datetime.now(timezone.utc).date()

    def _normalize_splits(self, body: PaymentRequest) -> list[PaymentSplitRequest]:
        if body.splits:
            return body.splits
        if body.paymentMethod is None or body.amount is None:
            raise HTTPException(status_code=422, detail='Provide payment splits or amount + paymentMethod')
        return [PaymentSplitRequest(
            paymentMethod=body.paymentMethod,
            amount=body.amount,
            referenceNumber=body.referenceNumber,
            remarks=body.notes,
        )]

    def _validate_invoice_for_payment(self, invoice: Invoice) -> None:
        if invoice.status == InvoiceStatus.CANCELLED:
            raise HTTPException(status_code=422, detail='Cannot collect payment on cancelled invoice')
        if invoice.status == InvoiceStatus.DRAFT:
            raise HTTPException(status_code=422, detail='Finalize invoice before collecting payment')
        if invoice.status in {InvoiceStatus.PAID, InvoiceStatus.REFUNDED, InvoiceStatus.WRITTEN_OFF}:
            raise HTTPException(status_code=422, detail='Invoice cannot accept additional payment')

    def _validate_payment_splits(self, splits: list[PaymentSplitRequest]) -> Decimal:
        if not splits:
            raise HTTPException(status_code=422, detail='At least one payment split is required')
        total = Decimal('0.00')
        for split in splits:
            amount = D(split.amount)
            if amount <= 0:
                raise HTTPException(status_code=422, detail='Each payment split amount must be greater than zero')
            mode = PaymentMode(split.paymentMethod)
            if mode in REF_REQUIRED and not (split.referenceNumber or '').strip():
                raise HTTPException(status_code=422, detail=f'Reference number is required for {mode.value}')
            total += amount
        return total.quantize(Q)

    def _exception_flags(self, payment: Payment, invoice: Invoice) -> list[str]:
        flags: list[str] = []
        if payment.is_split_payment and len(payment.splits or []) <= 1:
            flags.append('SPLIT_COUNT_MISMATCH')
        for split in payment.splits or []:
            if split.payment_mode in REF_REQUIRED and not (split.reference_number or '').strip():
                flags.append('MISSING_REFERENCE')
                break
        if payment.status in {PaymentStatus.FAILED, PaymentStatus.REVERSED}:
            flags.append('PAYMENT_NOT_SETTLED')
        if invoice.status == InvoiceStatus.CANCELLED:
            flags.append('INVOICE_CANCELLED')
        if payment.reconciliation_status == ReconciliationStatus.POST_CLOSE:
            flags.append('POST_CLOSE_COLLECTION')
        return flags

    async def create_invoice(self, branch_id: UUID, body: CreateInvoiceRequest) -> InvoiceResponse:
        patient = await self.repo.get_patient(body.patientId, branch_id)
        if not patient:
            raise HTTPException(status_code=404, detail='Patient not found')
        branch_code = getattr(patient.branch, 'code', None) or 'BR'
        invoice = Invoice(
            branch_id=branch_id,
            patient_id=body.patientId,
            appointment_id=body.appointmentId,
            encounter_id=body.encounterId,
            doctor_id=body.doctorId,
            treatment_plan_id=body.treatmentPlanId,
            invoice_number=await self._new_invoice_number(branch_id, branch_code),
            invoice_date=body.invoiceDate or _today(),
            due_date=body.dueDate or body.invoiceDate or _today(),
            notes=body.notes,
            terms_conditions=body.termsConditions or 'Payment due on receipt',
            status=InvoiceStatus.DRAFT,
        )
        items = self._build_items(body)
        created = await self.repo.create_invoice(invoice, items)
        created = await self._recalculate_and_save(created)
        await self.session.commit()
        return self._to_invoice(created)

    async def create_invoice_from_encounter(self, encounter_id: UUID, branch_id: UUID, body: CreateInvoiceFromEncounterRequest) -> InvoiceResponse:
        existing = await self.repo.get_invoice_by_encounter(encounter_id, branch_id)
        if existing:
            return self._to_invoice(existing)
        encounter = await self.repo.get_appointment(encounter_id, branch_id)
        if not encounter:
            raise HTTPException(status_code=404, detail='Encounter not found')
        plans = await self.repo.list_plans_by_encounter(encounter_id, branch_id)
        branch_code = getattr(encounter.branch, 'code', 'BR') if encounter.branch else 'BR'
        invoice = Invoice(
            branch_id=branch_id,
            patient_id=encounter.patient_id,
            appointment_id=encounter.id,
            encounter_id=encounter.id,
            doctor_id=encounter.doctor_id,
            treatment_plan_id=plans[0].id if plans else None,
            invoice_number=await self._new_invoice_number(branch_id, branch_code),
            invoice_date=_today(),
            due_date=_today(),
            notes=body.notes,
            terms_conditions='Payment due on receipt',
            status=InvoiceStatus.DRAFT,
        )
        items = []
        for plan in plans:
            for item in plan.items:
                gst_pct = Decimal('0.00') if body.taxOptional else Decimal('18.00')
                calc = _calc_item(type('P', (), dict(quantity=item.quantity or 1, unitPrice=item.unit_price or 0, discountPct=item.discount_pct or 0, gstPct=gst_pct))())
                items.append(InvoiceItem(
                    appointment_id=encounter.id,
                    item_type=InvoiceItemType.SERVICE,
                    description=item.service_name,
                    service_code=item.service_code,
                    quantity=D(item.quantity or 1),
                    unit_price=D(item.unit_price or 0),
                    discount_pct=D(item.discount_pct or 0),
                    taxable_amt=calc['taxable'],
                    gst_rate=gst_pct,
                    cgst_rate=(gst_pct/Decimal('2')).quantize(Q),
                    sgst_rate=(gst_pct/Decimal('2')).quantize(Q),
                    cgst_amount=calc['cgst'],
                    sgst_amount=calc['sgst'],
                    igst_amount=calc['igst'],
                    total_amount=calc['total'],
                    treatment_plan_item_id=item.id,
                ))
        created = await self.repo.create_invoice(invoice, items)
        created = await self._recalculate_and_save(created)
        await self.session.commit()
        return self._to_invoice(created)

    async def list_invoices(self, branch_id: UUID, page: int = 1, page_size: int = 20, search: str | None = None, status: str | None = None) -> InvoiceListResponse:
        items, total = await self.repo.list_invoices(branch_id, page, page_size, search, status)
        return InvoiceListResponse(items=[self._to_invoice(i) for i in items], total=total, page=page, page_size=page_size, pages=max(1, ceil(total / page_size) if page_size else 1))

    async def get_invoice(self, invoice_id: UUID, branch_id: UUID) -> InvoiceResponse:
        invoice = await self.repo.get_invoice(invoice_id, branch_id)
        if not invoice:
            raise HTTPException(status_code=404, detail='Invoice not found')
        return self._to_invoice(invoice)

    async def get_invoice_pdf_info(self, invoice_id: UUID, branch_id: UUID) -> PdfInfoResponse:
        invoice = await self.repo.get_invoice(invoice_id, branch_id)
        if not invoice:
            raise HTTPException(status_code=404, detail='Invoice not found')
        return PdfInfoResponse(invoiceId=invoice.id, invoiceNumber=invoice.invoice_number, pdfUrl=invoice.pdf_url, status='READY' if invoice.pdf_url else 'PENDING')

    async def update_invoice(self, invoice_id: UUID, branch_id: UUID, body: UpdateInvoiceRequest) -> InvoiceResponse:
        invoice = await self.repo.get_invoice(invoice_id, branch_id)
        if not invoice:
            raise HTTPException(status_code=404, detail='Invoice not found')
        if invoice.status != InvoiceStatus.DRAFT:
            raise HTTPException(status_code=422, detail='Only draft invoices can be edited')
        invoice.notes = body.notes
        invoice.due_date = body.dueDate
        invoice.terms_conditions = body.termsConditions
        invoice.doctor_id = body.doctorId or invoice.doctor_id
        invoice.patient_id = body.patientId
        invoice.appointment_id = body.appointmentId
        invoice.encounter_id = body.encounterId
        invoice.treatment_plan_id = body.treatmentPlanId
        invoice.invoice_date = body.invoiceDate or invoice.invoice_date
        items = self._build_items(body)
        invoice = await self.repo.replace_invoice_items(invoice, items)
        invoice = await self._recalculate_and_save(invoice)
        await self.session.commit()
        return self._to_invoice(invoice)

    async def finalize_invoice(self, invoice_id: UUID, branch_id: UUID) -> InvoiceResponse:
        invoice = await self.repo.get_invoice(invoice_id, branch_id)
        if not invoice:
            raise HTTPException(status_code=404, detail='Invoice not found')
        if invoice.status == InvoiceStatus.CANCELLED:
            raise HTTPException(status_code=422, detail='Cancelled invoice cannot be finalized')
        if not invoice.items:
            raise HTTPException(status_code=422, detail='Invoice must have at least one line item')
        invoice.status = InvoiceStatus.CONFIRMED
        invoice.finalized_at = datetime.now(timezone.utc)
        if not invoice.pdf_url:
            invoice.pdf_url = f"/api/v1/invoices/{invoice.id}/pdf"
        invoice = await self._recalculate_and_save(invoice)
        await self.session.commit()
        # P3-13: enqueue PDF generation after finalization
        try:
            from app.tasks.pdf_tasks import generate_invoice_pdf
            generate_invoice_pdf.delay(str(invoice.id))
        except Exception:
            pass  # PDF generation is best-effort; invoice is saved regardless
        return self._to_invoice(invoice)

    async def share_invoice(self, invoice_id: UUID, branch_id: UUID) -> dict:
        """P3-14: Enqueue WhatsApp invoice share task."""
        invoice = await self.repo.get_invoice(invoice_id, branch_id)
        if not invoice:
            raise HTTPException(status_code=404, detail='Invoice not found')
        if invoice.status not in (InvoiceStatus.CONFIRMED, InvoiceStatus.PAID):
            raise HTTPException(
                status_code=422,
                detail='Only confirmed or paid invoices can be shared',
            )
        from app.tasks.pdf_tasks import generate_invoice_pdf, send_invoice_whatsapp
        # If no PDF yet, kick off generation then chain the share
        if not invoice.pdf_url:
            generate_invoice_pdf.apply_async(
                args=[str(invoice_id)],
                link=send_invoice_whatsapp.si(str(invoice_id)),
            )
        else:
            send_invoice_whatsapp.delay(str(invoice_id))
        return {"status": "queued", "invoice_id": str(invoice_id)}

    async def cancel_invoice(self, invoice_id: UUID, branch_id: UUID, body: CancelInvoiceRequest) -> InvoiceResponse:
        invoice = await self.repo.get_invoice(invoice_id, branch_id)
        if not invoice:
            raise HTTPException(status_code=404, detail='Invoice not found')
        if D(invoice.amount_paid) > Decimal('0.00'):
            raise HTTPException(status_code=422, detail='Paid invoice cannot be cancelled directly')
        invoice.status = InvoiceStatus.CANCELLED
        invoice.cancelled_reason = body.reason
        invoice.cancelled_at = datetime.now(timezone.utc)
        invoice.balance_due = Decimal('0.00')
        invoice = await self.repo.save_invoice(invoice)
        await self.session.commit()
        return self._to_invoice(invoice)

    async def record_payment(self, invoice_id: UUID, branch_id: UUID, body: PaymentRequest, current_user: User) -> PaymentResponse:
        invoice = await self.repo.get_invoice(invoice_id, branch_id)
        if not invoice:
            raise HTTPException(status_code=404, detail='Invoice not found')
        self._validate_invoice_for_payment(invoice)
        splits = self._normalize_splits(body)
        total = self._validate_payment_splits(splits)
        if total > D(invoice.balance_due):
            raise HTTPException(status_code=422, detail='Payment exceeds due amount')

        business_date = self._resolve_business_date(body.paymentDate)
        existing_close = await self.repo.get_reconciliation(branch_id, business_date)
        branch_code = getattr(invoice.branch, 'code', None) or getattr(invoice.patient.branch if invoice.patient else None, 'code', None) or 'BR'
        receipt_number = await self._new_receipt_number(branch_id, branch_code, business_date)

        split_models = [PaymentSplit(
            payment_mode=PaymentMode(split.paymentMethod),
            amount=D(split.amount),
            reference_number=split.referenceNumber,
            gateway_txn_id=split.gatewayTxnId,
            remarks=split.remarks,
            metadata_json=split.metadata,
        ) for split in splits]

        primary_split = split_models[0]
        payment = Payment(
            invoice_id=invoice.id,
            branch_id=branch_id,
            posted_by_user_id=current_user.id,
            payment_mode=primary_split.payment_mode,
            status=PaymentStatus(body.status or 'SUCCESS'),
            amount=primary_split.amount,
            total_amount=total,
            payment_date=body.paymentDate or business_date.isoformat(),
            business_date=business_date,
            receipt_number=receipt_number,
            reference_number=primary_split.reference_number,
            payment_reference_summary=', '.join(filter(None, [s.reference_number for s in split_models]))[:300] or None,
            gateway_txn_id=primary_split.gateway_txn_id,
            notes=body.notes,
            is_split_payment=len(split_models) > 1,
            reconciliation_status=ReconciliationStatus.POST_CLOSE if existing_close else ReconciliationStatus.OPEN,
        )
        payment = await self.repo.create_payment(payment, split_models)
        if payment.status == PaymentStatus.SUCCESS:
            invoice.amount_paid = (D(invoice.amount_paid) + total).quantize(Q)
            invoice.balance_due = (D(invoice.total_amount) - D(invoice.amount_paid)).quantize(Q)
            invoice.status = InvoiceStatus.PAID if invoice.balance_due <= Decimal('0.00') else InvoiceStatus.PARTIALLY_PAID
        await self.repo.save_invoice(invoice)
        await self.session.commit()
        payment = await self.repo.get_payment(payment.id)
        return self._to_payment(payment, invoice)

    async def list_payments(self, invoice_id: UUID, branch_id: UUID) -> list[PaymentResponse]:
        invoice = await self.repo.get_invoice(invoice_id, branch_id)
        if not invoice:
            raise HTTPException(status_code=404, detail='Invoice not found')
        return [self._to_payment(p, invoice) for p in invoice.payments]

    async def get_day_reconciliation_summary(self, branch_id: UUID, recon_date: date) -> DayReconciliationSummary:
        totals = await self.repo.summarize_payments_by_mode(branch_id, recon_date)
        rec = await self.repo.get_reconciliation(branch_id, recon_date)
        payment_count = await self.repo.payment_count(branch_id, recon_date)
        receipt_count = await self.repo.receipt_count(branch_id, recon_date)
        pending_payment_count = await self.repo.pending_payment_count(branch_id, recon_date)
        failed_payment_count = await self.repo.failed_payment_count(branch_id, recon_date)
        invoice_count = await self.repo.invoice_count_for_day(branch_id, recon_date)
        appointment_count = await self.repo.appointment_count_for_day(branch_id, recon_date)
        new_patients = await self.repo.new_patient_count_for_day(branch_id, recon_date)
        exception_count = len(await self.list_finance_exceptions(branch_id, recon_date))
        all_modes = {mode.value: float(totals.get(mode.value, 0.0)) for mode in PaymentMode}
        grand_total = round(sum(all_modes.values()), 2)
        return DayReconciliationSummary(
            reconciliationDate=recon_date.isoformat(),
            branchId=branch_id,
            totalsByMode=all_modes,
            grandTotal=grand_total,
            invoiceCount=invoice_count,
            paymentCount=payment_count,
            receiptCount=receipt_count,
            pendingPaymentCount=pending_payment_count,
            failedPaymentCount=failed_payment_count,
            appointmentCount=appointment_count,
            newPatients=new_patients,
            varianceAmount=float(rec.variance_amount or 0) if rec else 0,
            exceptionsCount=exception_count,
            closureStatus=rec.closure_status.value if rec and rec.closure_status else None,
            closureSnapshot=rec.closure_snapshot_json if rec else None,
            reconciled=rec is not None,
            reconciledAt=rec.confirmed_at if rec else None,
            reconciledByUserId=rec.confirmed_by_user_id if rec else None,
            notes=rec.notes if rec else None,
        )

    async def close_day_reconciliation(self, branch_id: UUID, recon_date: date, body: ReconciliationCloseRequest, current_user: User) -> DayReconciliationSummary:
        rec = await self.repo.get_reconciliation(branch_id, recon_date)
        if rec and rec.closure_status == DayClosureStatus.CLOSED:
            raise HTTPException(status_code=409, detail='Reconciliation is already closed for this date')
        summary = await self.get_day_reconciliation_summary(branch_id, recon_date)
        if not rec:
            rec = DayEndReconciliation(branch_id=branch_id, reconciliation_date=recon_date)
        rec.closed_business_date = recon_date
        rec.confirmed_by_user_id = current_user.id
        rec.confirmed_at = datetime.now(timezone.utc).isoformat()
        rec.notes = body.notes
        rec.total_cash = D(summary.totalsByMode.get(PaymentMode.CASH, 0))
        rec.total_card = D(summary.totalsByMode.get(PaymentMode.CARD, 0))
        rec.total_upi = D(summary.totalsByMode.get(PaymentMode.UPI, 0))
        rec.total_bank_transfer = D(summary.totalsByMode.get(PaymentMode.BANK_TRANSFER, 0))
        rec.total_package = D(summary.totalsByMode.get(PaymentMode.PACKAGE, 0))
        rec.total_complimentary = D(summary.totalsByMode.get(PaymentMode.COMPLIMENTARY, 0))
        rec.grand_total = D(summary.grandTotal)
        rec.invoices_count = summary.invoiceCount
        rec.appointments_count = summary.appointmentCount
        rec.new_patients = summary.newPatients
        rec.payments_count = summary.paymentCount
        rec.receipts_count = summary.receiptCount
        rec.pending_payments_count = summary.pendingPaymentCount
        rec.failed_payments_count = summary.failedPaymentCount
        rec.exceptions_count = summary.exceptionsCount
        rec.variance_amount = D(summary.varianceAmount)
        rec.closure_status = DayClosureStatus.CLOSED
        rec.closure_snapshot_json = {
            'reconciliationDate': summary.reconciliationDate,
            'totalsByMode': summary.totalsByMode,
            'grandTotal': summary.grandTotal,
            'invoiceCount': summary.invoiceCount,
            'paymentCount': summary.paymentCount,
            'receiptCount': summary.receiptCount,
            'pendingPaymentCount': summary.pendingPaymentCount,
            'failedPaymentCount': summary.failedPaymentCount,
            'appointmentCount': summary.appointmentCount,
            'newPatients': summary.newPatients,
            'exceptionsCount': summary.exceptionsCount,
            'notes': body.notes,
        }
        await self.repo.save_reconciliation(rec)
        await self.session.commit()
        return await self.get_day_reconciliation_summary(branch_id, recon_date)

    async def list_reconciliations(self, branch_id: UUID, days: int = 7) -> list[DayReconciliationSummary]:
        end_date = datetime.now(timezone.utc).date()
        start_date = end_date - timedelta(days=max(days - 1, 0))
        rows = await self.repo.list_reconciliations(branch_id, start_date, end_date)
        output: list[DayReconciliationSummary] = []
        for row in rows:
            output.append(DayReconciliationSummary(
                reconciliationDate=row.reconciliation_date.isoformat(),
                branchId=row.branch_id,
                totalsByMode={
                    PaymentMode.CASH: float(row.total_cash or 0),
                    PaymentMode.CARD: float(row.total_card or 0),
                    PaymentMode.UPI: float(row.total_upi or 0),
                    PaymentMode.BANK_TRANSFER: float(row.total_bank_transfer or 0),
                    PaymentMode.PACKAGE: float(row.total_package or 0),
                    PaymentMode.COMPLIMENTARY: float(row.total_complimentary or 0),
                },
                grandTotal=float(row.grand_total or 0),
                invoiceCount=int(row.invoices_count or 0),
                paymentCount=int(row.payments_count or 0),
                receiptCount=int(row.receipts_count or 0),
                pendingPaymentCount=int(row.pending_payments_count or 0),
                failedPaymentCount=int(row.failed_payments_count or 0),
                appointmentCount=int(row.appointments_count or 0),
                newPatients=int(row.new_patients or 0),
                varianceAmount=float(row.variance_amount or 0),
                exceptionsCount=int(row.exceptions_count or 0),
                closureStatus=row.closure_status.value if row.closure_status else None,
                closureSnapshot=row.closure_snapshot_json,
                reconciled=True,
                reconciledAt=row.confirmed_at,
                reconciledByUserId=row.confirmed_by_user_id,
                notes=row.notes,
            ))
        return output

    async def list_payment_transactions(self, branch_id: UUID, recon_date: date, page: int = 1, page_size: int = 20, payment_method: str | None = None, status: str | None = None) -> PaymentTransactionListResponse:
        rows, total = await self.repo.list_payment_transactions(branch_id, recon_date, page, page_size, payment_method, status)
        items = []
        for payment, invoice, patient in rows:
            items.append(PaymentTransactionResponse(
                paymentId=payment.id,
                invoiceId=invoice.id,
                invoiceNumber=invoice.invoice_number,
                patientId=patient.id,
                patientName=f"{getattr(patient, 'first_name', '')} {getattr(patient, 'last_name', '')}".strip(),
                paymentDate=payment.payment_date,
                amount=float(payment.amount or 0),
                totalAmount=float(payment.total_amount or payment.amount or 0),
                paymentMethod=payment.payment_mode.value,
                status=payment.status.value,
                receiptNumber=payment.receipt_number,
                referenceNumber=payment.reference_number,
                notes=payment.notes,
                createdAt=payment.created_at,
                splitCount=len(payment.splits or []),
                businessDate=payment.business_date.isoformat() if payment.business_date else None,
                reconciliationStatus=payment.reconciliation_status.value,
                exceptionFlags=self._exception_flags(payment, invoice),
            ))
        return PaymentTransactionListResponse(items=items, total=total, page=page, page_size=page_size, pages=max(1, ceil(total / page_size)) if page_size else 1)

    async def list_finance_exceptions(self, branch_id: UUID, recon_date: date) -> list[FinanceExceptionResponse]:
        rows, _ = await self.repo.list_payment_transactions(branch_id, recon_date, 1, 500, None, None)
        issues: list[FinanceExceptionResponse] = []
        for payment, invoice, _patient in rows:
            for flag in self._exception_flags(payment, invoice):
                issues.append(FinanceExceptionResponse(
                    code=flag,
                    severity='warning' if flag in {'POST_CLOSE_COLLECTION', 'PAYMENT_NOT_SETTLED'} else 'error',
                    message=flag.replace('_', ' ').title(),
                    paymentId=payment.id,
                    invoiceId=invoice.id,
                    receiptNumber=payment.receipt_number,
                    businessDate=payment.business_date.isoformat() if payment.business_date else None,
                ))
        return issues

    def _build_items(self, body: CreateInvoiceRequest | UpdateInvoiceRequest) -> list[InvoiceItem]:
        items: list[InvoiceItem] = []
        for li in body.lineItems:
            # ── S10-04 — membership redemption: line goes to ₹0 ──────────
            # Per Option-A: the service line stays visible on the invoice
            # (good for GST audit + customer receipt clarity) but
            # taxable_amt / gst / total are all zero. The
            # membership_redemption_id stamps the row so reports + receipts
            # can render "Covered by Glow Annual · Facial 7 of 12".
            if li.membershipRedemptionId is not None:
                items.append(InvoiceItem(
                    appointment_id           = body.appointmentId,
                    item_type                = InvoiceItemType.MEMBERSHIP_REDEMPTION,
                    description              = li.description,
                    service_code             = li.serviceCode,
                    hsn_sac                  = li.hsn,
                    quantity                 = D(li.quantity),
                    unit_price               = D(0),
                    discount_pct             = D(0),
                    taxable_amt              = D(0),
                    gst_rate                 = D(0),
                    cgst_rate                = D(0),
                    sgst_rate                = D(0),
                    cgst_amount              = D(0),
                    sgst_amount              = D(0),
                    igst_amount              = D(0),
                    total_amount             = D(0),
                    membership_redemption_id = li.membershipRedemptionId,
                ))
                continue

            calc = _calc_item(li)
            gst_pct = D(li.gstPct)
            items.append(InvoiceItem(
                appointment_id=body.appointmentId,
                package_id=li.packageId,
                item_type=InvoiceItemType(li.itemType),
                description=li.description,
                service_code=li.serviceCode,
                hsn_sac=li.hsn,
                quantity=D(li.quantity),
                unit_price=D(li.unitPrice),
                discount_pct=D(li.discountPct),
                taxable_amt=calc['taxable'],
                gst_rate=gst_pct,
                cgst_rate=(gst_pct/Decimal('2')).quantize(Q),
                sgst_rate=(gst_pct/Decimal('2')).quantize(Q),
                cgst_amount=calc['cgst'],
                sgst_amount=calc['sgst'],
                igst_amount=calc['igst'],
                total_amount=calc['total'],
                treatment_plan_item_id=li.treatmentPlanItemId,
                performed_by=li.performedById,                       # S15.6
            ))
        return items

    async def _recalculate_and_save(self, invoice: Invoice) -> Invoice:
        subtotal = Decimal('0.00')
        discount = Decimal('0.00')
        taxable = Decimal('0.00')
        cgst = Decimal('0.00')
        sgst = Decimal('0.00')
        igst = Decimal('0.00')
        total = Decimal('0.00')
        for item in invoice.items:
            line_gross = (D(item.quantity) * D(item.unit_price)).quantize(Q)
            subtotal += line_gross
            taxable += D(item.taxable_amt)
            cgst += D(item.cgst_amount)
            sgst += D(item.sgst_amount)
            igst += D(item.igst_amount)
            total += D(item.total_amount)
            discount += (line_gross - D(item.taxable_amt)).quantize(Q)
        paid = sum((D(p.total_amount or p.amount) for p in invoice.payments if p.status == PaymentStatus.SUCCESS), Decimal('0.00')).quantize(Q)
        invoice.subtotal = subtotal.quantize(Q)
        invoice.discount_amount = discount.quantize(Q)
        invoice.taxable_amount = taxable.quantize(Q)
        invoice.cgst_amount = cgst.quantize(Q)
        invoice.sgst_amount = sgst.quantize(Q)
        invoice.igst_amount = igst.quantize(Q)
        invoice.total_tax = (cgst + sgst + igst).quantize(Q)
        invoice.total_amount = total.quantize(Q)
        invoice.amount_paid = paid
        invoice.balance_due = (invoice.total_amount - invoice.amount_paid).quantize(Q)
        if invoice.status != InvoiceStatus.CANCELLED:
            if invoice.amount_paid <= Decimal('0.00'):
                invoice.status = InvoiceStatus.DRAFT if invoice.finalized_at is None else InvoiceStatus.CONFIRMED
            elif invoice.balance_due <= Decimal('0.00'):
                invoice.status = InvoiceStatus.PAID
            else:
                invoice.status = InvoiceStatus.PARTIALLY_PAID
        return await self.repo.save_invoice(invoice)

    def _to_split(self, split: PaymentSplit) -> PaymentSplitResponse:
        return PaymentSplitResponse(
            splitId=split.id,
            paymentMethod=split.payment_mode.value,
            amount=float(split.amount or 0),
            referenceNumber=split.reference_number,
            gatewayTxnId=split.gateway_txn_id,
            remarks=split.remarks,
            metadata=split.metadata_json,
        )

    def _to_payment(self, payment: Payment, invoice: Invoice) -> PaymentResponse:
        return PaymentResponse(
            paymentId=payment.id,
            invoiceId=invoice.id,
            invoiceNumber=invoice.invoice_number,
            paymentDate=payment.payment_date,
            amount=float(payment.amount or 0),
            totalAmount=float(payment.total_amount or payment.amount or 0),
            paymentMethod=payment.payment_mode.value,
            status=payment.status.value,
            receiptNumber=payment.receipt_number,
            referenceNumber=payment.reference_number,
            notes=payment.notes,
            createdAt=payment.created_at,
            postedByUserId=payment.posted_by_user_id,
            businessDate=payment.business_date.isoformat() if payment.business_date else None,
            isSplitPayment=bool(payment.is_split_payment),
            splitCount=len(payment.splits or []),
            reconciliationStatus=payment.reconciliation_status.value,
            splits=[self._to_split(s) for s in payment.splits or []],
        )

    def _to_invoice(self, invoice: Invoice) -> InvoiceResponse:
        return InvoiceResponse(
            invoiceId=invoice.id,
            invoiceNumber=invoice.invoice_number,
            branchId=invoice.branch_id,
            branchName=getattr(invoice.branch, 'name', '—') if invoice.branch else '—',
            patientId=invoice.patient_id,
            patientName=(f"{getattr(invoice.patient, 'first_name', '')} {getattr(invoice.patient, 'last_name', '')}".strip() if invoice.patient else '—'),
            patientPhone=getattr(invoice.patient, 'phone', '') if invoice.patient else '',
            doctorId=invoice.doctor_id,
            doctorName=getattr(invoice.doctor, 'full_name', None) if invoice.doctor else None,
            appointmentId=invoice.appointment_id,
            encounterId=invoice.encounter_id,
            treatmentPlanId=invoice.treatment_plan_id,
            invoiceDate=invoice.invoice_date,
            dueDate=invoice.due_date,
            status=invoice.status.value,
            subtotal=float(invoice.subtotal or 0),
            totalDiscount=float(invoice.discount_amount or 0),
            totalTaxable=float(invoice.taxable_amount or 0),
            totalCgst=float(invoice.cgst_amount or 0),
            totalSgst=float(invoice.sgst_amount or 0),
            totalIgst=float(invoice.igst_amount or 0),
            totalGst=float((invoice.total_tax or 0)),
            grandTotal=float(invoice.total_amount or 0),
            amountPaid=float(invoice.amount_paid or 0),
            amountDue=float(invoice.balance_due or 0),
            notes=invoice.notes,
            termsConditions=invoice.terms_conditions,
            pdfUrl=invoice.pdf_url,
            cancelledReason=invoice.cancelled_reason,
            lineItems=[InvoiceLineItemResponse(
                lineItemId=i.id,
                invoiceId=invoice.id,
                itemType=i.item_type.value,
                description=i.description,
                serviceCode=i.service_code,
                hsn=i.hsn_sac,
                quantity=float(i.quantity or 0),
                unitPrice=float(i.unit_price or 0),
                discountPct=float(i.discount_pct or 0),
                discountAmt=float((D(i.quantity) * D(i.unit_price) - D(i.taxable_amt)).quantize(Q)),
                taxableAmt=float(i.taxable_amt or 0),
                gstPct=float(i.gst_rate or 0),
                cgstAmt=float(i.cgst_amount or 0),
                sgstAmt=float(i.sgst_amount or 0),
                igstAmt=float(i.igst_amount or 0),
                totalAmt=float(i.total_amount or 0),
                packageId=i.package_id,
                treatmentPlanItemId=i.treatment_plan_item_id,
            ) for i in invoice.items],
            payments=[self._to_payment(p, invoice) for p in invoice.payments],
            createdAt=invoice.created_at,
            updatedAt=invoice.updated_at,
        )
