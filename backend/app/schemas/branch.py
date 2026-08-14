"""
Branch schemas — Super Admin CRUD payloads.

Target table: branches  (migration 001_create_branches.py + 035_deposit_policy_fields.py
+ 070_recommendation_whatsapp_toggles.py)

Used by app/api/v1/admin_branches.py.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints


# ─── Field constraints ────────────────────────────────────────────────────────
# `code` is a short identifier used inside patient codes (HAC-YYYY-NNNNN where the
# branch code is folded into the prefix). Kept uppercase-alnum, 2–20 chars.
BranchCode  = Annotated[str, StringConstraints(min_length=2, max_length=20,
                                               pattern=r"^[A-Z0-9_-]+$")]
BranchName  = Annotated[str, StringConstraints(min_length=2, max_length=200)]
Pincode     = Annotated[str, StringConstraints(min_length=4, max_length=10)]
PhoneStr    = Annotated[str, StringConstraints(min_length=7, max_length=20)]
GSTIN       = Annotated[str, StringConstraints(min_length=15, max_length=20)]


# ─── Create ───────────────────────────────────────────────────────────────────

class BranchCreate(BaseModel):
    """
    Payload for POST /admin/branches.
    `code` must be unique across the platform (DB uq_branches_code constraint).
    Policy knobs default at the DB level — omit them and the server uses
    deposit_forfeiture_pct=50.00 and rec_whatsapp_enabled=true.
    """
    name:    BranchName
    code:    BranchCode
    city:    str | None = Field(default=None, max_length=100)
    state:   str | None = Field(default=None, max_length=100)
    pincode: Pincode | None = None
    address: str | None = Field(default=None, max_length=2000)
    phone:   PhoneStr | None = None
    email:   EmailStr | None = None
    gstin:   GSTIN | None = None


# ─── Update (PATCH semantics: all fields optional) ────────────────────────────

class BranchUpdate(BaseModel):
    """
    PATCH /admin/branches/{id}. Only supplied fields are applied.
    `code` may be updated but the new value still has to satisfy the uniqueness
    constraint — the endpoint returns 409 on collision.
    """
    name:    BranchName | None = None
    code:    BranchCode | None = None
    city:    str | None = Field(default=None, max_length=100)
    state:   str | None = Field(default=None, max_length=100)
    pincode: Pincode | None = None
    address: str | None = Field(default=None, max_length=2000)
    phone:   PhoneStr | None = None
    email:   EmailStr | None = None
    gstin:   GSTIN | None = None

    # Policy knobs (advanced, surfaced on the edit screen only)
    deposit_forfeiture_pct: Decimal | None = Field(default=None, ge=0, le=100,
                                                   decimal_places=2)
    rec_whatsapp_enabled:   bool | None = None


# ─── Out ──────────────────────────────────────────────────────────────────────

class BranchOut(BaseModel):
    """Full branch record returned to the admin UI."""
    model_config = ConfigDict(from_attributes=True)

    id:        UUID
    name:      str
    code:      str
    address:   str | None
    city:      str | None
    state:     str | None
    pincode:   str | None
    phone:     str | None
    email:     str | None
    gstin:     str | None
    is_active: bool

    deposit_forfeiture_pct: Decimal
    rec_whatsapp_enabled:   bool

    created_at: datetime
    updated_at: datetime
