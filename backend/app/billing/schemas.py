from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

InvoiceStatus = Literal["DRAFT", "CONFIRMED", "PARTIALLY_PAID", "PAID", "CANCELLED"]
PaymentMode = Literal["CASH", "CARD", "UPI", "BANK_TRANSFER", "PACKAGE", "COMPLIMENTARY"]
PaymentStatus = Literal["SUCCESS", "FAILED", "PENDING", "REFUNDED", "REVERSED"]
InvoiceItemType = Literal["SERVICE", "PRODUCT", "PACKAGE_PURCHASE", "PACKAGE_REDEMPTION", "DISCOUNT"]
ReconciliationStatus = Literal["OPEN", "CLOSED", "POST_CLOSE"]
ClosureStatus = Literal["OPEN", "CLOSED"]


class InvoiceItemRequest(BaseModel):
    lineItemId: int | None = None
    itemType: InvoiceItemType = "SERVICE"
    description: str
    serviceCode: str | None = None
    hsn: str | None = None
    quantity: float = 1
    unitPrice: float = 0
    discountPct: float = 0
    gstPct: float = 0
    packageId: UUID | None = None
    treatmentPlanItemId: int | None = None
    # S10-04 — set when this line is covered by a membership entitlement.
    # The line will record total_amount=0 and the redemption_id will be
    # stamped on the persisted InvoiceItem for traceability.
    membershipRedemptionId: UUID | None = None
    # S15.6 — explicit staff attribution for commission.
    # The S14 incentive engine reads InvoiceItem.performed_by; when this
    # field is set, the engine uses it directly. When unset, the engine
    # falls back to the source appointment's doctor_id.
    performedById: UUID | None = None


class CreateInvoiceRequest(BaseModel):
    patientId: UUID
    doctorId: UUID | None = None
    appointmentId: UUID | None = None
    encounterId: UUID | None = None
    treatmentPlanId: UUID | None = None
    invoiceDate: str | None = None
    dueDate: str | None = None
    notes: str | None = None
    termsConditions: str | None = None
    lineItems: list[InvoiceItemRequest] = Field(default_factory=list)


class UpdateInvoiceRequest(CreateInvoiceRequest):
    pass


class CreateInvoiceFromEncounterRequest(BaseModel):
    notes: str | None = None
    taxOptional: bool = True


class CancelInvoiceRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class PdfInfoResponse(BaseModel):
    invoiceId: UUID
    invoiceNumber: str
    pdfUrl: str | None = None
    status: str


class PaymentSplitRequest(BaseModel):
    paymentMethod: PaymentMode
    amount: float
    referenceNumber: str | None = None
    gatewayTxnId: str | None = None
    remarks: str | None = None
    metadata: dict[str, Any] | None = None


class PaymentRequest(BaseModel):
    amount: float | None = None
    paymentDate: str | None = None
    paymentMethod: PaymentMode | None = None
    referenceNumber: str | None = None
    notes: str | None = None
    status: PaymentStatus | None = "SUCCESS"
    splits: list[PaymentSplitRequest] = Field(default_factory=list)


class PaymentSplitResponse(BaseModel):
    splitId: UUID
    paymentMethod: PaymentMode
    amount: float
    referenceNumber: str | None = None
    gatewayTxnId: str | None = None
    remarks: str | None = None
    metadata: dict[str, Any] | None = None


class PaymentResponse(BaseModel):
    paymentId: UUID
    invoiceId: UUID
    invoiceNumber: str
    paymentDate: str
    amount: float
    totalAmount: float
    paymentMethod: PaymentMode
    status: PaymentStatus
    receiptNumber: str | None = None
    referenceNumber: str | None = None
    notes: str | None = None
    createdAt: datetime
    postedByUserId: UUID | None = None
    businessDate: str | None = None
    isSplitPayment: bool = False
    splitCount: int = 0
    reconciliationStatus: ReconciliationStatus = "OPEN"
    splits: list[PaymentSplitResponse] = Field(default_factory=list)


class InvoiceLineItemResponse(BaseModel):
    lineItemId: int
    invoiceId: UUID
    itemType: InvoiceItemType
    description: str
    serviceCode: str | None = None
    hsn: str | None = None
    quantity: float
    unitPrice: float
    discountPct: float
    discountAmt: float
    taxableAmt: float
    gstPct: float
    cgstAmt: float
    sgstAmt: float
    igstAmt: float
    totalAmt: float
    packageId: UUID | None = None
    treatmentPlanItemId: int | None = None


class InvoiceResponse(BaseModel):
    invoiceId: UUID
    invoiceNumber: str
    branchId: UUID
    branchName: str
    patientId: UUID
    patientName: str
    patientPhone: str
    doctorId: UUID | None = None
    doctorName: str | None = None
    appointmentId: UUID | None = None
    encounterId: UUID | None = None
    treatmentPlanId: UUID | None = None
    invoiceDate: str
    dueDate: str | None = None
    status: InvoiceStatus
    subtotal: float
    totalDiscount: float
    totalTaxable: float
    totalCgst: float
    totalSgst: float
    totalIgst: float
    totalGst: float
    grandTotal: float
    amountPaid: float
    amountDue: float
    notes: str | None = None
    termsConditions: str | None = None
    pdfUrl: str | None = None
    cancelledReason: str | None = None
    lineItems: list[InvoiceLineItemResponse] = Field(default_factory=list)
    payments: list[PaymentResponse] = Field(default_factory=list)
    createdAt: datetime
    updatedAt: datetime


class InvoiceListResponse(BaseModel):
    items: list[InvoiceResponse]
    total: int
    page: int
    page_size: int
    pages: int


class DayReconciliationSummary(BaseModel):
    reconciliationDate: str
    branchId: UUID
    totalsByMode: dict[PaymentMode, float] = Field(default_factory=dict)
    grandTotal: float
    invoiceCount: int
    paymentCount: int
    receiptCount: int = 0
    pendingPaymentCount: int = 0
    failedPaymentCount: int = 0
    appointmentCount: int
    newPatients: int
    varianceAmount: float = 0
    exceptionsCount: int = 0
    closureStatus: ClosureStatus | None = None
    closureSnapshot: dict[str, Any] | None = None
    reconciled: bool = False
    reconciledAt: str | None = None
    reconciledByUserId: UUID | None = None
    notes: str | None = None


class ReconciliationCloseRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=1000)


class PaymentTransactionResponse(BaseModel):
    paymentId: UUID
    invoiceId: UUID
    invoiceNumber: str
    patientId: UUID
    patientName: str
    paymentDate: str
    amount: float
    totalAmount: float
    paymentMethod: PaymentMode
    status: PaymentStatus
    receiptNumber: str | None = None
    referenceNumber: str | None = None
    notes: str | None = None
    createdAt: datetime
    splitCount: int = 0
    businessDate: str | None = None
    reconciliationStatus: ReconciliationStatus = "OPEN"
    exceptionFlags: list[str] = Field(default_factory=list)


class PaymentTransactionListResponse(BaseModel):
    items: list[PaymentTransactionResponse]
    total: int
    page: int
    page_size: int
    pages: int


class FinanceExceptionResponse(BaseModel):
    code: str
    severity: str
    message: str
    paymentId: UUID | None = None
    invoiceId: UUID | None = None
    receiptNumber: str | None = None
    businessDate: str | None = None
