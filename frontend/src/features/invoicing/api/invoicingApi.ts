import axios from '@/lib/axios';
import type {
  InvoiceResponse,
  InvoiceSummary,
  CreateInvoiceRequest,
  UpdateInvoiceRequest,
  RecordPaymentRequest,
  PaymentResponse,
  InvoiceFilters,
  InvoiceDashboardStats,
} from '../types/invoicing.types';

const BASE = '/api/v1/invoices';
const PAYMENTS_BASE = '/api/v1/payments';

// ── Invoice API ───────────────────────────────────────────
export const invoiceApi = {
  create: (data: CreateInvoiceRequest) =>
    axios.post<InvoiceResponse>(BASE, data).then(r => r.data),

  getById: (invoiceId: number) =>
    axios.get<InvoiceResponse>(`${BASE}/${invoiceId}`).then(r => r.data),

  getByNumber: (invoiceNumber: string) =>
    axios.get<InvoiceResponse>(`${BASE}/by-number/${invoiceNumber}`).then(r => r.data),

  list: (filters: InvoiceFilters) =>
    axios.get<{ content: InvoiceSummary[]; totalElements: number; totalPages: number }>(BASE, {
      params: filters,
    }).then(r => r.data),

  getByPatient: (patientId: number) =>
    axios.get<InvoiceSummary[]>(`${BASE}/by-patient/${patientId}`).then(r => r.data),

  getByBranch: (branchId: number, filters?: Omit<InvoiceFilters, 'branchId'>) =>
    axios.get<InvoiceSummary[]>(`${BASE}/by-branch/${branchId}`, { params: filters }).then(r => r.data),

  update: (invoiceId: number, data: UpdateInvoiceRequest) =>
    axios.put<InvoiceResponse>(`${BASE}/${invoiceId}`, data).then(r => r.data),

  finalize: (invoiceId: number) =>
    axios.post<InvoiceResponse>(`${BASE}/${invoiceId}/finalize`).then(r => r.data),

  cancel: (invoiceId: number, reason?: string) =>
    axios.post<InvoiceResponse>(`${BASE}/${invoiceId}/cancel`, { reason }).then(r => r.data),

  getDashboardStats: (branchId: number, dateFrom: string, dateTo: string) =>
    axios.get<InvoiceDashboardStats>(`${BASE}/stats`, {
      params: { branchId, dateFrom, dateTo },
    }).then(r => r.data),
};

// ── Payment API ───────────────────────────────────────────
export const paymentApi = {
  record: (invoiceId: number, data: RecordPaymentRequest) =>
    axios.post<PaymentResponse>(`${BASE}/${invoiceId}/payments`, data).then(r => r.data),

  listByInvoice: (invoiceId: number) =>
    axios.get<PaymentResponse[]>(`${BASE}/${invoiceId}/payments`).then(r => r.data),

  listByBranch: (branchId: number, dateFrom?: string, dateTo?: string) =>
    axios.get<PaymentResponse[]>(`${PAYMENTS_BASE}/by-branch/${branchId}`, {
      params: { dateFrom, dateTo },
    }).then(r => r.data),

  refund: (paymentId: number, reason?: string) =>
    axios.post<PaymentResponse>(`${PAYMENTS_BASE}/${paymentId}/refund`, { reason }).then(r => r.data),
};
