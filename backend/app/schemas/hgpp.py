"""
HGPP doctor-pay schemas — S31-04.

Money and percentages travel as strings (Decimal fidelity across JSON),
same convention as the incentive schemas. The worksheet / statement /
year-summary payloads are dict passthroughs from the service (their
shape is service-defined and documented there); the write-side schemas
below are strict.
"""
from datetime import date
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class HgppSlabIn(BaseModel):
    threshold: Decimal
    bonus: Decimal


class HgppRateCardPut(BaseModel):
    name: str = Field(default="HGPP Rate Card", max_length=120)
    effective_from: date
    note: Optional[str] = None
    config: dict[str, Any]

    @field_validator("config")
    @classmethod
    def _slabs_are_lists(cls, v: dict[str, Any]) -> dict[str, Any]:
        for key in ("revenue_slabs", "conversion_slabs", "quality_slabs"):
            rows = v.get(key)
            if rows is not None and not isinstance(rows, list):
                raise ValueError(f"{key} must be a list of {{threshold, bonus}}")
        return v


class HgppParticipantUpsert(BaseModel):
    staff_id: UUID
    base_salary_monthly: Decimal = Field(ge=0)
    is_active: bool = True


class HgppParticipantOut(BaseModel):
    id: UUID
    staff_id: UUID
    staff_name: Optional[str] = None
    base_salary_monthly: Decimal
    is_active: bool

    model_config = {"from_attributes": True}


class HgppMonthlyInputsPut(BaseModel):
    """The MONTHLY INPUTS columns of the Doctor sheet."""
    consults_seen: Optional[int] = Field(default=None, ge=0)
    conversion_pct: Optional[Decimal] = Field(default=None, ge=0, le=1)
    repeat_patients: Optional[int] = Field(default=None, ge=0)
    google_reviews: Optional[int] = Field(default=None, ge=0)
    videos: Optional[int] = Field(default=None, ge=0)
    camps: Optional[int] = Field(default=None, ge=0)
    satisfaction_pct: Optional[Decimal] = Field(default=None, ge=0, le=1)
    responses: Optional[int] = Field(default=None, ge=0)


class HgppLockIn(BaseModel):
    note: Optional[str] = None


class HgppUnlockIn(BaseModel):
    note: str = Field(min_length=5, description="Mandatory audit reason")
