import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import apiClient from '@/lib/axios';

export type InvoiceStatus = 'DRAFT' | 'CONFIRMED' | 'PARTIALLY_PAID' | 'PAID' | 'CANCELLED';
export type PaymentMethod = 'CASH' | 'CARD' | 'UPI' | 'BANK_TRANSFER' | 'PACKAGE' | 'COMPLIMENTARY';
export type InvoiceItemType = 'SERVICE' | 'PRODUCT' | 'PACKAGE_PURCHASE' | 'PACKAGE_REDEMPTION' | 'DISCOUNT';

export interface InvoiceLineItemRequest {
  lineItemId?: number;
  itemType?: InvoiceItemType;
  description: string;
  serviceCode?: string;
  hsn?: string;
  quantity: number;
  unitPrice: number;
  discountPct?: number;
  gstPct?: number;
  packageId?: string | null;
  treatmentPlanItemId?: number | null;
}
export interface CreateInvoicePayload {
  patientId: string;
  doctorId?: string | null;
  appointmentId?: string | null;
  encounterId?: string | null;
  treatmentPlanId?: string | null;
  invoiceDate?: string;
  dueDate?: string;
  notes?: string;
  termsConditions?: string;
  lineItems: InvoiceLineItemRequest[];
}

export interface PaymentSplitRequest {
  paymentMethod: PaymentMethod;
  amount: number;
  referenceNumber?: string | null;
  gatewayTxnId?: string | null;
  remarks?: string | null;
}

export interface PaymentSplitResponse {
  splitId?: string;
  paymentMethod: PaymentMethod;
  amount: number;
  referenceNumber?: string | null;
  gatewayTxnId?: string | null;
  remarks?: string | null;
}

export interface PaymentResponse {
  paymentId: string;
  invoiceId: string;
  invoiceNumber: string;
  paymentDate: string;
  amount: number;
  totalAmount?: number;
  paymentMethod: PaymentMethod;
  status: string;
  receiptNumber?: string | null;
  referenceNumber?: string | null;
  notes?: string | null;
  createdAt: string;
  splits?: PaymentSplitResponse[];
  isSplitPayment?: boolean;
}
export interface InvoiceLineItemResponse { lineItemId: number; invoiceId: string; itemType: InvoiceItemType; description: string; serviceCode?: string | null; hsn?: string | null; quantity: number; unitPrice: number; discountPct: number; discountAmt: number; taxableAmt: number; gstPct: number; cgstAmt: number; sgstAmt: number; igstAmt: number; totalAmt: number; packageId?: string | null; treatmentPlanItemId?: number | null; }
export interface InvoiceResponse { invoiceId: string; invoiceNumber: string; branchId: string; branchName: string; patientId: string; patientName: string; patientPhone: string; doctorId?: string | null; doctorName?: string | null; appointmentId?: string | null; encounterId?: string | null; treatmentPlanId?: string | null; invoiceDate: string; dueDate?: string | null; status: InvoiceStatus; subtotal: number; totalDiscount: number; totalTaxable: number; totalCgst: number; totalSgst: number; totalIgst: number; totalGst: number; grandTotal: number; amountPaid: number; amountDue: number; notes?: string | null; termsConditions?: string | null; pdfUrl?: string | null; cancelledReason?: string | null; lineItems: InvoiceLineItemResponse[]; payments: PaymentResponse[]; createdAt: string; updatedAt: string; }
export interface InvoiceListResponse { items: InvoiceResponse[]; total: number; page: number; page_size: number; pages: number; }
export interface PdfInfoResponse { invoiceId: string; invoiceNumber: string; pdfUrl?: string | null; status: string; }
export interface ReconciliationSummary {
  reconciliationDate: string;
  branchId: string;
  totalsByMode: Record<string, number>;
  grandTotal: number;
  invoiceCount: number;
  paymentCount: number;
  appointmentCount: number;
  newPatients: number;
  reconciled: boolean;
  reconciledAt?: string | null;
  reconciledByUserId?: string | null;
  notes?: string | null;
  receiptCount?: number;
  pendingPaymentCount?: number;
  failedPaymentCount?: number;
  varianceAmount?: number;
  closureStatus?: string | null;
  exceptionsCount?: number;
  closureSnapshot?: Record<string, unknown> | null;
}

export interface FinanceExceptionResponse {
  code: string;
  severity: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL' | string;
  message: string;
  paymentId?: string | null;
  invoiceId?: string | null;
  receiptNumber?: string | null;
  businessDate?: string | null;
}

export interface PaymentTransaction {
  paymentId: string;
  invoiceId: string;
  invoiceNumber: string;
  patientId: string;
  patientName: string;
  paymentDate: string;
  businessDate?: string;
  amount: number;
  totalAmount?: number;
  paymentMethod: PaymentMethod;
  status: string;
  receiptNumber?: string | null;
  referenceNumber?: string | null;
  notes?: string | null;
  createdAt: string;
  splitCount?: number;
  reconciliationStatus?: string | null;
  exceptionFlags?: string[];
  splits?: PaymentSplitResponse[];
}
export interface PaymentTransactionListResponse { items: PaymentTransaction[]; total: number; page: number; page_size: number; pages: number; }

