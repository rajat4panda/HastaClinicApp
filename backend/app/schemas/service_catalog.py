"""
Services catalog schemas — Step C2.
Public read schemas + staff write schemas.

P2-04: deposit_type, deposit_value, deposit_forfeiture_pct added to all
       relevant schemas so the admin UI can configure deposit policy per service.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


# ── Category schemas ───────────────────────────────────────────────────────────

class ServiceCategoryOut(BaseModel):
    id:          UUID
    name:        str
    description: str | None
    icon_url:    str | None
    sort_order:  int
    is_active:   bool

    model_config = {"from_attributes": True}


class ServiceCategoryCreate(BaseModel):
    name:        str = Field(..., min_length=1, max_length=100)
    description: str | None = None
    icon_url:    str | None = None
    sort_order:  int = 0


class ServiceCategoryUpdate(BaseModel):
    name:        str | None = None
    description: str | None = None
    icon_url:    str | None = None
    sort_order:  int | None = None
    is_active:   bool | None = None


# ── Service schemas ────────────────────────────────────────────────────────────

# Accepted deposit_type literals — mirrors the DB enum values.
DepositTypeLiteral = Literal["NONE", "FIXED", "PERCENT"]


class ServiceOut(BaseModel):
    id:                UUID
    branch_id:         UUID
    category_id:       UUID | None
    category_name:     str | None = None    # denormalised for convenience
    name:              str
    description:       str | None
    short_description: str | None
    price:             Decimal
    duration_minutes:  int
    gst_rate:          Decimal
    eligibility_notes: str | None
    contraindications: str | None
    preparation_notes: str | None
    aftercare_notes:   str | None
    image_url:         str | None
    sort_order:        int
    is_active:         bool
    is_bookable_online: bool

    # Deposit policy (P2-04)
    deposit_type:           str = "NONE"
    deposit_value:          Decimal = Decimal("0")
    deposit_forfeiture_pct: Decimal | None = None

    model_config = {"from_attributes": True}

    @classmethod
    def from_orm_with_category(cls, svc) -> "ServiceOut":
        data = cls.model_validate(svc)
        if svc.category:
            data.category_name = svc.category.name
        return data


class ServiceListOut(BaseModel):
    items:  list[ServiceOut]
    total:  int
    page:   int
    size:   int
    pages:  int


class ServiceCreate(BaseModel):
    category_id:       UUID | None = None
    name:              str = Field(..., min_length=1, max_length=200)
    description:       str | None = None
    short_description: str | None = Field(None, max_length=300)
    price:             Decimal = Field(..., gt=0)
    duration_minutes:  int = Field(60, gt=0)
    gst_rate:          Decimal = Field(Decimal("18.00"), ge=0)
    eligibility_notes: str | None = None
    contraindications: str | None = None
    preparation_notes: str | None = None
    aftercare_notes:   str | None = None
    image_url:         str | None = None
    sort_order:        int = 0
    is_bookable_online: bool = True

    # Deposit policy (P2-04) ─────────────────────────────────────────────────
    deposit_type:           DepositTypeLiteral = "NONE"
    deposit_value:          Decimal = Field(Decimal("0"), ge=0)
    deposit_forfeiture_pct: Decimal | None = Field(None, ge=0, le=100)

    @model_validator(mode="after")
    def validate_deposit_value(self) -> "ServiceCreate":
        if self.deposit_type == "PERCENT":
            if self.deposit_value < 0 or self.deposit_value > 100:
                raise ValueError("deposit_value must be 0–100 when deposit_type is PERCENT")
        if self.deposit_type == "NONE" and self.deposit_value != 0:
            raise ValueError("deposit_value must be 0 when deposit_type is NONE")
        return self


class ServiceUpdate(BaseModel):
    category_id:       UUID | None = None
    name:              str | None = None
    description:       str | None = None
    short_description: str | None = None
    price:             Decimal | None = None
    duration_minutes:  int | None = None
    gst_rate:          Decimal | None = None
    eligibility_notes: str | None = None
    contraindications: str | None = None
    preparation_notes: str | None = None
    aftercare_notes:   str | None = None
    image_url:         str | None = None
    sort_order:        int | None = None
    is_active:         bool | None = None
    is_bookable_online: bool | None = None

    # Deposit policy (P2-04)
    deposit_type:           DepositTypeLiteral | None = None
    deposit_value:          Decimal | None = Field(None, ge=0)
    deposit_forfeiture_pct: Decimal | None = Field(None, ge=0, le=100)
