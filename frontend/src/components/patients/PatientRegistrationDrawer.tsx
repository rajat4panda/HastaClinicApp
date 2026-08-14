/**
 * PatientRegistrationDrawer.tsx
 *
 * Slide-in drawer containing the full patient registration form.
 * Flow:
 *   1. Fill demographics → phone triggers duplicate pre-check
 *   2. If duplicate found: warn + show existing patient(s) → user can proceed anyway
 *   3. Submit → POST /patients/ → backend validates, generates HAC code
 *   4. Optionally capture consent signature in the same drawer (step 2)
 *
 * Props:
 *   open / onOpenChange — controlled by parent (PatientsPage)
 *   onSuccess(patient) — called after successful registration
 */

import { zodResolver } from '@hookform/resolvers/zod'
import { AlertCircle, CheckCircle2, ChevronRight, UserPlus } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'

import {
  useDuplicateCheck,
  useRecordConsent,
  useRegisterPatient,
  type PatientDetail,
} from '@/api/patients'
import { ConsentSignaturePad } from '@/components/patients/ConsentSignaturePad'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from '@/components/ui/form'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Separator } from '@/components/ui/separator'
import { Textarea } from '@/components/ui/textarea'
import { toast } from '@/hooks/use-toast'

// ── Schema ────────────────────────────────────────────────────────────────────

const registrationSchema = z.object({
  first_name: z.string().min(1, 'Required').max(100),
  last_name: z.string().min(1, 'Required').max(100),
  phone: z
    .string()
    .min(7, 'Too short')
    .regex(/^\+?[\d\s\-(). ]{7,20}$/, 'Invalid phone number'),
  email: z.string().email('Invalid email').optional().or(z.literal('')),
  dob: z.string().optional(),
  gender: z.enum(['MALE', 'FEMALE', 'OTHER', 'PREFER_NOT_TO_SAY']).optional(),
  address: z.string().max(500).optional(),
  // Medical history (simplified in registration; detailed update via PatientDetailPage)
  allergies: z.string().optional(),   // comma-separated, split on submit
  conditions: z.string().optional(),
  medications: z.string().optional(),
  notes: z.string().max(2000).optional(),
})

type FormValues = z.infer<typeof registrationSchema>

// ── Props ─────────────────────────────────────────────────────────────────────

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  onSuccess?: (patient: PatientDetail) => void
}

// ── Component ─────────────────────────────────────────────────────────────────

