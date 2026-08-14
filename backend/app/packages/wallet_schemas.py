"""
Wallet module Pydantic v2 schemas — Step 9.
Covers: MembershipTier, PatientMembership, GiftCard, PromoCode, PatientWallet.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ── Membership tier ───────────────────────────────────────────────────────────

class MembershipTierCreate(BaseModel):
    name:               str     = Field(..., max_length=200)
    description:        Optional[str] = None
    billing_cycle:      str     = Field("MONTHLY", pattern="^(MONTHLY|ANNUAL|ONE_TIME)$")
    price:              Decimal = Field(..., ge=0)
    gst_rate:           Decimal = Field(Decimal("18.0"), ge=0)
    discount_pct:       Decimal = Field(Decimal("0"), ge=0, le=100)
    free_consultations: int     = Field(0, ge=0)
    perks:              list[str] = Field(default_factory=list)
    is_active:          bool    = True


class MembershipTierUpdate(BaseModel):
    name:               Optional[str]     = None
    description:        Optional[str]     = None
    discount_pct:       Optional[Decimal] = None
    free_consultations: Optional[int]     = None
    perks:              Optional[list[str]] = None
    is_active:          Optional[bool]    = None


class MembershipTierResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                 UUID
    branch_id:          UUID
    name:               str
    description:        Optional[str]
    billing_cycle:      str
    price:              Decimal
    gst_rate:           Decimal
    discount_pct:       Decimal
    free_consultations: int
    perks:              list[str] = Field(default_factory=list)
    is_active:          bool
    created_at:         datetime.datetime
    updated_at:         datetime.datetime


# ── Patient membership ─────────────────────────────────────────────────────────

class PatientMembershipCreate(BaseModel):
    patient_id:  UUID
    tier_id:     UUID
    start_date:  datetime.date
    auto_renew:  bool = False
    notes:       Optional[str] = None
    invoice_id:  Optional[UUID] = None


class PatientMembershipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                 UUID
    patient_id:         UUID
    patient_name:       str = ""
    tier_id:            UUID
    tier_name:          str = ""
    billing_cycle:      str = ""
    discount_pct:       Decimal = Decimal("0")
    free_consultations: int = 0
    consultations_used: int = 0
    branch_id:          UUID
    start_date:         datetime.date
    end_date:           datetime.date
    status:             str
    auto_renew:         bool
    notes:              Optional[str]
    created_at:         datetime.datetime
    updated_at:         datetime.datetime


# ── Gift card ─────────────────────────────────────────────────────────────────

class GiftCardIssue(BaseModel):
    amount:                   Decimal = Field(..., gt=0)
    issued_to_patient_id:     Optional[UUID] = None
    expiry_date:              Optional[datetime.date] = None
    notes:                    Optional[str] = None


class GiftCardRedeem(BaseModel):
    amount:     Decimal = Field(..., gt=0)
    invoice_id: Optional[UUID] = None
    notes:      Optional[str] = None


class GiftCardTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:               UUID
    transaction_type: str
    amount:           Decimal
    balance_after:    Decimal
    notes:            Optional[str]
    created_at:       datetime.datetime


class GiftCardResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                   UUID
    branch_id:            UUID
    code:                 str
    initial_amount:       Decimal
    balance:              Decimal
    issued_to_patient_id: Optional[UUID]
    issued_to_name:       Optional[str] = None
    expiry_date:          Optional[datetime.date]
    is_active:            bool
    notes:                Optional[str]
    transactions:         list[GiftCardTransactionResponse] = Field(default_factory=list)
    created_at:           datetime.datetime
    updated_at:           datetime.datetime


# ── Promo code ────────────────────────────────────────────────────────────────

class PromoCodeCreate(BaseModel):
    code:                 str     = Field(..., max_length=50)
    description:          Optional[str] = None
    discount_type:        str     = Field(..., pattern="^(PCT|FIXED)$")
    discount_value:       Decimal = Field(..., gt=0)
    min_order_amount:     Decimal = Field(Decimal("0"), ge=0)
    max_discount_amount:  Optional[Decimal] = None
    usage_limit:          Optional[int] = None
    per_patient_limit:    int     = Field(1, ge=1)
    valid_from:           Optional[datetime.date] = None
    valid_until:          Optional[datetime.date] = None
    applicable_to:        str     = Field("ALL", pattern="^(ALL|PACKAGES|SERVICES)$")
    is_active:            bool    = True

    @field_validator("code")
    @classmethod
    def upper_code(cls, v: str) -> str:
        return v.strip().upper()


class PromoCodeValidateRequest(BaseModel):
    code:         str
    order_amount: Decimal
    patient_id:   UUID


class PromoCodeValidateResponse(BaseModel):
    valid:            bool
    code:             str
    discount_type:    Optional[str] = None
    discount_value:   Optional[Decimal] = None
    discount_amount:  Decimal = Decimal("0")  # actual amount to deduct
    message:          str = ""


class PromoCodeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                  UUID
    branch_id:           UUID
    code:                str
    description:         Optional[str]
    discount_type:       str
    discount_value:      Decimal
    min_order_amount:    Decimal
    max_discount_amount: Optional[Decimal]
    usage_limit:         Optional[int]
    usage_count:         int
    per_patient_limit:   int
    valid_from:          Optional[datetime.date]
    valid_until:         Optional[datetime.date]
    is_active:           bool
    applicable_to:       str
    created_at:          datetime.datetime
    updated_at:          datetime.datetime


# ── Patient wallet (aggregated view) ─────────────────────────────────────────

class WalletPackageItem(BaseModel):
    patient_package_id: UUID
    package_name:       str
    category:           str
    sessions_remaining: int
    sessions_total:     int
    expiry_date:        datetime.date
    status:             str


class WalletMembershipItem(BaseModel):
    patient_membership_id: UUID
    tier_name:             str
    billing_cycle:         str
    discount_pct:          Decimal
    free_consultations:    int
    consultations_used:    int
    end_date:              datetime.date
    status:                str


class WalletGiftCardItem(BaseModel):
    gift_card_id: UUID
    code:         str
    balance:      Decimal
    expiry_date:  Optional[datetime.date]


class PatientWalletResponse(BaseModel):
    patient_id:        UUID
    patient_name:      str
    packages:          list[WalletPackageItem]     = Field(default_factory=list)
    active_membership: Optional[WalletMembershipItem] = None
    gift_cards:        list[WalletGiftCardItem]    = Field(default_factory=list)
    total_gift_balance: Decimal                    = Decimal("0")
    active_promo:      Optional[str]               = None   # convenience field
