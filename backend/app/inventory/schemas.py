"""
Inventory module Pydantic v2 schemas — Step 11.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Category ──────────────────────────────────────────────────────────────────

class CategoryCreate(BaseModel):
    name:        str = Field(..., max_length=200)
    description: Optional[str] = None


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id:          int
    branch_id:   UUID
    name:        str
    description: Optional[str]


# ── Inventory item ─────────────────────────────────────────────────────────────

class ItemCreate(BaseModel):
    name:             str     = Field(..., max_length=300)
    sku:              str     = Field(..., max_length=100)
    barcode:          Optional[str] = Field(None, max_length=100)
    unit:             str     = Field(..., max_length=50)
    category_id:      Optional[int] = None
    reorder_level:    Decimal = Field(Decimal("0"), ge=0)
    max_stock:        Optional[Decimal] = None
    unit_cost:        Optional[Decimal] = None
    supplier_contact: Optional[str] = Field(None, max_length=300)
    is_active:        bool = True
    notes:            Optional[str] = None


class ItemUpdate(BaseModel):
    name:             Optional[str]     = None
    barcode:          Optional[str]     = None
    unit:             Optional[str]     = None
    category_id:      Optional[int]     = None
    reorder_level:    Optional[Decimal] = None
    max_stock:        Optional[Decimal] = None
    unit_cost:        Optional[Decimal] = None
    supplier_contact: Optional[str]     = None
    is_active:        Optional[bool]    = None
    notes:            Optional[str]     = None


class ItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:               UUID
    branch_id:        UUID
    name:             str
    sku:              str
    barcode:          Optional[str]
    unit:             str
    category_id:      Optional[int]
    category_name:    Optional[str] = None
    reorder_level:    Decimal
    max_stock:        Optional[Decimal]
    current_stock:    Decimal
    unit_cost:        Optional[Decimal]
    supplier_contact: Optional[str]
    is_active:        bool
    notes:            Optional[str]
    is_low_stock:     bool = False    # computed: current_stock <= reorder_level
    created_at:       datetime.datetime
    updated_at:       datetime.datetime


# ── GRN ──────────────────────────────────────────────────────────────────────

class GRNItemRequest(BaseModel):
    inventory_item_id: UUID
    quantity_received: Decimal = Field(..., gt=0)
    unit_cost:         Decimal = Field(..., ge=0)
    batch_number:      Optional[str] = None
    expiry_date:       Optional[datetime.date] = None


class GRNCreate(BaseModel):
    supplier_name:       str = Field(..., max_length=300)
    supplier_invoice_no: Optional[str] = None
    received_date:       datetime.date
    notes:               Optional[str] = None
    items:               list[GRNItemRequest] = Field(..., min_length=1)


class GRNItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                int
    inventory_item_id: UUID
    item_name:         str = ""
    item_sku:          str = ""
    quantity_received: Decimal
    unit_cost:         Decimal
    total_cost:        Decimal
    batch_number:      Optional[str]
    expiry_date:       Optional[datetime.date]


class GRNResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                  UUID
    branch_id:           UUID
    grn_number:          str
    supplier_name:       str
    supplier_invoice_no: Optional[str]
    received_date:       datetime.date
    total_value:         Decimal
    notes:               Optional[str]
    items:               list[GRNItemResponse] = Field(default_factory=list)
    created_at:          datetime.datetime
    updated_at:          datetime.datetime


# ── Purchase Order ─────────────────────────────────────────────────────────────

class POItemRequest(BaseModel):
    inventory_item_id: UUID
    quantity_ordered:  Decimal = Field(..., gt=0)
    unit_cost:         Decimal = Field(..., ge=0)
    notes:             Optional[str] = None


class POCreate(BaseModel):
    supplier_name:    str = Field(..., max_length=300)
    supplier_contact: Optional[str] = None
    expected_date:    Optional[datetime.date] = None
    notes:            Optional[str] = None
    items:            list[POItemRequest] = Field(..., min_length=1)


class POStatusUpdate(BaseModel):
    status: str  # DRAFT | SENT | RECEIVED | CANCELLED


class POItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                int
    inventory_item_id: UUID
    item_name:         str = ""
    item_sku:          str = ""
    quantity_ordered:  Decimal
    unit_cost:         Decimal
    total_cost:        Decimal
    notes:             Optional[str]


class POResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:               UUID
    branch_id:        UUID
    po_number:        str
    supplier_name:    str
    supplier_contact: Optional[str]
    expected_date:    Optional[datetime.date]
    status:           str
    total_value:      Decimal
    notes:            Optional[str]
    grn_id:           Optional[UUID]
    items:            list[POItemResponse] = Field(default_factory=list)
    created_at:       datetime.datetime
    updated_at:       datetime.datetime


# ── Stock dispersal ────────────────────────────────────────────────────────────

class DispersalItemRequest(BaseModel):
    inventory_item_id: UUID
    quantity:          Decimal = Field(..., gt=0)


class DispersalCreate(BaseModel):
    dispersal_date:  datetime.date
    appointment_id:  Optional[UUID] = None
    notes:           Optional[str] = None
    items:           list[DispersalItemRequest] = Field(..., min_length=1)


class DispersalItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                int
    inventory_item_id: UUID
    item_name:         str = ""
    quantity:          Decimal
    unit_cost:         Optional[Decimal]
    # P3-10: batch traceability fields (populated when FEFO batches exist)
    grn_item_id:       Optional[int]         = None
    batch_number:      Optional[str]         = None
    expiry_date:       Optional[datetime.date] = None


class DispersalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:             UUID
    branch_id:      UUID
    appointment_id: Optional[UUID]
    dispersal_date: datetime.date
    notes:          Optional[str]
    items:          list[DispersalItemResponse] = Field(default_factory=list)
    created_at:     datetime.datetime
    updated_at:     datetime.datetime


# ── Stocktake (manual adjustment) ─────────────────────────────────────────────

class StocktakeItemRequest(BaseModel):
    inventory_item_id: UUID
    actual_qty:        Decimal = Field(..., ge=0)
    notes:             Optional[str] = None


class StocktakeRequest(BaseModel):
    items: list[StocktakeItemRequest] = Field(..., min_length=1)


class StocktakeResultItem(BaseModel):
    inventory_item_id: UUID
    item_name:         str
    previous_qty:      Decimal
    actual_qty:        Decimal
    variance:          Decimal


class StocktakeResponse(BaseModel):
    branch_id:    UUID
    conducted_at: datetime.datetime
    results:      list[StocktakeResultItem]


# ── Stock movement ─────────────────────────────────────────────────────────────

class MovementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:               UUID
    created_at:       datetime.datetime
    inventory_item_id: UUID
    item_name:        str = ""
    movement_type:    str
    quantity_delta:   Decimal
    stock_after:      Decimal
    reference_type:   Optional[str]
    notes:            Optional[str]


# ── Reorder alert ──────────────────────────────────────────────────────────────

class ReorderAlertResponse(BaseModel):
    inventory_item_id: UUID
    item_name:         str
    sku:               str
    unit:              str
    current_stock:     Decimal
    reorder_level:     Decimal
    supplier_contact:  Optional[str]
    deficit:           Decimal   # reorder_level - current_stock


# ── Expiry alert ───────────────────────────────────────────────────────────────

class ExpiryAlertResponse(BaseModel):
    grn_item_id:       int
    inventory_item_id: UUID
    item_name:         str
    batch_number:      Optional[str]
    expiry_date:       datetime.date
    quantity:          Decimal
    days_to_expiry:    int
