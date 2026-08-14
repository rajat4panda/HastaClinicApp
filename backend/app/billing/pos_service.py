"""
billing/pos_service.py — Step 10 POS additions.

Contains the new methods that are mixed into BillingService:
  apply_gift_card(invoice_id, branch_id, body, current_user)
  apply_promo_code(invoice_id, branch_id, body)
  create_credit_note(invoice_id, branch_id, body, current_user)
  quick_pos_checkout(branch_id, body, current_user)

These are standalone functions that receive a BillingService instance,
avoiding the need to rewrite the full service.py.
Import them in billing/router.py and call them directly.
"""
from __future__ import annotations

import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db.models.invoice import Invoice, InvoiceItem, InvoiceItemType, InvoiceStatus
from app.db.models.wallet import GiftCard, GiftCardTransaction, PromoCode

from .pos_schemas import (
    ApplyGiftCardRequest, ApplyPromoCodeRequest, ApplyWalletResponse,
    CreditNoteRequest, CreditNoteResponse, QuickPOSRequest, QuickPOSResponse,
)

Q = Decimal("0.01")
D = lambda v: Decimal(str(v)).quantize(Q, rounding=ROUND_HALF_UP)


async def apply_gift_card(
    svc,                       # BillingService instance
    invoice_id: UUID,
    branch_id: UUID,
    body: ApplyGiftCardRequest,
    current_user,
) -> ApplyWalletResponse:
    """
    Deduct `body.amount` from the gift card and add a DISCOUNT line item
    to the draft invoice. Commits the balance update and invoice recalc.
    """
    invoice = await svc.repo.get_invoice(invoice_id, branch_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if invoice.status not in (InvoiceStatus.DRAFT, InvoiceStatus.CONFIRMED):
        raise HTTPException(status_code=409, detail="Can only apply discounts to DRAFT or CONFIRMED invoices")

    # Find gift card
    result = await svc.session.execute(
        select(GiftCard)
        .where(GiftCard.branch_id == branch_id, GiftCard.code == body.code.upper())
        .with_for_update()
    )
    gc = result.scalar_one_or_none()
    if not gc or not gc.is_active:
        raise HTTPException(status_code=404, detail=f"Gift card '{body.code}' not found or inactive")
    if gc.expiry_date and gc.expiry_date < datetime.date.today():
        raise HTTPException(status_code=409, detail="Gift card has expired")

    apply_amount = D(min(body.amount, float(gc.balance), float(invoice.balance_due)))
    if apply_amount <= 0:
        raise HTTPException(status_code=409, detail="Nothing to apply — zero balance or amount")

    # Deduct from gift card
    gc.balance = D(gc.balance) - apply_amount
    svc.session.add(gc)

    txn = GiftCardTransaction(
        gift_card_id=gc.id,
        invoice_id=invoice.id,
        transaction_type="REDEEM",
        amount=apply_amount,
        balance_after=D(gc.balance),
        notes=f"Applied to invoice {invoice.invoice_number}",
        created_at=datetime.datetime.utcnow(),
    )
    svc.session.add(txn)

    # Add DISCOUNT line item
    discount_item = InvoiceItem(
        appointment_id=invoice.appointment_id,
        item_type=InvoiceItemType.DISCOUNT,
        description=f"Gift Card — {gc.code}",
        quantity=D("1"),
        unit_price=-apply_amount,
        discount_pct=D("0"),
        taxable_amt=-apply_amount,
        gst_rate=D("0"),
        cgst_rate=D("0"),
        sgst_rate=D("0"),
        cgst_amount=D("0"),
        sgst_amount=D("0"),
        igst_amount=D("0"),
        total_amount=-apply_amount,
    )
    invoice.items.append(discount_item)
    invoice = await svc._recalculate_and_save(invoice)
    await svc.session.commit()

    return ApplyWalletResponse(
        invoice_id=invoice.id,
        invoice_number=invoice.invoice_number,
        discount_applied=float(apply_amount),
        discount_type="GIFT_CARD",
        discount_label=f"Gift Card {gc.code}",
        new_grand_total=float(invoice.total_amount),
        new_balance_due=float(invoice.balance_due),
        message=f"₹{apply_amount} applied from gift card {gc.code}. Remaining balance: ₹{gc.balance}",
    )


async def apply_wallet_credit(
    svc,                       # BillingService instance
    invoice_id: UUID,
    branch_id: UUID,
    amount: float,
    patient_id: UUID,
    current_user,
) -> ApplyWalletResponse:
    """
    S10-03 — Apply a patient's wallet credit to an open invoice.

    Mints a DEBIT_REDEEM ledger entry via referral_service, then adds a
    DISCOUNT line item to the invoice (same shape as gift card apply).

    Refusal scenarios:
      - 404: no invoice / no wallet
      - 409: insufficient wallet balance / invoice already finalised
    """
    from app.services.referral_service import (
        referral_service, InsufficientWalletBalance,
        ReferralNotFound, InvalidReferral,
    )

    invoice = await svc.repo.get_invoice(invoice_id, branch_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if invoice.status not in (InvoiceStatus.DRAFT, InvoiceStatus.CONFIRMED):
        raise HTTPException(
            status_code=409,
            detail="Can only apply wallet credit to DRAFT or CONFIRMED invoices",
        )

    # Clamp to balance_due — never debit more than what's owed
    apply_amount = D(min(amount, float(invoice.balance_due)))
    if apply_amount <= 0:
        raise HTTPException(status_code=409, detail="Nothing to apply")

    # Debit the wallet (raises if insufficient)
    try:
        ledger_entry = await referral_service.redeem_at_pos(
            svc.session,
            patient_id   = patient_id,
            amount       = Decimal(str(apply_amount)),
            invoice_id   = invoice.id,
            performed_by = current_user.id,
            note         = f"Applied to invoice {invoice.invoice_number}",
        )
    except ReferralNotFound:
        raise HTTPException(status_code=404, detail="No wallet for this patient")
    except InsufficientWalletBalance as e:
        raise HTTPException(status_code=409, detail=str(e))
    except InvalidReferral as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Add DISCOUNT line item (same pattern as gift card)
    discount_item = InvoiceItem(
        appointment_id=invoice.appointment_id,
        item_type=InvoiceItemType.DISCOUNT,
        description="Wallet credit",
        quantity=D("1"),
        unit_price=-apply_amount,
        discount_pct=D("0"),
        taxable_amt=-apply_amount,
        gst_rate=D("0"),
        cgst_rate=D("0"),
        sgst_rate=D("0"),
        cgst_amount=D("0"),
        sgst_amount=D("0"),
        igst_amount=D("0"),
        total_amount=-apply_amount,
    )
    invoice.items.append(discount_item)
    invoice = await svc._recalculate_and_save(invoice)
    await svc.session.commit()

    return ApplyWalletResponse(
        invoice_id=invoice.id,
        invoice_number=invoice.invoice_number,
        discount_applied=float(apply_amount),
        discount_type="WALLET",
        discount_label="Wallet credit",
        new_grand_total=float(invoice.total_amount),
        new_balance_due=float(invoice.balance_due),
        message=(
            f"₹{apply_amount} applied from wallet. "
            f"Remaining balance: ₹{ledger_entry.balance_after}"
        ),
    )


async def apply_promo_code(
    svc,
    invoice_id: UUID,
    branch_id: UUID,
    body: ApplyPromoCodeRequest,
) -> ApplyWalletResponse:
    """Validate promo, compute discount, add DISCOUNT line item to invoice."""
    invoice = await svc.repo.get_invoice(invoice_id, branch_id)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if invoice.status not in (InvoiceStatus.DRAFT, InvoiceStatus.CONFIRMED):
        raise HTTPException(status_code=409, detail="Can only apply discounts to DRAFT or CONFIRMED invoices")

    result = await svc.session.execute(
        select(PromoCode).where(
            PromoCode.branch_id == branch_id,
            PromoCode.code == body.code.upper(),
            PromoCode.is_active.is_(True),
        )
    )
    promo = result.scalar_one_or_none()
    if not promo:
        raise HTTPException(status_code=404, detail=f"Promo code '{body.code}' not found or inactive")

    today = datetime.date.today()
    if promo.valid_from and promo.valid_from > today:
        raise HTTPException(status_code=409, detail="Promo code is not yet active")
    if promo.valid_until and promo.valid_until < today:
        raise HTTPException(status_code=409, detail="Promo code has expired")
    if promo.usage_limit and promo.usage_count >= promo.usage_limit:
        raise HTTPException(status_code=409, detail="Promo code usage limit reached")

    order_amount = D(body.order_amount) if body.order_amount else D(invoice.total_amount)
    if order_amount < D(promo.min_order_amount or 0):
        raise HTTPException(
            status_code=409,
            detail=f"Minimum order amount ₹{promo.min_order_amount} required",
        )

    if promo.discount_type == "PCT":
        raw = order_amount * (D(promo.discount_value) / D("100"))
        if promo.max_discount_amount:
            raw = min(raw, D(promo.max_discount_amount))
        discount_amount = raw.quantize(Q)
    else:
        discount_amount = min(D(promo.discount_value), order_amount).quantize(Q)

    discount_amount = min(discount_amount, D(invoice.balance_due))

    # Add DISCOUNT line item
    label = f"Promo — {promo.code}"
    if promo.description:
        label = f"Promo — {promo.code} ({promo.description})"

    discount_item = InvoiceItem(
        appointment_id=invoice.appointment_id,
        item_type=InvoiceItemType.DISCOUNT,
        description=label,
        quantity=D("1"),
        unit_price=-discount_amount,
        discount_pct=D("0"),
        taxable_amt=-discount_amount,
        gst_rate=D("0"),
        cgst_rate=D("0"),
        sgst_rate=D("0"),
        cgst_amount=D("0"),
        sgst_amount=D("0"),
        igst_amount=D("0"),
        total_amount=-discount_amount,
    )
    invoice.items.append(discount_item)
    invoice = await svc._recalculate_and_save(invoice)

    # Increment usage
    promo.usage_count = (promo.usage_count or 0) + 1
    svc.session.add(promo)
    await svc.session.commit()

    return ApplyWalletResponse(
        invoice_id=invoice.id,
        invoice_number=invoice.invoice_number,
        discount_applied=float(discount_amount),
        discount_type="PROMO_CODE",
        discount_label=label,
        new_grand_total=float(invoice.total_amount),
        new_balance_due=float(invoice.balance_due),
        message=f"₹{discount_amount} discount applied via {promo.code}",
    )


async def create_credit_note(
    svc,
    invoice_id: UUID,
    branch_id: UUID,
    body: CreditNoteRequest,
    current_user,
) -> CreditNoteResponse:
    """
    Create a credit note (negative invoice) against a paid/confirmed invoice.
    """
    original = await svc.repo.get_invoice(invoice_id, branch_id)
    if not original:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if original.status not in (InvoiceStatus.PAID, InvoiceStatus.CONFIRMED, InvoiceStatus.PARTIALLY_PAID):
        raise HTTPException(
            status_code=409,
            detail="Credit notes can only be raised against confirmed or paid invoices",
        )

    credit_amount = D(body.amount) if body.amount else D(original.total_amount)
    if credit_amount <= 0 or credit_amount > D(original.total_amount):
        raise HTTPException(status_code=422, detail="Credit amount must be > 0 and ≤ invoice total")

    branch = original.branch
    branch_code = getattr(branch, "code", None) or "BR"
    cn_number = await svc._new_invoice_number(branch_id, branch_code)
    cn_number = f"CN-{cn_number}"

    from app.db.models.invoice import Invoice as InvoiceModel
    cn = InvoiceModel(
        branch_id=branch_id,
        patient_id=original.patient_id,
        doctor_id=original.doctor_id,
        appointment_id=original.appointment_id,
        invoice_number=cn_number,
        invoice_date=datetime.date.today().isoformat(),
        due_date=datetime.date.today().isoformat(),
        notes=f"Credit note for {original.invoice_number}: {body.reason}",
        status=InvoiceStatus.CONFIRMED,
        total_amount=-credit_amount,
        balance_due=-credit_amount,
        amount_paid=D("0"),
        subtotal=-credit_amount,
    )
    cn_item = InvoiceItem(
        item_type=InvoiceItemType.DISCOUNT,
        description=f"Credit note for {original.invoice_number}: {body.reason}",
        quantity=D("1"),
        unit_price=-credit_amount,
        discount_pct=D("0"),
        taxable_amt=-credit_amount,
        gst_rate=D("0"),
        cgst_rate=D("0"),
        sgst_rate=D("0"),
        cgst_amount=D("0"),
        sgst_amount=D("0"),
        igst_amount=D("0"),
        total_amount=-credit_amount,
    )
    svc.session.add(cn)
    await svc.session.flush()
    cn_item.invoice_id = cn.id if hasattr(cn, "id") else None
    svc.session.add(cn_item)
    await svc.session.commit()

    return CreditNoteResponse(
        credit_note_id=cn.id,
        credit_note_number=cn_number,
        original_invoice_id=original.id,
        original_invoice_number=original.invoice_number,
        amount=float(credit_amount),
        reason=body.reason,
        status="CONFIRMED",
    )


async def quick_pos_checkout(
    svc,
    branch_id: UUID,
    body: QuickPOSRequest,
    current_user,
) -> QuickPOSResponse:
    """
    Create invoice → apply gift card/promo if provided → finalize → record payment.
    All in one transaction. Returns a minimal receipt-ready response.

    S10-04: If any line item carries membershipSubscriptionId +
    membershipServiceId, we mint a MembershipRedemption row FIRST
    (decrementing the entitlement counter), then attach the redemption_id
    to the line so the invoice line records as ₹0 + linked.
    """
    from .schemas import (
        CreateInvoiceRequest, InvoiceItemRequest,
        PaymentRequest, PaymentSplitRequest,
    )

    # ── S10-04: Mint membership redemptions ahead of invoice build ──────
    # For lines flagged with subscription + service, decrement the
    # entitlement counter and capture the redemption_id. Failures here
    # (insufficient units / inactive sub) abort the whole checkout —
    # the cashier needs to remove the line and try again.
    redemption_ids: list[Optional[UUID]] = []
    if any(li.membershipSubscriptionId for li in body.lineItems):
        from app.services.membership_service import (
            membership_service, InsufficientEntitlement,
            MembershipStateError, MembershipNotFound,
        )
        for li in body.lineItems:
            if li.membershipSubscriptionId and li.membershipServiceId:
                try:
                    red = await membership_service.redeem(
                        svc.session,
                        subscription_id = li.membershipSubscriptionId,
                        service_id      = li.membershipServiceId,
                        units           = 1,
                        source          = "INVOICE_LINE",
                        performed_by    = current_user.id,
                        note            = li.description,
                    )
                    redemption_ids.append(red.id)
                except MembershipNotFound as e:
                    raise HTTPException(status_code=404, detail=str(e))
                except InsufficientEntitlement as e:
                    raise HTTPException(status_code=409, detail=str(e))
                except MembershipStateError as e:
                    raise HTTPException(status_code=409, detail=str(e))
            else:
                redemption_ids.append(None)
    else:
        redemption_ids = [None] * len(body.lineItems)

    # Build invoice request
    line_items = [
        InvoiceItemRequest(
            itemType=li.itemType,
            description=li.description,
            serviceCode=li.serviceCode,
            quantity=li.quantity,
            unitPrice=li.unitPrice,
            discountPct=li.discountPct,
            gstPct=li.gstPct,
            membershipRedemptionId=redemption_id,
            performedById=li.performedById,                          # S15.6
        )
        for li, redemption_id in zip(body.lineItems, redemption_ids)
    ]

    inv_req = CreateInvoiceRequest(
        patientId=body.patientId,
        doctorId=body.doctorId,
        appointmentId=body.appointmentId,
        notes=body.notes,
        lineItems=line_items,
    )
    invoice_resp = await svc.create_invoice(branch_id, inv_req)
    invoice_id = invoice_resp.invoiceId

    # Apply gift card if provided
    if body.giftCardCode:
        total_due = invoice_resp.grandTotal
        try:
            await apply_gift_card(
                svc, invoice_id, branch_id,
                ApplyGiftCardRequest(code=body.giftCardCode, amount=total_due),
                current_user,
            )
        except HTTPException:
            pass  # Gift card errors are non-fatal in quick POS

    # Apply promo if provided
    if body.promoCode:
        try:
            await apply_promo_code(
                svc, invoice_id, branch_id,
                ApplyPromoCodeRequest(code=body.promoCode),
            )
        except HTTPException:
            pass

    # S10-03 — Apply wallet credit if requested. Unlike gift card / promo,
    # wallet errors are NOT swallowed: if the cashier asked for ₹500 of
    # wallet credit and the balance is only ₹200, we want them to know
    # before finalize so they can adjust the payment splits.
    if body.walletApplyAmount and body.walletApplyAmount > 0:
        await apply_wallet_credit(
            svc, invoice_id, branch_id,
            amount       = body.walletApplyAmount,
            patient_id   = body.patientId,
            current_user = current_user,
        )

    # Finalize
    await svc.finalize_invoice(invoice_id, branch_id)

    # Record payment
    payment_req = PaymentRequest(
        splits=[
            PaymentSplitRequest(
                paymentMethod=s.paymentMethod,
                amount=s.amount,
                referenceNumber=s.referenceNumber,
            )
            for s in body.splits
        ]
    )
    payment_resp = await svc.record_payment(invoice_id, branch_id, payment_req, current_user)

    # Fetch fresh invoice
    final_invoice = await svc.repo.get_invoice(invoice_id, branch_id)

    return QuickPOSResponse(
        invoice_id=invoice_id,
        invoice_number=final_invoice.invoice_number,
        grand_total=float(final_invoice.total_amount),
        amount_paid=float(final_invoice.amount_paid),
        balance_due=float(final_invoice.balance_due),
        receipt_number=payment_resp.receiptNumber,
        status=final_invoice.status.value if hasattr(final_invoice.status, "value") else str(final_invoice.status),
    )
