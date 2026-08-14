import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from '@/hooks/use-toast';
import { invoiceApi, paymentApi } from '../api/invoicingApi';
import type {
  CreateInvoiceRequest,
  UpdateInvoiceRequest,
  RecordPaymentRequest,
  InvoiceFilters,
} from '../types/invoicing.types';

// ── Query Keys ────────────────────────────────────────────
export const invoiceKeys = {
  all:            ['invoices'] as const,
  lists:          () => [...invoiceKeys.all, 'list'] as const,
  list:           (f: InvoiceFilters) => [...invoiceKeys.lists(), f] as const,
  byPatient:      (id: number) => [...invoiceKeys.all, 'patient', id] as const,
  byBranch:       (id: number) => [...invoiceKeys.all, 'branch', id] as const,
  detail:         (id: number) => [...invoiceKeys.all, 'detail', id] as const,
  payments:       (id: number) => [...invoiceKeys.all, 'payments', id] as const,
  stats:          (branchId: number, from: string, to: string) => [...invoiceKeys.all, 'stats', branchId, from, to] as const,
};

// ── Invoice Queries ───────────────────────────────────────
export const useInvoiceList = (filters: InvoiceFilters) =>
  useQuery({
    queryKey: invoiceKeys.list(filters),
    queryFn: () => invoiceApi.list(filters),
    placeholderData: prev => prev,
  });

export const useInvoicesByPatient = (patientId: number | undefined) =>
  useQuery({
    queryKey: invoiceKeys.byPatient(patientId!),
    queryFn: () => invoiceApi.getByPatient(patientId!),
    enabled: !!patientId,
  });

export const useInvoicesByBranch = (branchId: number | undefined, filters?: InvoiceFilters) =>
  useQuery({
    queryKey: invoiceKeys.byBranch(branchId!),
    queryFn: () => invoiceApi.getByBranch(branchId!, filters),
    enabled: !!branchId,
  });

export const useInvoiceDetail = (invoiceId: number | undefined) =>
  useQuery({
    queryKey: invoiceKeys.detail(invoiceId!),
    queryFn: () => invoiceApi.getById(invoiceId!),
    enabled: !!invoiceId,
  });

export const useInvoiceDashboardStats = (branchId: number | undefined, dateFrom: string, dateTo: string) =>
  useQuery({
    queryKey: invoiceKeys.stats(branchId!, dateFrom, dateTo),
    queryFn: () => invoiceApi.getDashboardStats(branchId!, dateFrom, dateTo),
    enabled: !!branchId && !!dateFrom && !!dateTo,
  });

// ── Invoice Mutations ─────────────────────────────────────
export const useCreateInvoice = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: CreateInvoiceRequest) => invoiceApi.create(data),
    onSuccess: (inv) => {
      qc.invalidateQueries({ queryKey: invoiceKeys.lists() });
      qc.invalidateQueries({ queryKey: invoiceKeys.byPatient(inv.patientId) });
      toast({ title: `Invoice ${inv.invoiceNumber} created` });
    },
    onError: () => toast({ title: 'Failed to create invoice', variant: 'destructive' }),
  });
};

export const useUpdateInvoice = (invoiceId: number) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: UpdateInvoiceRequest) => invoiceApi.update(invoiceId, data),
    onSuccess: (inv) => {
      qc.setQueryData(invoiceKeys.detail(invoiceId), inv);
      qc.invalidateQueries({ queryKey: invoiceKeys.lists() });
      toast({ title: 'Invoice updated' });
    },
    onError: () => toast({ title: 'Failed to update invoice', variant: 'destructive' }),
  });
};

export const useFinalizeInvoice = (invoiceId: number) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => invoiceApi.finalize(invoiceId),
    onSuccess: (inv) => {
      qc.setQueryData(invoiceKeys.detail(invoiceId), inv);
      qc.invalidateQueries({ queryKey: invoiceKeys.lists() });
      toast({ title: `Invoice ${inv.invoiceNumber} finalized` });
    },
    onError: () => toast({ title: 'Failed to finalize invoice', variant: 'destructive' }),
  });
};

export const useCancelInvoice = (invoiceId: number) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (reason?: string) => invoiceApi.cancel(invoiceId, reason),
    onSuccess: (inv) => {
      qc.setQueryData(invoiceKeys.detail(invoiceId), inv);
      qc.invalidateQueries({ queryKey: invoiceKeys.lists() });
      toast({ title: 'Invoice cancelled' });
    },
    onError: () => toast({ title: 'Failed to cancel invoice', variant: 'destructive' }),
  });
};

// ── Payment Mutations ─────────────────────────────────────
export const useRecordPayment = (invoiceId: number) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: RecordPaymentRequest) => paymentApi.record(invoiceId, data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: invoiceKeys.detail(invoiceId) });
      qc.invalidateQueries({ queryKey: invoiceKeys.lists() });
      qc.invalidateQueries({ queryKey: invoiceKeys.payments(invoiceId) });
      toast({ title: 'Payment recorded' });
    },
    onError: () => toast({ title: 'Failed to record payment', variant: 'destructive' }),
  });
};

export const usePaymentsByInvoice = (invoiceId: number | undefined) =>
  useQuery({
    queryKey: invoiceKeys.payments(invoiceId!),
    queryFn: () => paymentApi.listByInvoice(invoiceId!),
    enabled: !!invoiceId,
  });
