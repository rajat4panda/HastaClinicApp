import { useEffect } from 'react';
import { FormProvider, useForm, Controller } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import {
  Sheet, SheetContent, SheetHeader, SheetTitle, SheetFooter,
} from '@/components/ui/sheet';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Separator } from '@/components/ui/separator';
import { Save, FileText } from 'lucide-react';
import { useCreateInvoice, useUpdateInvoice } from '../hooks/useInvoicing';
import InvoiceLineItemsEditor from './InvoiceLineItemsEditor';
import type { InvoiceResponse, CreateInvoiceRequest } from '../types/invoicing.types';
import { format } from 'date-fns';

const lineItemSchema = z.object({
  lineItemId:         z.number().optional(),
  description:        z.string().min(1, 'Description required'),
  serviceCode:        z.string().optional(),
  hsn:                z.string().optional(),
  quantity:           z.coerce.number().min(1),
  unitPrice:          z.coerce.number().min(0),
  discountPct:        z.coerce.number().min(0).max(100).optional(),
  gstPct:             z.coerce.number(),
  treatmentPlanItemId: z.number().optional(),
});

const schema = z.object({
  patientId:       z.coerce.number().positive('Patient is required'),
  branchId:        z.coerce.number().positive('Branch is required'),
  doctorId:        z.coerce.number().optional(),
  appointmentId:   z.coerce.number().optional(),
  encounterId:     z.coerce.number().optional(),
  treatmentPlanId: z.coerce.number().optional(),
  invoiceDate:     z.string().min(1, 'Invoice date required'),
  dueDate:         z.string().optional(),
  notes:           z.string().optional(),
  termsConditions: z.string().optional(),
  lineItems:       z.array(lineItemSchema).min(1, 'At least one line item required'),
});

type FormValues = z.infer<typeof schema>;

interface Props {
  open:           boolean;
  onClose:        () => void;
  branchId:       number;
  patientId?:     number;
  patientName?:   string;
  doctorId?:      number;
  appointmentId?: number;
  encounterId?:   number;
  treatmentPlanId?: number;
  existing?:      InvoiceResponse;
  onCreated?:     (inv: InvoiceResponse) => void;
}

