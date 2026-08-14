"""
Pydantic v2 schemas for the consent module (P3-16).

Request / response models used by ``app.consents.router`` and
``app.consents.service``. Separated from the SQLAlchemy models to keep
the API surface decoupled from the DB shape.
"""
from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ConsentKind(str, enum.Enum):
    GENERAL_INTAKE   = "GENERAL_INTAKE"
    LASER            = "LASER"
    INJECTABLES      = "INJECTABLES"
    CHEMICAL_PEEL    = "CHEMICAL_PEEL"
    SURGICAL         = "SURGICAL"
    DENTAL           = "DENTAL"
    PHOTOGRAPHY      = "PHOTOGRAPHY"
    MINOR_GUARDIAN   = "MINOR_GUARDIAN"
    DATA_PROCESSING  = "DATA_PROCESSING"
    OTHER            = "OTHER"


# ── Request ──────────────────────────────────────────────────────────────────


class CreateConsentRequest(BaseModel):
    """Body for POST /api/v1/consents.

    Either ``template_code`` or ``body_html`` must be provided. When the
    caller sends a template_code, the service renders the canonical
    template for that code at signing time and stores the result in
    ``body_html`` on the row. Either way, the row's ``body_html`` is
    the immutable legal record of what was signed.
    """

    patient_id:     UUID
    appointment_id: Optional[UUID] = None
    kind:           ConsentKind
    treatment_label: str = Field(min_length=1, max_length=200)

    template_code: Optional[str] = Field(
        default=None,
        description="Canonical template code, e.g. 'LASER_V1'. Ignored if body_html is set.",
    )
    body_html: Optional[str] = Field(
        default=None,
        description="Pre-rendered consent body HTML. Takes precedence over template_code.",
    )

    patient_name_at_signing: str = Field(min_length=1, max_length=200)
    signature_image_base64:  str = Field(
        min_length=10,
        description="Base64-encoded PNG of the signature pad output. "
                    "Must start with 'data:image/png;base64,' or be raw base64.",
    )


# ── Response ─────────────────────────────────────────────────────────────────


class ConsentResponse(BaseModel):
    """Row shape returned by GET/POST /api/v1/consents endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id:             UUID
    branch_id:      UUID
    patient_id:     UUID
    appointment_id: Optional[UUID] = None

    kind:                    ConsentKind
    treatment_label:         str
    patient_name_at_signing: str
    signature_image_url:     str

    signed_by_user_id: Optional[UUID] = None
    signed_at:         datetime
    ip_address:        Optional[str] = None

    pdf_url:           Optional[str] = None
    pdf_rendered_at:   Optional[datetime] = None
    pdf_ready:         bool = False


class ConsentListResponse(BaseModel):
    items: list[ConsentResponse]
    total: int


class ConsentTemplateInfo(BaseModel):
    code:       str
    kind:       ConsentKind
    title:      str
    summary:    str
