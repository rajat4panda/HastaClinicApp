import { useForm, Controller } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select';
import { Badge } from '@/components/ui/badge';
import { AlertCircle, CreditCard, IndianRupee } from 'lucide-react';
import { useRecordPayment } from '../hooks/useInvoicing';
import { PAYMENT_METHOD_CONFIG, formatINR } from '../utils/invoiceUtils';
import type { InvoiceResponse, PaymentMethod } from '../types/invoicing.types';
import { format } from 'date-fns';

const schema = z.object({
  paymentDate:     z.string().min(1, 'Date is required'),
  amount:          z.coerce.number().positive('Amount must be positive'),
  paymentMethod:   z.enum(['CASH','CARD','UPI','NETBANKING','INSURANCE','WALLET','CHEQUE'] as const),
  referenceNumber: z.string().optional(),
  notes:           z.string().optional(),
});

type FormValues = z.infer<typeof schema>;

interface Props {
  invoice: InvoiceResponse;
  open: boolean;
  onClose: () => void;
}

export default function PaymentModal({ invoice, open, onClose }: Props) {
  const { mutate: recordPayment, isPending } = useRecordPayment(invoice.invoiceId);

  const { register, control, handleSubmit, watch, reset, formState: { errors } } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      paymentDate:   format(new Date(), 'yyyy-MM-dd'),
      amount:        invoice.amountDue,
      paymentMethod: 'CASH',
    },
  });

  const method = watch('paymentMethod') as PaymentMethod;
  const amount = watch('amount');
  const needsRef = ['CARD','UPI','NETBANKING','CHEQUE','INSURANCE'].includes(method);
  const isOverpay = amount > invoice.amountDue;

  const onSubmit = (data: FormValues) => {
    recordPayment(data, {
      onSuccess: () => { reset(); onClose(); },
    });
  };

  return (
    <Dialog open={open} onOpenChange={v => { if (!v) onClose(); }}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-[#2E4057]">
            <CreditCard className="h-5 w-5 text-[#048A81]" />
            Record Payment
          </DialogTitle>
        </DialogHeader>

        {/* Invoice summary strip */}
        <div className="rounded-lg bg-teal-50 border border-teal-200 p-3 space-y-1">
          <div className="flex justify-between text-sm">
            <span className="text-muted-foreground">Invoice</span>
            <span className="font-medium text-[#2E4057]">{invoice.invoiceNumber}</span>
          </div>
          <div className="flex justify-between text-sm">
            <span className="text-muted-foreground">Patient</span>
            <span>{invoice.patientName}</span>
          </div>
          <div className="flex justify-between text-sm">
            <span className="text-muted-foreground">Grand Total</span>
            <span className="font-medium">{formatINR(invoice.grandTotal)}</span>
          </div>
          <div className="flex justify-between text-sm">
            <span className="text-muted-foreground">Paid So Far</span>
            <span className="text-green-700">{formatINR(invoice.amountPaid)}</span>
          </div>
          <div className="flex justify-between font-semibold">
            <span>Amount Due</span>
            <span className="text-red-600">{formatINR(invoice.amountDue)}</span>
          </div>
        </div>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          {/* Amount */}
          <div className="space-y-1.5">
            <Label>Amount <span className="text-red-500">*</span></Label>
            <div className="relative">
              <IndianRupee className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                {...register('amount')}
                type="number" step="0.01" min={0.01}
                className="pl-9"
                placeholder="0.00"
              />
            </div>
            {errors.amount && <p className="text-xs text-red-500">{errors.amount.message}</p>}
            {isOverpay && (
              <p className="flex items-center gap-1 text-xs text-amber-600">
                <AlertCircle className="h-3 w-3" />
                Amount exceeds balance due ({formatINR(invoice.amountDue)})
              </p>
            )}
          </div>

          {/* Payment Date */}
          <div className="space-y-1.5">
            <Label>Payment Date <span className="text-red-500">*</span></Label>
            <Input type="date" {...register('paymentDate')} />
            {errors.paymentDate && <p className="text-xs text-red-500">{errors.paymentDate.message}</p>}
          </div>

          {/* Payment Method */}
          <div className="space-y-1.5">
            <Label>Method <span className="text-red-500">*</span></Label>
            <Controller
              name="paymentMethod"
              control={control}
              render={({ field }) => (
                <div className="grid grid-cols-4 gap-2">
                  {(Object.entries(PAYMENT_METHOD_CONFIG) as [PaymentMethod, { label: string; icon: string }][]).map(([key, cfg]) => (
                    <button
                      key={key}
                      type="button"
                      onClick={() => field.onChange(key)}
                      className={`flex flex-col items-center gap-1 p-2 rounded-lg border text-xs transition-all
                        ${field.value === key
                          ? 'border-[#048A81] bg-teal-50 text-[#048A81] font-medium'
                          : 'border-slate-200 hover:border-slate-300 text-muted-foreground'
                        }`}
                    >
                      <span className="text-base">{cfg.icon}</span>
                      <span>{cfg.label}</span>
                    </button>
                  ))}
                </div>
              )}
            />
          </div>

          {/* Reference Number — conditional */}
          {needsRef && (
            <div className="space-y-1.5">
              <Label>
                {method === 'UPI' ? 'UPI Transaction ID' :
                 method === 'CARD' ? 'Card Last 4 / Auth Code' :
                 method === 'CHEQUE' ? 'Cheque Number' :
                 method === 'INSURANCE' ? 'Claim / TPA Reference' :
                 'Reference Number'}
              </Label>
              <Input {...register('referenceNumber')} placeholder="Enter reference number" />
            </div>
          )}

          {/* Notes */}
          <div className="space-y-1.5">
            <Label>Notes</Label>
            <Textarea {...register('notes')} rows={2} placeholder="Any additional notes…"
              className="resize-none text-sm" />
          </div>

          <DialogFooter>
            <Button type="button" variant="ghost" onClick={onClose} disabled={isPending}>
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={isPending || isOverpay}
              className="bg-[#048A81] hover:bg-[#048A81]/90"
            >
              {isPending ? 'Recording…' : `Record ${formatINR(amount || 0)}`}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
