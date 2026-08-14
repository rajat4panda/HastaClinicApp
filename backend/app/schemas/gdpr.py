"""Pydantic schemas for GDPR export + erasure endpoints."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


# ─── Request ────────────────────────────────────────────────────────────────


class DeletionRequest(BaseModel):
    """Body for POST /api/v1/customer/me/delete."""
    reason: str | None = Field(
        default=None,
        max_length=2000,
        description="Optional free-text reason; stored verbatim for audit.",
    )
    confirm_phrase: str = Field(
        ...,
        description="Must be the exact phrase 'DELETE MY ACCOUNT' to prevent accidental triggering.",
    )


class CancelDeletionRequest(BaseModel):
    """Body for POST /api/v1/customer/me/delete/cancel."""
    reason: str | None = Field(default=None, max_length=2000)


# ─── Response: status ───────────────────────────────────────────────────────


class DeletionStatusResponse(BaseModel):
    has_pending_request: bool
    status: str | None = None              # REQUESTED | CANCELLED | ANONYMIZED
    requested_at: datetime | None = None
    scheduled_anonymization_at: datetime | None = None
    days_remaining: int | None = None      # None if no pending request


# ─── Response: export ───────────────────────────────────────────────────────


class CustomerProfileSnapshot(BaseModel):
    id: UUID
    phone: str
    country_code: str
    full_name: str | None
    email: str | None
    dob: date | None
    gender: str | None
    address: str | None
    emergency_contact_name: str | None
    emergency_contact_phone: str | None
    medical_history: dict[str, Any] | None
    allergies: list[Any] | dict[str, Any] | None
    preferences: dict[str, Any] | None
    is_verified: bool
    created_at: datetime
    updated_at: datetime


class AppointmentRecord(BaseModel):
    id: UUID
    branch_name: str | None
    service_name: str | None
    doctor_name: str | None
    scheduled_at: datetime
    status: str
    duration_min: int | None
    notes: str | None


class InvoiceRecord(BaseModel):
    id: UUID
    invoice_no: str
    invoice_date: date
    gross_amount: float
    net_amount: float
    status: str
    pdf_url: str | None


class PackageRecord(BaseModel):
    id: UUID
    package_name: str
    purchased_at: datetime
    sessions_total: int
    sessions_used: int
    expires_at: datetime | None
    status: str


class WalletTransactionRecord(BaseModel):
    id: UUID
    occurred_at: datetime
    amount: float
    direction: str       # CREDIT | DEBIT
    reason: str
    balance_after: float


class CustomerDataExport(BaseModel):
    """Full GDPR Article 15 / 20 export. Returned as JSON; UI can download as file."""
    generated_at: datetime
    schema_version: str = "1.0"
    profile: CustomerProfileSnapshot
    appointments: list[AppointmentRecord]
    invoices: list[InvoiceRecord]
    packages: list[PackageRecord]
    wallet_transactions: list[WalletTransactionRecord]

    # Metadata about what was deliberately excluded and why — required to be
    # honest with the data subject under Art. 15.
    excluded: dict[str, str] = Field(
        default_factory=lambda: {
            "audit_log": (
                "Retained under Article 17(3)(e) for legal-claims defence; "
                "not part of the personal-data export."
            ),
            "internal_system_logs": (
                "Operational metrics and request logs do not contain personal "
                "data once anonymized; redaction makes them non-personal."
            ),
        }
    )


# ─── Response: deletion ─────────────────────────────────────────────────────


class DeletionRequestResponse(BaseModel):
    request_id: UUID
    status: str
    requested_at: datetime
    scheduled_anonymization_at: datetime
    message: str = (
        "Your account has been scheduled for deletion. You have 30 days to "
        "cancel by signing in again and choosing 'Cancel deletion'. After "
        "that, your personal data will be permanently anonymized and cannot "
        "be recovered."
    )