export function PatientRegistrationDrawer({ open, onOpenChange, onSuccess }: Props) {
  const [step, setStep] = useState<'form' | 'consent'>('form')
  const [registeredPatient, setRegisteredPatient] = useState<PatientDetail | null>(null)
  const [phoneTouched, setPhoneTouched] = useState(false)
  const [proceedDespiteDuplicate, setProceedDespiteDuplicate] = useState(false)

  const form = useForm<FormValues>({
    resolver: zodResolver(registrationSchema),
    defaultValues: {
      first_name: '',
      last_name: '',
      phone: '',
      email: '',
      dob: '',
      address: '',
      allergies: '',
      conditions: '',
      medications: '',
      notes: '',
    },
  })

  const phoneValue = form.watch('phone')
  const emailValue = form.watch('email')

  // Duplicate check — fires after phone has ≥7 chars and user touched it
  const { data: dupCheck } = useDuplicateCheck(
    phoneValue,
    emailValue || undefined,
    phoneTouched && phoneValue.length >= 7,
  )

  const registerMutation = useRegisterPatient()
  const consentMutation = useRecordConsent(registeredPatient?.id ?? '')

  // Reset on close
  useEffect(() => {
    if (!open) {
      form.reset()
      setStep('form')
      setRegisteredPatient(null)
      setPhoneTouched(false)
      setProceedDespiteDuplicate(false)
    }
  }, [open, form])

  // ── Submit form ──────────────────────────────────────────────────────────

  const onSubmit = async (values: FormValues) => {
    if (dupCheck?.has_duplicate && !proceedDespiteDuplicate) return

    const splitCsv = (s?: string) =>
      s ? s.split(',').map(x => x.trim()).filter(Boolean) : []

    const patient = await registerMutation.mutateAsync({
      first_name: values.first_name,
      last_name: values.last_name,
      phone: values.phone,
      email: values.email || undefined,
      dob: values.dob || undefined,
      gender: values.gender,
      address: values.address || undefined,
      medical_history: {
        allergies: splitCsv(values.allergies),
        conditions: splitCsv(values.conditions),
        medications: splitCsv(values.medications),
        surgical_history: [],
        notes: values.notes || '',
      },
    })

    setRegisteredPatient(patient)
    toast({ title: `Patient registered — ${patient.hac_code}` })
    setStep('consent')
  }

  // ── Consent signed ──────────────────────────────────────────────────────

  const handleConsentSigned = async (signatureUrl: string) => {
    if (!registeredPatient) return
    const updated = await consentMutation.mutateAsync({ signature_url: signatureUrl })
    toast({ title: 'Consent recorded', description: `${registeredPatient.hac_code} is ready` })
    onSuccess?.(updated)
    onOpenChange(false)
  }

  const skipConsent = () => {
    if (registeredPatient) {
      onSuccess?.(registeredPatient)
    }
    onOpenChange(false)
  }

  // ── Render ──────────────────────────────────────────────────────────────

  const hasDuplicate = dupCheck?.has_duplicate && !proceedDespiteDuplicate

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg p-0 max-h-[calc(100vh-6rem)] overflow-hidden flex flex-col">
        <DialogHeader className="border-b p-6 pb-4">
          <div className="flex items-center gap-2">
            <UserPlus className="h-5 w-5 text-teal-600" />
            <DialogTitle>
              {step === 'form' ? 'Register New Patient' : 'Capture Consent'}
            </DialogTitle>
          </div>
          <DialogDescription>
            {step === 'form'
              ? 'Fill patient demographics. A HAC code will be auto-generated.'
              : `Patient registered — ${registeredPatient?.hac_code}. Capture digital consent now or skip.`}
          </DialogDescription>
          {/* Step indicators */}
          <div className="flex items-center gap-2 mt-2">
            <Badge variant={step === 'form' ? 'default' : 'secondary'} className="text-xs">
              1 · Demographics
            </Badge>
            <ChevronRight className="h-3 w-3 text-muted-foreground" />
            <Badge variant={step === 'consent' ? 'default' : 'secondary'} className="text-xs">
              2 · Consent
            </Badge>
          </div>
        </DialogHeader>

        <div className="p-6 space-y-6 overflow-y-auto">
          {/* ── Step 1: Registration form ─────────────────────────────────── */}
          {step === 'form' && (
            <Form {...form}>
              <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-5">

                {/* Duplicate warning */}
                {dupCheck?.has_duplicate && (
                  <Alert variant="destructive">
                    <AlertCircle className="h-4 w-4" />
                    <AlertDescription>
                      <p className="font-medium mb-1">Possible duplicate detected</p>
                      {dupCheck.matches.map(p => (
                        <p key={p.id} className="text-xs">
                          {p.full_name} · {p.hac_code} · {p.phone}
                        </p>
                      ))}
                      <Button
                        type="button"
                        variant="link"
                        size="sm"
                        className="p-0 h-auto text-xs underline mt-1"
                        onClick={() => setProceedDespiteDuplicate(true)}
                      >
                        Proceed anyway (different patient)
                      </Button>
                    </AlertDescription>
                  </Alert>
                )}

                {/* Name row */}
                <div className="grid grid-cols-2 gap-3">
                  <FormField
                    control={form.control}
                    name="first_name"
                    render={({ field }) => (
                      <FormItem>
                        <FormLabel>First Name *</FormLabel>
                        <FormControl>
                          <Input placeholder="Priya" {...field} />
                        </FormControl>
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                  <FormField
                    control={form.control}
                    name="last_name"
                    render={({ field }) => (
                      <FormItem>
                        <FormLabel>Last Name *</FormLabel>
                        <FormControl>
                          <Input placeholder="Sharma" {...field} />
                        </FormControl>
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                </div>

                {/* Phone */}
                <FormField
                  control={form.control}
                  name="phone"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Phone *</FormLabel>
                      <FormControl>
                        <Input
                          placeholder="+919876543210"
                          {...field}
                          onBlur={() => {
                            field.onBlur()
                            setPhoneTouched(true)
                          }}
                        />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />

                {/* Email */}
                <FormField
                  control={form.control}
                  name="email"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Email</FormLabel>
                      <FormControl>
                        <Input placeholder="priya@example.com" {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />

                {/* DOB + Gender */}
                <div className="grid grid-cols-2 gap-3">
                  <FormField
                    control={form.control}
                    name="dob"
                    render={({ field }) => (
                      <FormItem>
                        <FormLabel>Date of Birth</FormLabel>
                        <FormControl>
                          <Input type="date" max={new Date().toISOString().split('T')[0]} {...field} />
                        </FormControl>
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                  <FormField
                    control={form.control}
                    name="gender"
                    render={({ field }) => (
                      <FormItem>
                        <FormLabel>Gender</FormLabel>
                        <Select onValueChange={field.onChange} value={field.value ?? ''}>
                          <FormControl>
                            <SelectTrigger>
                              <SelectValue placeholder="Select" />
                            </SelectTrigger>
                          </FormControl>
                          <SelectContent>
                            <SelectItem value="FEMALE">Female</SelectItem>
                            <SelectItem value="MALE">Male</SelectItem>
                            <SelectItem value="OTHER">Other</SelectItem>
                            <SelectItem value="PREFER_NOT_TO_SAY">Prefer not to say</SelectItem>
                          </SelectContent>
                        </Select>
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                </div>

                {/* Address */}
                <FormField
                  control={form.control}
                  name="address"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Address</FormLabel>
                      <FormControl>
                        <Textarea rows={2} placeholder="Street, City, PIN" {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />

                <Separator />

                {/* Medical history (quick entry) */}
                <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wide">
                  Medical History (comma-separated)
                </p>

                <FormField
                  control={form.control}
                  name="allergies"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Allergies</FormLabel>
                      <FormControl>
                        <Input placeholder="penicillin, latex" {...field} />
                      </FormControl>
                    </FormItem>
                  )}
                />

                <FormField
                  control={form.control}
                  name="conditions"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Conditions</FormLabel>
                      <FormControl>
                        <Input placeholder="hypertension, diabetes" {...field} />
                      </FormControl>
                    </FormItem>
                  )}
                />

                <FormField
                  control={form.control}
                  name="medications"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Current Medications</FormLabel>
                      <FormControl>
                        <Input placeholder="metformin 500mg" {...field} />
                      </FormControl>
                    </FormItem>
                  )}
                />

                <FormField
                  control={form.control}
                  name="notes"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Clinical Notes</FormLabel>
                      <FormControl>
                        <Textarea rows={2} placeholder="Any other relevant information" {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />

                <div className="flex gap-2 pt-2">
                  <Button
                    type="button"
                    variant="outline"
                    className="flex-1"
                    onClick={() => onOpenChange(false)}
                  >
                    Cancel
                  </Button>
                  <Button
                    type="submit"
                    className="flex-1 bg-teal-600 hover:bg-teal-700 text-white"
                    disabled={registerMutation.isPending || (hasDuplicate === true)}
                  >
                    {registerMutation.isPending ? 'Registering…' : 'Register Patient'}
                  </Button>
                </div>

              </form>
            </Form>
          )}

          {/* ── Step 2: Consent ───────────────────────────────────────────── */}
          {step === 'consent' && registeredPatient && (
            <div className="space-y-4">
              <Alert>
                <CheckCircle2 className="h-4 w-4 text-teal-600" />
                <AlertDescription>
                  <span className="font-semibold">{registeredPatient.hac_code}</span> assigned to{' '}
                  {registeredPatient.full_name}
                </AlertDescription>
              </Alert>

              <ConsentSignaturePad
                patientName={registeredPatient.full_name}
                onSigned={handleConsentSigned}
                onCancel={skipConsent}
                isLoading={consentMutation.isPending}
              />

              <p className="text-center text-xs text-muted-foreground">
                You can also capture consent later from the patient profile.
              </p>
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  )
}