export default function InvoiceDrawer({
  open, onClose, branchId, patientId, patientName, doctorId,
  appointmentId, encounterId, treatmentPlanId, existing, onCreated,
}: Props) {
  const isEdit = !!existing;
  const { mutate: create, isPending: creating } = useCreateInvoice();
  const { mutate: update, isPending: updating } = useUpdateInvoice(existing?.invoiceId ?? 0);

  const methods = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      branchId:       branchId,
      patientId:      patientId ?? existing?.patientId ?? 0,
      doctorId:       doctorId ?? existing?.doctorId ?? undefined,
      appointmentId:  appointmentId ?? existing?.appointmentId ?? undefined,
      encounterId:    encounterId ?? existing?.encounterId ?? undefined,
      treatmentPlanId: treatmentPlanId ?? existing?.treatmentPlanId ?? undefined,
      invoiceDate:    existing?.invoiceDate ?? format(new Date(), 'yyyy-MM-dd'),
      dueDate:        existing?.dueDate ?? '',
      notes:          existing?.notes ?? '',
      termsConditions: existing?.termsConditions ?? '',
      lineItems:      existing?.lineItems?.map(li => ({
        lineItemId:  li.lineItemId,
        description: li.description,
        serviceCode: li.serviceCode ?? '',
        hsn:         li.hsn ?? '',
        quantity:    li.quantity,
        unitPrice:   li.unitPrice,
        discountPct: li.discountPct,
        gstPct:      li.gstPct,
        treatmentPlanItemId: li.treatmentPlanItemId ?? undefined,
      })) ?? [],
    },
  });

  const { register, handleSubmit, reset, formState: { errors } } = methods;

  // Reset when existing invoice changes
  useEffect(() => {
    if (existing) {
      reset({
        branchId:       existing.branchId,
        patientId:      existing.patientId,
        doctorId:       existing.doctorId ?? undefined,
        appointmentId:  existing.appointmentId ?? undefined,
        encounterId:    existing.encounterId ?? undefined,
        treatmentPlanId: existing.treatmentPlanId ?? undefined,
        invoiceDate:    existing.invoiceDate,
        dueDate:        existing.dueDate ?? '',
        notes:          existing.notes ?? '',
        termsConditions: existing.termsConditions ?? '',
        lineItems:      existing.lineItems.map(li => ({
          lineItemId:  li.lineItemId,
          description: li.description,
          serviceCode: li.serviceCode ?? '',
          hsn:         li.hsn ?? '',
          quantity:    li.quantity,
          unitPrice:   li.unitPrice,
          discountPct: li.discountPct,
          gstPct:      li.gstPct,
        })),
      });
    }
  }, [existing, reset]);

  const onSubmit = (data: FormValues) => {
    const payload: CreateInvoiceRequest = {
      branchId:       data.branchId,
      patientId:      data.patientId,
      doctorId:       data.doctorId || undefined,
      appointmentId:  data.appointmentId || undefined,
      encounterId:    data.encounterId || undefined,
      treatmentPlanId: data.treatmentPlanId || undefined,
      invoiceDate:    data.invoiceDate,
      dueDate:        data.dueDate || undefined,
      notes:          data.notes || undefined,
      termsConditions: data.termsConditions || undefined,
      lineItems:      data.lineItems.map(li => ({
        lineItemId:   li.lineItemId,
        description:  li.description,
        serviceCode:  li.serviceCode || undefined,
        hsn:          li.hsn || undefined,
        quantity:     li.quantity,
        unitPrice:    li.unitPrice,
        discountPct:  li.discountPct ?? 0,
        gstPct:       li.gstPct,
        treatmentPlanItemId: li.treatmentPlanItemId,
      })),
    };

    if (isEdit) {
      update(payload, { onSuccess: (inv) => { onCreated?.(inv); onClose(); } });
    } else {
      create(payload, { onSuccess: (inv) => { onCreated?.(inv); onClose(); } });
    }
  };

  return (
    <Sheet open={open} onOpenChange={v => { if (!v) onClose(); }}>
      <SheetContent className="w-full sm:max-w-4xl overflow-y-auto p-0" side="right">
        <SheetHeader className="px-6 py-4 border-b sticky top-0 bg-white z-10">
          <SheetTitle className="flex items-center gap-2 text-[#2E4057]">
            <FileText className="h-5 w-5 text-[#048A81]" />
            {isEdit ? `Edit Invoice ${existing!.invoiceNumber}` : 'New Invoice'}
          </SheetTitle>
        </SheetHeader>

        <FormProvider {...methods}>
          <form onSubmit={handleSubmit(onSubmit)} className="p-6 space-y-6">

            {/* Invoice meta */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {/* Patient (read-only if pre-filled) */}
              <div className="space-y-1.5 lg:col-span-2">
                <Label>Patient <span className="text-red-500">*</span></Label>
                {patientName ? (
                  <Input value={patientName} readOnly className="bg-slate-50" />
                ) : (
                  <Input
                    {...register('patientId')}
                    type="number"
                    placeholder="Patient ID"
                  />
                )}
                {errors.patientId && <p className="text-xs text-red-500">{errors.patientId.message}</p>}
              </div>

              {/* Invoice Date */}
              <div className="space-y-1.5">
                <Label>Invoice Date <span className="text-red-500">*</span></Label>
                <Input type="date" {...register('invoiceDate')} />
                {errors.invoiceDate && <p className="text-xs text-red-500">{errors.invoiceDate.message}</p>}
              </div>

              {/* Due Date */}
              <div className="space-y-1.5">
                <Label>Due Date</Label>
                <Input type="date" {...register('dueDate')} />
              </div>
            </div>

            <Separator />

            {/* Line items */}
            <InvoiceLineItemsEditor />
            {errors.lineItems?.root && (
              <p className="text-xs text-red-500">{errors.lineItems.root.message}</p>
            )}

            <Separator />

            {/* Notes & Terms */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <Label>Notes</Label>
                <Textarea
                  {...register('notes')}
                  rows={3} placeholder="Internal notes, patient instructions…"
                  className="resize-none text-sm"
                />
              </div>
              <div className="space-y-1.5">
                <Label>Terms & Conditions</Label>
                <Textarea
                  {...register('termsConditions')}
                  rows={3} placeholder="Payment terms, refund policy…"
                  className="resize-none text-sm"
                />
              </div>
            </div>

            <SheetFooter className="sticky bottom-0 bg-white border-t py-4 -mx-6 px-6 -mb-6">
              <Button type="button" variant="ghost" onClick={onClose} disabled={creating || updating}>
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={creating || updating}
                className="bg-[#048A81] hover:bg-[#048A81]/90"
              >
                <Save className="h-4 w-4 mr-2" />
                {creating || updating
                  ? 'Saving…'
                  : isEdit ? 'Update Invoice' : 'Create Draft Invoice'}
              </Button>
            </SheetFooter>
          </form>
        </FormProvider>
      </SheetContent>
    </Sheet>
  );
}
