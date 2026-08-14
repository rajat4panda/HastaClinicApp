import { useRef, useState } from 'react';
import { useReactToPrint } from 'react-to-print';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Separator } from '@/components/ui/separator';
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel,
  AlertDialogContent, AlertDialogDescription, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import {
  Printer, CheckCircle2, XCircle, CreditCard,
} from 'lucide-react';
import {
  useFinalizeInvoice,
  useCancelInvoice,
} from '../hooks/useInvoicing';
import {
  INVOICE_STATUS_CONFIG, PAYMENT_METHOD_CONFIG,
  formatINR, buildGstBreakdown,
  canFinalizeInvoice, canRecordPayment, canCancelInvoice,
} from '../utils/invoiceUtils';
import type { InvoiceResponse } from '../types/invoicing.types';
import PaymentModal from './PaymentModal';
import { format } from 'date-fns';

interface Props {
  invoice: InvoiceResponse;
}

// ── Print-safe component ──────────────────────────────────
function PrintableInvoice({ invoice }: Props) {
  const gstBreak = buildGstBreakdown(
    invoice.lineItems.map(li => ({
      quantity: li.quantity, unitPrice: li.unitPrice,
      discountPct: li.discountPct, gstPct: li.gstPct,
    }))
  );

  return (
    <div className="bg-white p-8 max-w-3xl mx-auto print:p-6 font-sans text-sm">
      {/* Header */}
      <div className="flex justify-between items-start mb-6">
        <div>
          <h1 className="text-2xl font-bold text-[#2E4057]">HASTA</h1>
          <p className="text-muted-foreground text-xs mt-0.5">{invoice.branchName}</p>
        </div>
        <div className="text-right">
          <div className="text-xl font-bold text-[#2E4057]">TAX INVOICE</div>
          <div className="text-base font-semibold text-[#048A81] mt-0.5">{invoice.invoiceNumber}</div>
          <div className="text-xs text-muted-foreground mt-0.5">
            Date: {format(new Date(invoice.invoiceDate), 'dd MMM yyyy')}
          </div>
        </div>
      </div>

      <Separator className="mb-4" />

      {/* Bill to */}
      <div className="grid grid-cols-2 gap-6 mb-6">
        <div>
          <p className="text-[10px] uppercase tracking-widest text-muted-foreground font-semibold mb-1">Bill To</p>
          <p className="font-semibold">{invoice.patientName}</p>
          <p className="text-muted-foreground text-xs">{invoice.patientPhone}</p>
        </div>
        {invoice.doctorName && (
          <div>
            <p className="text-[10px] uppercase tracking-widest text-muted-foreground font-semibold mb-1">Consulting Doctor</p>
            <p className="font-semibold">Dr. {invoice.doctorName}</p>
          </div>
        )}
      </div>

      {/* Line items */}
      <table className="w-full text-xs mb-6">
        <thead>
          <tr className="border-y bg-slate-50">
            <th className="py-2 px-2 text-left font-semibold">#</th>
            <th className="py-2 px-2 text-left font-semibold">Description</th>
            <th className="py-2 px-2 text-right font-semibold">HSN</th>
            <th className="py-2 px-2 text-right font-semibold">Qty</th>
            <th className="py-2 px-2 text-right font-semibold">Unit ₹</th>
            <th className="py-2 px-2 text-right font-semibold">Disc%</th>
            <th className="py-2 px-2 text-right font-semibold">Taxable</th>
            <th className="py-2 px-2 text-right font-semibold">GST%</th>
            <th className="py-2 px-2 text-right font-semibold">Total</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {invoice.lineItems.map((item, idx) => (
            <tr key={item.lineItemId}>
              <td className="py-2 px-2 text-muted-foreground">{idx + 1}</td>
              <td className="py-2 px-2">
                <div>{item.description}</div>
                {item.serviceCode && <div className="text-[10px] text-muted-foreground">{item.serviceCode}</div>}
              </td>
              <td className="py-2 px-2 text-right">{item.hsn ?? '—'}</td>
              <td className="py-2 px-2 text-right">{item.quantity}</td>
              <td className="py-2 px-2 text-right">{formatINR(item.unitPrice)}</td>
              <td className="py-2 px-2 text-right">{item.discountPct}%</td>
              <td className="py-2 px-2 text-right">{formatINR(item.taxableAmt)}</td>
              <td className="py-2 px-2 text-right">{item.gstPct}%</td>
              <td className="py-2 px-2 text-right font-medium">{formatINR(item.totalAmt)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {/* GST breakdown + totals */}
      <div className="flex gap-6 justify-end">
        {/* GST breakdown table */}
        {gstBreak.length > 0 && (
          <div className="flex-1 max-w-xs">
            <p className="text-[10px] uppercase tracking-widest text-muted-foreground font-semibold mb-1">GST Summary</p>
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b text-muted-foreground">
                  <th className="text-left py-1 font-medium">Slab</th>
                  <th className="text-right py-1 font-medium">Taxable</th>
                  <th className="text-right py-1 font-medium">CGST</th>
                  <th className="text-right py-1 font-medium">SGST</th>
                </tr>
              </thead>
              <tbody>
                {gstBreak.map(b => (
                  <tr key={b.slab} className="border-b last:border-0">
                    <td className="py-1">{b.slab}%</td>
                    <td className="text-right py-1">{formatINR(b.taxable)}</td>
                    <td className="text-right py-1">{formatINR(b.cgst)}</td>
                    <td className="text-right py-1">{formatINR(b.sgst)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Amount summary */}
        <div className="w-56 space-y-1 text-xs">
          {[
            { label: 'Subtotal',     value: invoice.subtotal },
            { label: 'Discount',     value: invoice.totalDiscount, neg: true },
            { label: 'Taxable Amt',  value: invoice.totalTaxable },
            { label: 'CGST',         value: invoice.totalCgst },
            { label: 'SGST',         value: invoice.totalSgst },
          ].map(({ label, value, neg }) => (
            <div key={label} className="flex justify-between text-muted-foreground">
              <span>{label}</span>
              <span className={neg ? 'text-red-600' : ''}>{neg ? '- ' : ''}{formatINR(value)}</span>
            </div>
          ))}
          <div className="flex justify-between font-bold text-sm text-[#2E4057] border-t pt-1 mt-1">
            <span>Grand Total</span>
            <span>{formatINR(invoice.grandTotal)}</span>
          </div>
          {invoice.amountPaid > 0 && (
            <>
              <div className="flex justify-between text-green-700">
                <span>Amount Paid</span>
                <span>{formatINR(invoice.amountPaid)}</span>
              </div>
              <div className="flex justify-between font-semibold text-red-600">
                <span>Balance Due</span>
                <span>{formatINR(invoice.amountDue)}</span>
              </div>
            </>
          )}
        </div>
      </div>

      {/* Payments history */}
      {invoice.payments?.length > 0 && (
        <div className="mt-6">
          <p className="text-[10px] uppercase tracking-widest text-muted-foreground font-semibold mb-2">Payment History</p>
          <table className="w-full text-xs">
            <thead>
              <tr className="border-y bg-slate-50">
                <th className="py-1.5 px-2 text-left font-medium">Date</th>
                <th className="py-1.5 px-2 text-left font-medium">Method</th>
                <th className="py-1.5 px-2 text-left font-medium">Reference</th>
                <th className="py-1.5 px-2 text-right font-medium">Amount</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {invoice.payments.map(p => (
                <tr key={p.paymentId}>
                  <td className="py-1.5 px-2">{format(new Date(p.paymentDate), 'dd MMM yyyy')}</td>
                  <td className="py-1.5 px-2">
                    {PAYMENT_METHOD_CONFIG[p.paymentMethod]?.icon} {PAYMENT_METHOD_CONFIG[p.paymentMethod]?.label}
                  </td>
                  <td className="py-1.5 px-2 text-muted-foreground">{p.referenceNumber ?? '—'}</td>
                  <td className="py-1.5 px-2 text-right font-medium">{formatINR(p.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Notes / Terms */}
      {(invoice.notes || invoice.termsConditions) && (
        <div className="mt-6 pt-4 border-t space-y-2 text-xs text-muted-foreground">
          {invoice.notes && <p><strong>Notes:</strong> {invoice.notes}</p>}
          {invoice.termsConditions && <p><strong>Terms:</strong> {invoice.termsConditions}</p>}
        </div>
      )}

      {/* Footer */}
      <div className="mt-8 pt-4 border-t text-center text-[10px] text-muted-foreground print:mt-16">
        Thank you for choosing us. This is a computer-generated invoice.
      </div>
    </div>
  );
}

// ── Main export — with action buttons ─────────────────────
export default function InvoiceDetailView({ invoice }: Props) {
  const printRef = useRef<HTMLDivElement>(null);
  const [showPayment, setShowPayment] = useState(false);
  const [showCancel, setShowCancel]   = useState(false);

  const { mutate: finalize, isPending: finalizing } = useFinalizeInvoice(invoice.invoiceId);
  const { mutate: cancel, isPending: cancelling }   = useCancelInvoice(invoice.invoiceId);

  /* S35-FIX: react-to-print v3 replaced the `content` callback with a
     `contentRef`. The package was also missing from package.json entirely —
     it is now pinned there. */
  const handlePrint = useReactToPrint({ contentRef: printRef });

  const statusCfg = INVOICE_STATUS_CONFIG[invoice.status];

  return (
    <div className="space-y-4">
      {/* Action bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-1">
        <div className="flex items-center gap-2">
          <span className="font-semibold text-[#2E4057]">{invoice.invoiceNumber}</span>
          <Badge className={`${statusCfg.bg} ${statusCfg.color} border-0`}>
            {statusCfg.label}
          </Badge>
        </div>
        <div className="flex items-center gap-2">
          {canFinalizeInvoice(invoice.status) && (
            <Button size="sm" variant="outline"
              className="border-blue-300 text-blue-700 hover:bg-blue-50"
              onClick={() => finalize()} disabled={finalizing}>
              <CheckCircle2 className="h-4 w-4 mr-1.5" />
              {finalizing ? 'Finalizing…' : 'Finalize'}
            </Button>
          )}
          {canRecordPayment(invoice.status) && (
            <Button size="sm"
              className="bg-[#048A81] hover:bg-[#048A81]/90"
              onClick={() => setShowPayment(true)}>
              <CreditCard className="h-4 w-4 mr-1.5" /> Record Payment
            </Button>
          )}
          {canCancelInvoice(invoice.status) && (
            <Button size="sm" variant="outline"
              className="border-red-200 text-red-600 hover:bg-red-50"
              onClick={() => setShowCancel(true)} disabled={cancelling}>
              <XCircle className="h-4 w-4 mr-1.5" /> Cancel
            </Button>
          )}
          <Button size="sm" variant="outline" onClick={handlePrint}>
            <Printer className="h-4 w-4 mr-1.5" /> Print
          </Button>
        </div>
      </div>

      {/* Invoice body */}
      <div className="rounded-lg border overflow-hidden">
        <div ref={printRef}>
          <PrintableInvoice invoice={invoice} />
        </div>
      </div>

      {/* Payment Modal */}
      {showPayment && (
        <PaymentModal invoice={invoice} open={showPayment} onClose={() => setShowPayment(false)} />
      )}

      {/* Cancel confirmation */}
      <AlertDialog open={showCancel} onOpenChange={setShowCancel}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Cancel Invoice?</AlertDialogTitle>
            <AlertDialogDescription>
              This will cancel invoice {invoice.invoiceNumber}. This action cannot be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep Invoice</AlertDialogCancel>
            <AlertDialogAction className="bg-red-600 hover:bg-red-700"
              onClick={() => { cancel(undefined); setShowCancel(false); }}>
              Yes, Cancel Invoice
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
