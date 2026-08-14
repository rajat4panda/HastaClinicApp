import { useFieldArray, useFormContext, Controller } from 'react-hook-form';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select';
import { Plus, Trash2 } from 'lucide-react';
import { calcLineItem, calcInvoiceTotals, buildGstBreakdown, formatINR, GST_SLABS } from '../utils/invoiceUtils';
import type { InvoiceLineItemRequest } from '../types/invoicing.types';

export default function InvoiceLineItemsEditor({ readOnly = false }: { readOnly?: boolean }) {
  const { control, register, watch } = useFormContext();
  const { fields, append, remove } = useFieldArray({ control, name: 'lineItems' });
  const lineItems: Partial<InvoiceLineItemRequest>[] = watch('lineItems') ?? [];

  const totals   = calcInvoiceTotals(lineItems);
  const gstBreak = buildGstBreakdown(lineItems);

  return (
    <div className="space-y-3">
      {/* Header */}
      <div className="flex items-center justify-between">
        <span className="text-sm font-semibold text-[#2E4057]">Line Items</span>
        {!readOnly && (
          <Button
            type="button" size="sm" variant="outline"
            onClick={() => append({ description: '', quantity: 1, unitPrice: 0, discountPct: 0, gstPct: 18 })}
          >
            <Plus className="h-3.5 w-3.5 mr-1" /> Add Line
          </Button>
        )}
      </div>

      {/* Table */}
      <div className="rounded-md border overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-slate-50 text-xs text-muted-foreground">
              <th className="text-left p-2 font-medium w-6">#</th>
              <th className="text-left p-2 font-medium min-w-[180px]">Description</th>
              <th className="text-left p-2 font-medium w-24">HSN/SAC</th>
              <th className="text-right p-2 font-medium w-16">Qty</th>
              <th className="text-right p-2 font-medium w-24">Unit ₹</th>
              <th className="text-right p-2 font-medium w-16">Disc%</th>
              <th className="text-right p-2 font-medium w-20">Taxable</th>
              <th className="text-right p-2 font-medium w-16">GST%</th>
              <th className="text-right p-2 font-medium w-24">Total</th>
              {!readOnly && <th className="w-8" />}
            </tr>
          </thead>
          <tbody className="divide-y">
            {fields.length === 0 && (
              <tr>
                <td colSpan={10} className="text-center text-muted-foreground py-8 text-sm">
                  No items. Click "Add Line" to begin.
                </td>
              </tr>
            )}
            {fields.map((field, idx) => {
              const item = lineItems[idx] ?? {};
              const calc = calcLineItem(item);
              return (
                <tr key={field.id} className="hover:bg-slate-50/50">
                  <td className="p-2 text-muted-foreground text-xs">{idx + 1}</td>
                  <td className="p-2">
                    <Input
                      {...register(`lineItems.${idx}.description`)}
                      placeholder="Service / procedure name"
                      disabled={readOnly}
                      className="h-7 text-xs border-transparent focus:border-input px-1"
                    />
                    {!readOnly && (
                      <Input
                        {...register(`lineItems.${idx}.serviceCode`)}
                        placeholder="Code (optional)"
                        disabled={readOnly}
                        className="h-6 text-[10px] text-muted-foreground border-transparent focus:border-input px-1 mt-0.5"
                      />
                    )}
                  </td>
                  <td className="p-2">
                    <Input
                      {...register(`lineItems.${idx}.hsn`)}
                      placeholder="HSN"
                      disabled={readOnly}
                      className="h-7 text-xs border-transparent focus:border-input px-1"
                    />
                  </td>
                  <td className="p-2">
                    <Input
                      {...register(`lineItems.${idx}.quantity`, { valueAsNumber: true })}
                      type="number" min={1}
                      disabled={readOnly}
                      className="h-7 text-xs text-right border-transparent focus:border-input px-1"
                    />
                  </td>
                  <td className="p-2">
                    <Input
                      {...register(`lineItems.${idx}.unitPrice`, { valueAsNumber: true })}
                      type="number" min={0} step="0.01"
                      disabled={readOnly}
                      className="h-7 text-xs text-right border-transparent focus:border-input px-1"
                    />
                  </td>
                  <td className="p-2">
                    <Input
                      {...register(`lineItems.${idx}.discountPct`, { valueAsNumber: true })}
                      type="number" min={0} max={100}
                      disabled={readOnly}
                      className="h-7 text-xs text-right border-transparent focus:border-input px-1"
                    />
                  </td>
                  <td className="p-2 text-right text-xs">
                    {formatINR(calc.taxableAmt)}
                  </td>
                  <td className="p-2">
                    <Controller
                      name={`lineItems.${idx}.gstPct`}
                      control={control}
                      render={({ field: f }) => (
                        <Select
                          value={String(f.value ?? 18)}
                          onValueChange={v => f.onChange(Number(v))}
                          disabled={readOnly}
                        >
                          <SelectTrigger className="h-7 text-xs w-16">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {GST_SLABS.map(s => (
                              <SelectItem key={s} value={String(s)}>{s}%</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      )}
                    />
                  </td>
                  <td className="p-2 text-right text-xs font-medium">
                    {formatINR(calc.totalAmt)}
                  </td>
                  {!readOnly && (
                    <td className="p-2">
                      <Button
                        type="button" size="icon" variant="ghost"
                        className="h-7 w-7 text-red-400 hover:text-red-600"
                        onClick={() => remove(idx)}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Totals panel */}
      {fields.length > 0 && (
        <div className="flex justify-end">
          <div className="w-80 space-y-1 text-sm">
            {/* GST slab breakdown */}
            {gstBreak.length > 0 && (
              <div className="rounded-md border p-3 mb-2 bg-slate-50 space-y-1.5">
                <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">GST Breakdown</p>
                <div className="grid grid-cols-4 text-[10px] text-muted-foreground font-medium border-b pb-1">
                  <span>Slab</span><span className="text-right">Taxable</span>
                  <span className="text-right">CGST</span><span className="text-right">SGST</span>
                </div>
                {gstBreak.map(b => (
                  <div key={b.slab} className="grid grid-cols-4 text-xs">
                    <span className="text-muted-foreground">{b.slab}%</span>
                    <span className="text-right">{formatINR(b.taxable)}</span>
                    <span className="text-right">{formatINR(b.cgst)}</span>
                    <span className="text-right">{formatINR(b.sgst)}</span>
                  </div>
                ))}
              </div>
            )}

            {[
              { label: 'Subtotal',      value: totals.subtotal },
              { label: 'Discount',      value: -totals.totalDiscount },
              { label: 'Taxable Amt',   value: totals.totalTaxable },
              { label: 'CGST',          value: totals.totalCgst },
              { label: 'SGST',          value: totals.totalSgst },
            ].map(({ label, value }) => (
              <div key={label} className="flex justify-between text-muted-foreground">
                <span>{label}</span>
                <span className={value < 0 ? 'text-red-600' : ''}>{formatINR(Math.abs(value))}</span>
              </div>
            ))}
            <div className="flex justify-between font-bold text-base text-[#2E4057] border-t pt-2 mt-2">
              <span>Grand Total</span>
              <span>{formatINR(totals.grandTotal)}</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