const keys = {
  all: ['invoices'] as const,
  list: (params: object) => ['invoices', 'list', params] as const,
  detail: (id?: string) => ['invoices', 'detail', id] as const,
  invoicePayments: (invoiceId?: string) => ['payments', 'invoice', invoiceId] as const,
  reconciliationSummary: (date: string) => ['payments', 'reconciliation', 'summary', date] as const,
  reconciliationList: (days: number) => ['payments', 'reconciliation', 'list', days] as const,
  reconciliationExceptions: (params: object) => ['payments', 'reconciliation', 'exceptions', params] as const,
  paymentTransactions: (params: object) => ['payments', 'transactions', params] as const,
};

export function useInvoices(params: {page?: number; page_size?: number; search?: string; status?: string}) {
  return useQuery({ queryKey: keys.list(params), queryFn: ()=> apiClient.get<InvoiceListResponse>('/invoices', {params}).then(r=>r.data) });
}
export function useInvoice(id?: string) {
  return useQuery({ queryKey: keys.detail(id), queryFn: ()=> apiClient.get<InvoiceResponse>(`/invoices/${id}`).then(r=>r.data), enabled: !!id });
}
export function useCreateInvoice() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (payload: CreateInvoicePayload)=> apiClient.post<InvoiceResponse>('/invoices', payload).then(r=>r.data), onSuccess:(data)=>{ qc.invalidateQueries({queryKey:['invoices']}); qc.setQueryData(keys.detail(data.invoiceId), data);} });
}
export function useCreateInvoiceFromEncounter(encounterId?: string) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: ()=> apiClient.post<InvoiceResponse>(`/invoices/from-encounter/${encounterId}`, { taxOptional: true }).then(r=>r.data), onSuccess:(data)=>{ qc.invalidateQueries({queryKey:['invoices']}); qc.setQueryData(keys.detail(data.invoiceId), data);} });
}
export function useUpdateInvoice(invoiceId?: string) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (payload: CreateInvoicePayload)=> apiClient.put<InvoiceResponse>(`/invoices/${invoiceId}`, payload).then(r=>r.data), onSuccess:(data)=>{ qc.invalidateQueries({queryKey:['invoices']}); qc.setQueryData(keys.detail(data.invoiceId), data);} });
}
export function useFinalizeInvoice(invoiceId?: string) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: ()=> apiClient.post<InvoiceResponse>(`/invoices/${invoiceId}/finalize`).then(r=>r.data), onSuccess:(data)=>{ qc.invalidateQueries({queryKey:['invoices']}); qc.setQueryData(keys.detail(data.invoiceId), data);} });
}
export function useCancelInvoice(invoiceId?: string) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (reason: string)=> apiClient.post<InvoiceResponse>(`/invoices/${invoiceId}/cancel`, { reason }).then(r=>r.data), onSuccess:(data)=>{ qc.invalidateQueries({queryKey:['invoices']}); qc.setQueryData(keys.detail(data.invoiceId), data);} });
}
export function useInvoicePdfInfo(invoiceId?: string) {
  return useMutation({ mutationFn: ()=> apiClient.get<PdfInfoResponse>(`/invoices/${invoiceId}/pdf`).then(r=>r.data) });
}
export function useRecordPayment(invoiceId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: {amount?:number; paymentDate:string; paymentMethod?:PaymentMethod; referenceNumber?:string; notes?:string; splits?: PaymentSplitRequest[]}) => apiClient.post<PaymentResponse>(`/invoices/${invoiceId}/payments`, payload).then(r=>r.data),
    onSuccess:()=>{ qc.invalidateQueries({queryKey:['invoices']}); qc.invalidateQueries({queryKey:['payments']}); if (invoiceId) qc.invalidateQueries({queryKey: keys.detail(invoiceId)}); }
  });
}

export function useInvoicePayments(invoiceId?: string) {
  return useQuery({ queryKey: keys.invoicePayments(invoiceId), queryFn: ()=> apiClient.get<PaymentResponse[]>(`/invoices/${invoiceId}/payments`).then(r=>r.data), enabled: !!invoiceId });
}

export function usePaymentReconciliationSummary(date: string) {
  return useQuery({ queryKey: keys.reconciliationSummary(date), queryFn: ()=> apiClient.get<ReconciliationSummary>('/payments/reconciliation/summary', { params: { date } }).then(r=>r.data), enabled: !!date });
}

export function useClosePaymentReconciliation(date: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { notes?: string }) => apiClient.post<ReconciliationSummary>('/payments/reconciliation/close', payload, { params: { date } }).then(r=>r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['payments'] });
      qc.invalidateQueries({ queryKey: ['invoices'] });
    },
  });
}

export function useReconciliationHistory(days = 7) {
  return useQuery({ queryKey: keys.reconciliationList(days), queryFn: ()=> apiClient.get<ReconciliationSummary[]>('/payments/reconciliations', { params: { days } }).then(r=>r.data) });
}

export function usePaymentTransactions(params: { date: string; payment_method?: string; status?: string; page?: number; page_size?: number }) {
  return useQuery({ queryKey: keys.paymentTransactions(params), queryFn: ()=> apiClient.get<PaymentTransactionListResponse>('/payments/transactions', { params }).then(r=>r.data), enabled: !!params.date });
}

export function usePaymentExceptions(params: { date: string; severity?: string; status?: string; payment_method?: string }) {
  return useQuery({ queryKey: keys.reconciliationExceptions(params), queryFn: ()=> apiClient.get<FinanceExceptionResponse[]>('/payments/reconciliation/exceptions', { params }).then(r=>r.data), enabled: !!params.date });
}
