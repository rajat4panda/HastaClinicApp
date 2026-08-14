import { Controller, type Control, type FieldValues } from 'react-hook-form';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Activity } from 'lucide-react';

interface Props {
  control: Control<FieldValues>;
  disabled?: boolean;
}

const field = (label: string, name: string, control: Control<FieldValues>, placeholder: string, disabled?: boolean) => (
  <div className="space-y-1">
    <Label className="text-xs text-muted-foreground">{label}</Label>
    <Controller
      name={name}
      control={control}
      render={({ field }) => (
        <Input
          {...field}
          value={field.value ?? ''}
          onChange={e => field.onChange(e.target.value === '' ? undefined : Number(e.target.value))}
          type="number"
          placeholder={placeholder}
          disabled={disabled}
          className="h-8 text-sm"
        />
      )}
    />
  </div>
);

export default function VitalsForm({ control, disabled }: Props) {
  return (
    <div className="rounded-lg border bg-blue-50/40 p-4">
      <div className="flex items-center gap-2 mb-3">
        <Activity className="h-4 w-4 text-[#048A81]" />
        <span className="text-sm font-semibold text-[#2E4057]">Vitals</span>
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="space-y-1">
          <Label className="text-xs text-muted-foreground">BP (mmHg)</Label>
          <div className="flex gap-1 items-center">
            <Controller
              name="vitalBpSys"
              control={control}
              render={({ field }) => (
                <Input
                  {...field}
                  value={field.value ?? ''}
                  onChange={e => field.onChange(e.target.value === '' ? undefined : Number(e.target.value))}
                  type="number" placeholder="Sys" disabled={disabled} className="h-8 text-sm" />
              )}
            />
            <span className="text-muted-foreground text-xs">/</span>
            <Controller
              name="vitalBpDia"
              control={control}
              render={({ field }) => (
                <Input
                  {...field}
                  value={field.value ?? ''}
                  onChange={e => field.onChange(e.target.value === '' ? undefined : Number(e.target.value))}
                  type="number" placeholder="Dia" disabled={disabled} className="h-8 text-sm" />
              )}
            />
          </div>
        </div>
        {field('Pulse (bpm)', 'vitalPulse', control, '72', disabled)}
        {field('Temp (°C)', 'vitalTemp', control, '37.0', disabled)}
        {field('SpO₂ (%)', 'vitalSpo2', control, '98', disabled)}
        {field('Weight (kg)', 'vitalWeight', control, '70', disabled)}
        {field('Height (cm)', 'vitalHeight', control, '165', disabled)}
        {field('RR (/min)', 'vitalRr', control, '16', disabled)}
      </div>
    </div>
  );
}
