"""Pydantic schemas for the Quote engine (S7)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


# ─── Enums mirrored as sets (for OpenAPI clarity) ──────────────────────────


QUOTE_STATUSES = {"DRAFT", "SENT", "VIEWED", "ACCEPTED",
                  "DECLINED", "EXPIRED", "CANCELLED"}


# ─── Line item input ────────────────────────────────────────────────────────


class QuoteLineItemIn(BaseModel):
    """One line on a quote, as supplied by the staff app."""
    description:   str = Field(..., min_length=1, max_length=500)
    service_id:    UUID | None = None
    package_id:    UUID | None = None
    inventory_item_id: UUID | None = None
    hsn_sac_code:  str | None = Field(default=None, max_length=10)
    quantity:      Decimal = Field(default=Decimal("1"),  ge=Decimal("0.001"),
                                    decimal_places=3)
    unit_price:    Decimal = Field(default=Decimal("0"),  ge=Decimal("0"),
                                    decimal_places=2)
    discount_pct:  Decimal = Field(default=Decimal("0"),  ge=Decimal("0"),
                                    le=Decimal("100"), decimal_places=2)
    tax_pct:       Decimal = Field(default=Decimal("18"), ge=Decimal("0"),
                                    le=Decimal("100"), decimal_places=2)
    sort_order:    int = 0


# ─── Quote create / update ─────────────────────────────────────────────────


class QuoteCreate(BaseModel):
    """
    Body for POST /quotes (staff).

    Exactly one of patient_id / lead_id is required for the simple case.
    Both allowed if quote applies to a converted lead.
    """
    patient_id:        UUID | None = None
    lead_id:           UUID | None = None
    doctor_id:         UUID | None = None
    treatment_plan_id: UUID | None = None

    title:        str = Field(..., min_length=1, max_length=300)
    notes:        str | None = None
    terms:        str | None = None
    valid_days:   int = Field(default=14, ge=1, le=365,
                              description="Days from today the quote is valid")
    items:        list[QuoteLineItemIn] = Field(..., min_length=1, max_length=200)

    # ── S8: payment policy ──────────────────────────────────────────────────
    deposit_pct:  Decimal | None = Field(
        default=None,
        ge=Decimal("0"), le=Decimal("100"), decimal_places=2,
        description="0..100 — partial deposit on accept. Null = no deposit option",
    )
    allow_emi:    bool = Field(
        default=False,
        description="Show EMI options on the public accept page (only effective if total ≥ provider minimums)",
    )

    @model_validator(mode="after")
    def at_least_one_owner(self) -> "QuoteCreate":
        if self.patient_id is None and self.lead_id is None:
            raise ValueError("patient_id or lead_id is required")
        return self


class QuoteUpdate(BaseModel):
    """Partial update — DRAFT-only. Once SENT, only lifecycle actions apply."""
    title:      str | None = Field(default=None, max_length=300)
    notes:      str | None = None
    terms:      str | None = None
    valid_until: date | None = None
    items:      list[QuoteLineItemIn] | None = None


class QuotePaymentPolicyUpdate(BaseModel):
    """Body for POST /quotes/{id}/payment-policy. Editable in DRAFT or SENT."""
    deposit_pct: Decimal | None = Field(
        default=None,
        ge=Decimal("0"), le=Decimal("100"), decimal_places=2,
    )
    allow_emi:   bool = False


# ─── Lifecycle actions ─────────────────────────────────────────────────────


class QuoteSendIn(BaseModel):
    """Body for POST /quotes/{id}/send. Channels are advisory — empty
    means whatever default the comms service decides (WhatsApp first,
    SMS fallback)."""
    channels: list[str] | None = Field(
        default=None,
        description="['whatsapp', 'sms', 'email']; null = default policy",
    )
    message_override: str | None = Field(
        default=None,
        max_length=1000,
        description="Optional staff-prepended note in the message body",
    )


class QuoteDeclineIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class QuoteCancelIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class QuoteAcceptPublicIn(BaseModel):
    """
    Body for POST /public/quotes/{token}/accept. Customer-facing; no auth.
    The token is the lookup key. We accept an optional note from the
    customer (e.g. preferred call-back time) but require nothing else.
    """
    customer_note: str | None = Field(default=None, max_length=500)


class QuoteConvertIn(BaseModel):
    """Body for POST /quotes/{id}/convert-to-invoice."""
    # Most fields default from the quote; staff can override invoice
    # date and due date at conversion if needed (e.g. quote was sent
    # last month, invoice should carry today's date).
    invoice_date: date | None = None
    due_date:     date | None = None


# ─── Output ────────────────────────────────────────────────────────────────


class QuoteLineItemOut(BaseModel):
    id:           int
    sort_order:   int
    description:  str
    service_id:   UUID | None
    package_id:   UUID | None
    inventory_item_id: UUID | None
    hsn_sac_code: str | None
    quantity:     Decimal
    unit_price:   Decimal
    discount_pct: Decimal
    tax_pct:      Decimal
    line_total:   Decimal

    model_config = {"from_attributes": True}


class QuoteEventOut(BaseModel):
    id:           UUID
    quote_id:     UUID
    user_id:      UUID | None
    event_type:   str
    actor_label:  str
    notes:        str | None
    occurred_at:  datetime

    model_config = {"from_attributes": True}


class QuoteOut(BaseModel):
    """List / detail output. Excludes the accept_token by default —
    the token is sensitive (it's an authentication credential for the
    customer) and the dedicated /share endpoint returns it explicitly
    when needed."""
    id:                  UUID
    branch_id:           UUID
    patient_id:          UUID | None
    lead_id:             UUID | None
    doctor_id:           UUID | None
    treatment_plan_id:   UUID | None

    quote_number:        str
    title:               str
    notes:               str | None
    terms:               str | None

    status:              str
    subtotal:            Decimal
    discount_amount:     Decimal
    tax_amount:          Decimal
    total:               Decimal
    currency:            str

    valid_until:         date
    sent_at:             datetime | None
    viewed_at:           datetime | None
    accepted_at:         datetime | None
    declined_at:         datetime | None
    expired_at:          datetime | None
    cancelled_at:        datetime | None
    pdf_url:             str | None
    converted_invoice_id: UUID | None

    # ── S8: payment policy + captured timestamps ────────────────────────────
    deposit_pct:          Decimal | None
    deposit_amount:       Decimal | None
    deposit_collected_at: datetime | None
    paid_at:              datetime | None
    allow_emi:            bool

    created_at:          datetime
    updated_at:          datetime

    model_config = {"from_attributes": True}


class QuoteDetailOut(QuoteOut):
    """Full detail — includes line items and event timeline."""
    items:  list[QuoteLineItemOut] = Field(default_factory=list)
    events: list[QuoteEventOut]    = Field(default_factory=list)


class QuotePublicOut(BaseModel):
    """
    Subset returned to the customer on the public accept page. No
    internal IDs, no patient/lead PII beyond a friendly name, no
    accept_token (the caller already has it).
    """
    quote_number: str
    title:        str
    notes:        str | None
    terms:        str | None
    status:       str
    subtotal:     Decimal
    discount_amount: Decimal
    tax_amount:   Decimal
    total:        Decimal
    currency:     str
    valid_until:  date
    items:        list[QuoteLineItemOut]
    # Display fields rather than raw FKs.
    clinic_name:  str
    customer_name: str | None
    # ── S8: payment policy for the accept-page UI ───────────────────────────
    deposit_pct:          Decimal | None
    deposit_amount:       Decimal | None
    deposit_collected_at: datetime | None
    paid_at:              datetime | None
    allow_emi:            bool


class QuoteShareOut(BaseModel):
    """Returned by GET /quotes/{id}/share-link. Carries the accept_token
    so staff can copy-paste it into a custom message if they need to
    bypass the automated WhatsApp send."""
    accept_token: str
    public_url:   str   # absolute URL the staff can share
    pdf_url:      str | None
