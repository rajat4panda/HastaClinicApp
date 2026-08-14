import type { InvoiceLineItemRequest, GstBreakdown, InvoiceStatus, PaymentMethod } from '../types/invoicing.types';

// ── GST Calculation ───────────────────────────────────────
export interface LineItemCalc {
  gross:       number;  // qty * unitPrice
  discountAmt: number;
  taxableAmt:  number;
  cgst:        number;
  sgst:        number;
  igst:        number;  // for inter-state (future)
  totalAmt:    number;
}

export function calcLineItem(item: Partial<InvoiceLineItemRequest>): LineItemCalc {
  const qty      = item.quantity   ?? 0;
  const up       = item.unitPrice  ?? 0;
  const discPct  = item.discountPct ?? 0;
  const gstPct   = item.gstPct     ?? 0;

  const gross       = qty * up;
  const discountAmt = gross * (discPct / 100);
  const taxableAmt  = gross - discountAmt;
  const gstAmt      = taxableAmt * (gstPct / 100);
  const cgst        = gstAmt / 2;
  const sgst        = gstAmt / 2;

  return {
    gross,
    discountAmt,
    taxableAmt,
    cgst,
    sgst,
    igst: 0,
    totalAmt: taxableAmt + gstAmt,
  };
}

export function calcInvoiceTotals(items: Partial<InvoiceLineItemRequest>[]) {
  return items.reduce(
    (acc, item) => {
      const c = calcLineItem(item);
      acc.subtotal      += c.gross;
      acc.totalDiscount += c.discountAmt;
      acc.totalTaxable  += c.taxableAmt;
      acc.totalCgst     += c.cgst;
      acc.totalSgst     += c.sgst;
      acc.totalIgst     += c.igst;
      acc.grandTotal    += c.totalAmt;
      return acc;
    },
    { subtotal: 0, totalDiscount: 0, totalTaxable: 0, totalCgst: 0, totalSgst: 0, totalIgst: 0, grandTotal: 0 }
  );
}

export function buildGstBreakdown(items: Partial<InvoiceLineItemRequest>[]): GstBreakdown[] {
  const map = new Map<number, GstBreakdown>();
  for (const item of items) {
    const slab = item.gstPct ?? 0;
    const c    = calcLineItem(item);
    const existing = map.get(slab) ?? { slab, taxable: 0, cgst: 0, sgst: 0, igst: 0, total: 0 };
    map.set(slab, {
      slab,
      taxable: existing.taxable + c.taxableAmt,
      cgst:    existing.cgst + c.cgst,
      sgst:    existing.sgst + c.sgst,
      igst:    existing.igst + c.igst,
      total:   existing.total + c.cgst + c.sgst + c.igst,
    });
  }
  return Array.from(map.values()).filter(b => b.slab > 0).sort((a, b) => a.slab - b.slab);
}

// ── Currency Formatting ───────────────────────────────────
export function formatINR(amount: number): string {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 2,
  }).format(amount);
}

export function formatINRCompact(amount: number): string {
  if (amount >= 100000) return `₹${(amount / 100000).toFixed(2)}L`;
  if (amount >= 1000)   return `₹${(amount / 1000).toFixed(1)}K`;
  return `₹${amount.toFixed(0)}`;
}

// ── Status Helpers ────────────────────────────────────────
export const INVOICE_STATUS_CONFIG: Record<InvoiceStatus, { label: string; color: string; bg: string }> = {
  DRAFT:           { label: 'Draft',          color: 'text-slate-600',  bg: 'bg-slate-100' },
  FINALIZED:       { label: 'Finalized',      color: 'text-blue-700',   bg: 'bg-blue-100'  },
  PARTIALLY_PAID:  { label: 'Partial',        color: 'text-amber-700',  bg: 'bg-amber-100' },
  PAID:            { label: 'Paid',           color: 'text-green-700',  bg: 'bg-green-100' },
  CANCELLED:       { label: 'Cancelled',      color: 'text-red-600',    bg: 'bg-red-100'   },
  REFUNDED:        { label: 'Refunded',       color: 'text-purple-700', bg: 'bg-purple-100'},
};

export const PAYMENT_METHOD_CONFIG: Record<PaymentMethod, { label: string; icon: string }> = {
  CASH:       { label: 'Cash',        icon: '💵' },
  CARD:       { label: 'Card',        icon: '💳' },
  UPI:        { label: 'UPI',         icon: '📱' },
  NETBANKING: { label: 'Net Banking', icon: '🏦' },
  INSURANCE:  { label: 'Insurance',  icon: '🛡️' },
  WALLET:     { label: 'Wallet',     icon: '👛' },
  CHEQUE:     { label: 'Cheque',     icon: '📄' },
};

export const GST_SLABS = [0, 5, 12, 18, 28] as const;

export function canEditInvoice(status: InvoiceStatus): boolean {
  return status === 'DRAFT';
}

export function canFinalizeInvoice(status: InvoiceStatus): boolean {
  return status === 'DRAFT';
}

export function canRecordPayment(status: InvoiceStatus): boolean {
  return status === 'FINALIZED' || status === 'PARTIALLY_PAID';
}

export function canCancelInvoice(status: InvoiceStatus): boolean {
  return status === 'DRAFT' || status === 'FINALIZED';
}
