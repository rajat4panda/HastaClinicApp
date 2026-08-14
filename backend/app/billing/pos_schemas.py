"""
billing/pos_schemas.py — Step 10 additions.
New schemas for wallet application, credit notes, and quick POS checkout.
"""
from __future__ import annotations

from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


# ── Apply wallet discount to a draft invoice ───────────────────────────────────

class ApplyGiftCardRequest(BaseModel):
    code:       str             # gift card code
    amount:     float = Field(..., gt=0)   # amount to apply (≤ card balance and ≤ balance_due)


class ApplyPromoCodeRequest(BaseModel):
    code:       str             # promo code
    order_amount: Optional[float] = None   # if None, uses invoice grandTotal


class ApplyWalletResponse(BaseModel):
    """Returned after applying a gift card or promo — updated invoice totals."""
    invoice_id:          UUID
    invoice_number:      str
    discount_applied:    float
    discount_type:       Literal["GIFT_CARD", "PROMO_CODE"]
    discount_label:      str    # e.g. "Gift Card GC-A3X9-K7MQ" or "Promo SAVE20"
    new_grand_total:     float
    new_balance_due:     float
    message:             str


# ── Credit note ────────────────────────────────────────────────────────────────

class CreditNoteRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)
    amount: Optional[float] = None   # None = full invoice amount; partial otherwise


class CreditNoteResponse(BaseModel):
    credit_note_id:     UUID
    credit_note_number: str
    original_invoice_id:  UUID
    original_invoice_number: str
    amount:             float
    reason:             str
    status:             str


# ── Quick POS checkout (create + finalize + pay in one request) ───────────────

PaymentMode = Literal["CASH", "CARD", "UPI", "BANK_TRANSFER", "PACKAGE", "COMPLIMENTARY"]


class POSSplitRequest(BaseModel):
    paymentMethod:   PaymentMode
    amount:          float
    referenceNumber: Optional[str] = None


class QuickPOSLineItem(BaseModel):
    description:  str
    quantity:     float = 1
    unitPrice:    float = 0
    discountPct:  float = 0
    gstPct:       float = 0
    serviceCode:  Optional[str] = None
    itemType:     str = "SERVICE"
    # ── S10-04 — membership redemption ─────────────────────────────────
    # Set when this line was covered by an active membership entitlement.
    # When present: the line is recorded as MEMBERSHIP_REDEMPTION,
    # total_amount forced to 0, and the redemption_id is stamped on the
    # invoice_item row for traceability + receipt display.
    membershipSubscriptionId:  Optional[UUID] = None
    membershipServiceId:       Optional[UUID] = None
    # ── S15.6 — staff attribution for commission ────────────────────────
    # Set when the cashier/therapist explicitly attributes this line to
    # the performing staff. When unset, the S14 incentive engine falls
    # back to the source appointment's doctor_id. When set, this wins.
    performedById:             Optional[UUID] = None


class QuickPOSRequest(BaseModel):
    patientId:      UUID
    doctorId:       Optional[UUID] = None
    appointmentId:  Optional[UUID] = None
    lineItems:      list[QuickPOSLineItem] = Field(default_factory=list)
    splits:         list[POSSplitRequest]
    giftCardCode:   Optional[str] = None          # applied before payment
    promoCode:      Optional[str] = None
    notes:          Optional[str] = None
    # S10-03 — apply N rupees of the patient's wallet balance to the
    # invoice. Backend clamps to (wallet balance, invoice balance_due).
    # Zero / unset means no wallet apply.
    walletApplyAmount: float = 0


class QuickPOSResponse(BaseModel):
    invoice_id:      UUID
    invoice_number:  str
    grand_total:     float
    amount_paid:     float
    balance_due:     float
    receipt_number:  Optional[str]
    status:          str
