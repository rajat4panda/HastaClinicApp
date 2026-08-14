/**
 * BookingDrawer.tsx — slide-in drawer for creating a new appointment.
 *
 * Flow:
 *  1. Patient search (typeahead by name/phone/HAC)
 *  2. Date + time + duration selection
 *  3. Department / treatment type
 *  4. Doctor selection (optional)
 *  5. Submit → POST /appointments/
 */
import { zodResolver } from '@hookform/resolvers/zod'
import { format } from 'date-fns'
import { CalendarDays, Clock, UserPlus } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'

import { useBookAppointment, type BookingPayload } from '@/api/appointments'
import { usePatients } from '@/api/patients'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogContent, DialogDescription,
  DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import {
  Form, FormControl, FormField,
  FormItem, FormLabel, FormMessage,
} from '@/components/ui/form'
import { Input } from '@/components/ui/input'
import {
  Select, SelectContent, SelectItem,
  SelectTrigger, SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

// ── Schema ────────────────────────────────────────────────────────────────────

const bookingSchema = z.object({
  patient_id:       z.string().min(1, 'Select a patient'),
  appointment_date: z.string().min(1, 'Date required'),
  start_time:       z.string().min(1, 'Time required'),
  duration_minutes: z.coerce.number().min(10).max(240),
  treatment_type:   z.string().optional(),
  department:       z.string().optional(),
  channel:          z.string().default('WALK_IN'),
  notes:            z.string().optional(),
})

type FormValues = z.infer<typeof bookingSchema>

const DEPARTMENTS = ['SKIN', 'HAIR', 'DENTAL', 'AESTHETIC', 'GENERAL']
const CHANNELS    = ['WALK_IN', 'WHATSAPP', 'WEB', 'PHONE']
const DURATIONS   = [15, 20, 30, 45, 60, 90]

// ── Component ─────────────────────────────────────────────────────────────────

interface Props {
  open:          boolean
  onOpenChange:  (open: boolean) => void
  onSuccess?:    () => void
  defaultDate?:  string
}

export function BookingDrawer({ open, onOpenChange, onSuccess, defaultDate }: Props) {
  const [patientSearch, setPatientSearch] = useState('')
  const [selectedPatient, setSelectedPatient] = useState<{ id: string; full_name: string; hac_code: string } | null>(null)
  const [showPatientList, setShowPatientList] = useState(false)

  const bookMutation = useBookAppointment()

  const form = useForm<FormValues>({
    resolver: zodResolver(bookingSchema),
    defaultValues: {
      appointment_date: defaultDate ?? format(new Date(), 'yyyy-MM-dd'),
      duration_minutes: 30,
      channel: 'WALK_IN',
    },
  })

  // Patient typeahead
  const { data: patientData } = usePatients({
    search:    patientSearch,
    page_size: 8,
    is_active: true,
  })

  const handlePatientSelect = (p: { id: string; full_name: string; hac_code: string }) => {
    setSelectedPatient(p)
    form.setValue('patient_id', p.id)
    setPatientSearch('')
    setShowPatientList(false)
  }

  const onSubmit = async (values: FormValues) => {
    const payload: BookingPayload = {
      patient_id:       values.patient_id,
      appointment_date: values.appointment_date,
      start_time:       values.start_time,
      duration_minutes: values.duration_minutes,
      treatment_type:   values.treatment_type,
      department:       values.department,
      channel:          values.channel,
      notes:            values.notes,
    }
    await bookMutation.mutateAsync(payload)
    toast({ title: 'Appointment booked', description: `Queue token will be assigned.` })
    form.reset()
    setSelectedPatient(null)
    onSuccess?.()
    onOpenChange(false)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg p-0 max-h-[calc(100vh-6rem)] overflow-hidden flex flex-col">
        <DialogHeader className="border-b p-6 pb-4">
          <div className="flex items-center gap-2">
            <CalendarDays className="h-5 w-5 text-teal-600" />
            <DialogTitle>Book Appointment</DialogTitle>
          </div>
          <DialogDescription>
            Select patient, date/time, and department.
          </DialogDescription>
        </DialogHeader>

        <div className="p-6 overflow-y-auto">
          <Form {...form}>
            <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-5">

              {/* Patient search */}
              <div className="space-y-2">
                <label className="text-sm font-medium">Patient *</label>
                {selectedPatient ? (
                  <div className="flex items-center gap-2 p-3 rounded-md border bg-teal-50/60">
                    <div className="flex-1">
                      <p className="text-sm font-medium">{selectedPatient.full_name}</p>
                      <p className="text-xs text-muted-foreground font-mono">{selectedPatient.hac_code}</p>
                    </div>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => { setSelectedPatient(null); form.setValue('patient_id', '') }}
                    >
                      Change
                    </Button>
                  </div>
                ) : (
                  <div className="relative">
                    <Input
                      placeholder="Search by name, phone, or HAC code…"
                      value={patientSearch}
                      onChange={e => { setPatientSearch(e.target.value); setShowPatientList(true) }}
                      onFocus={() => setShowPatientList(true)}
                    />
                    {showPatientList && patientData?.items && patientData.items.length > 0 && (
                      <div className="absolute z-50 w-full mt-1 rounded-md border bg-white shadow-lg max-h-52 overflow-y-auto">
                        {patientData.items.map(p => (
                          <button
                            key={p.id}
                            type="button"
                            className="w-full text-left px-3 py-2 hover:bg-teal-50 text-sm flex items-center justify-between"
                            onClick={() => handlePatientSelect(p)}
                          >
                            <span>{p.full_name}</span>
                            <span className="text-xs font-mono text-muted-foreground">{p.hac_code}</span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
                {form.formState.errors.patient_id && (
                  <p className="text-xs text-destructive">{form.formState.errors.patient_id.message}</p>
                )}
              </div>

              {/* Date + Time */}
              <div className="grid grid-cols-2 gap-3">
                <FormField
                  control={form.control}
                  name="appointment_date"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Date *</FormLabel>
                      <FormControl>
                        <Input type="date" min={format(new Date(), 'yyyy-MM-dd')} {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <FormField
                  control={form.control}
                  name="start_time"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Start Time *</FormLabel>
                      <FormControl>
                        <Input type="time" {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
              </div>

              {/* Duration + Channel */}
              <div className="grid grid-cols-2 gap-3">
                <FormField
                  control={form.control}
                  name="duration_minutes"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Duration</FormLabel>
                      <Select onValueChange={v => field.onChange(Number(v))} value={String(field.value ?? 30)}>
                        <FormControl><SelectTrigger><SelectValue /></SelectTrigger></FormControl>
                        <SelectContent>
                          {DURATIONS.map(d => (
                            <SelectItem key={d} value={String(d)}>{d} min</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <FormField
                  control={form.control}
                  name="channel"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Channel</FormLabel>
                      <Select onValueChange={field.onChange} value={field.value ?? 'WALK_IN'}>
                        <FormControl><SelectTrigger><SelectValue /></SelectTrigger></FormControl>
                        <SelectContent>
                          {CHANNELS.map(c => (
                            <SelectItem key={c} value={c}>{c.replace('_', ' ')}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </FormItem>
                  )}
                />
              </div>

              {/* Department + Treatment */}
              <FormField
                control={form.control}
                name="department"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Department</FormLabel>
                    <Select onValueChange={field.onChange} value={field.value ?? ''}>
                      <FormControl><SelectTrigger><SelectValue placeholder="Select department" /></SelectTrigger></FormControl>
                      <SelectContent>
                        {DEPARTMENTS.map(d => (
                          <SelectItem key={d} value={d}>{d}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </FormItem>
                )}
              />

              <FormField
                control={form.control}
                name="treatment_type"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Treatment Type</FormLabel>
                    <FormControl>
                      <Input placeholder="e.g. Botox, Root Canal, PRP…" {...field} />
                    </FormControl>
                  </FormItem>
                )}
              />

              {/* Notes */}
              <FormField
                control={form.control}
                name="notes"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Notes</FormLabel>
                    <FormControl>
                      <Textarea rows={2} placeholder="Any special instructions…" {...field} />
                    </FormControl>
                  </FormItem>
                )}
              />

              {bookMutation.isError && (
                <Alert variant="destructive">
                  <AlertDescription>
                    {(bookMutation.error as any)?.response?.data?.detail?.message
                      ?? 'Failed to book appointment. Please try again.'}
                  </AlertDescription>
                </Alert>
              )}

              <div className="flex gap-2 pt-2">
                <Button type="button" variant="outline" className="flex-1"
                  onClick={() => onOpenChange(false)}>
                  Cancel
                </Button>
                <Button
                  type="submit"
                  className="flex-1 bg-teal-600 hover:bg-teal-700 text-white"
                  disabled={bookMutation.isPending}
                >
                  {bookMutation.isPending ? 'Booking…' : 'Book Appointment'}
                </Button>
              </div>
            </form>
          </Form>
        </div>
      </DialogContent>
    </Dialog>
  )
}
