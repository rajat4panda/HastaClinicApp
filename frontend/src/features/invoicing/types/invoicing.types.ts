// ─── Enums ────────────────────────────────────────────────
export type InvoiceStatus  = 'DRAFT' | 'FINALIZED' | 'PARTIALLY_PAID' | 'PAID' | 'CANCELLED' | 'REFUNDED';
export type PaymentMethod  = 'CASH' | 'CARD' | 'UPI' | 'NETBANKING' | 'INSURANCE' | 'WALLET' | 'CHEQUE';
export type PaymentStatus  = 'PENDING' | 'COMPLETED' | 'FAILED' | 'REFUNDED';
export type GstSlab        = 0 | 5 | 12 | 18 | 28;

// ─── Invoice Line Item ────────────────────────────────────
export interface InvoiceLineItemResponse {
  lineItemId:    number;
  invoiceId:     number;
  description:   string;
  serviceCode:   string | null;
  hsn:           string | null;
  quantity:      number;
  unitPrice:     number;
  discountPct:   number;
  discountAmt:   number;
  taxableAmt:    number;
  gstPct:        number;
  cgstAmt:       number;
  sgstAmt:       number;
  igstAmt:       number;
  totalAmt:      number;
  treatmentPlanItemId: number | null;
}

export interface InvoiceLineItemRequest {
  lineItemId?:        number;
  description:        string;
  serviceCode?:       string;
  hsn?:               string;
  quantity:           number;
  unitPrice:          number;
  discountPct?:       number;
  gstPct:             number;
  treatmentPlanItemId?: number;
}

// ─── Invoice ──────────────────────────────────────────────
export interface InvoiceResponse {
  invoiceId:        number;
  invoiceNumber:    string;
  branchId:         number;
  branchName:       string;
  patientId:        number;
  patientName:      string;
  patientPhone:     string;
  doctorId:         number | null;
  doctorName:       string | null;
  appointmentId:    number | null;
  encounterId:      number | null;
  treatmentPlanId:  number | null;
  invoiceDate:      string;
  dueDate:          string | null;
  status:           InvoiceStatus;
  subtotal:         number;
  totalDiscount:    number;
  totalTaxable:     number;
  totalCgst:        number;
  totalSgst:        number;
  totalIgst:        number;
  totalGst:         number;
  grandTotal:       number;
  amountPaid:       number;
  amountDue:        number;
  notes:            string | null;
  termsConditions:  string | null;
  lineItems:        InvoiceLineItemResponse[];
  payments:         PaymentResponse[];
  createdAt:        string;
  updatedAt:        string;
}

export interface InvoiceSummary {
  invoiceId:     number;
  invoiceNumber: string;
  patientName:   string;
  patientPhone:  string;
  doctorName:    string | null;
  invoiceDate:   string;
  status:        InvoiceStatus;
  grandTotal:    number;
  amountPaid:    number;
  amountDue:     number;
  branchId:      number;
}

export interface CreateInvoiceRequest {
  branchId:        number;
  patientId:       number;
  doctorId?:       number;
  appointmentId?:  number;
  encounterId?:    number;
  treatmentPlanId?: number;
  invoiceDate:     string;
  dueDate?:        string;
  notes?:          string;
  termsConditions?: string;
  lineItems:       InvoiceLineItemRequest[];
}

export interface UpdateInvoiceRequest extends CreateInvoiceRequest {}

// ─── Payment ──────────────────────────────────────────────
export interface PaymentResponse {
  paymentId:        number;
  invoiceId:        number;
  invoiceNumber:    string;
  paymentDate:      string;
  amount:           number;
  paymentMethod:    PaymentMethod;
  status:           PaymentStatus;
  referenceNumber:  string | null;
  notes:            string | null;
  createdAt:        string;
}

export interface RecordPaymentRequest {
  paymentDate:     string;
  amount:          number;
  paymentMethod:   PaymentMethod;
  referenceNumber?: string;
  notes?:          string;
}

// ─── Filters ──────────────────────────────────────────────
export interface InvoiceFilters {
  branchId?:   number;
  patientId?:  number;
  status?:     InvoiceStatus;
  dateFrom?:   string;
  dateTo?:     string;
  search?:     string;
  page?:       number;
  size?:       number;
}

// ─── Summary stats ────────────────────────────────────────
export interface InvoiceDashboardStats {
  totalInvoiced:   number;
  totalCollected:  number;
  totalDue:        number;
  draftCount:      number;
  partialCount:    number;
  overdueCount:    number;
}

// ─── GST breakdown ────────────────────────────────────────
export interface GstBreakdown {
  slab:     number;
  taxable:  number;
  cgst:     number;
  sgst:     number;
  igst:     number;
  total:    number;
}
