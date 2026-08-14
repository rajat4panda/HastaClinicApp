/**
 * LeadConvertDialog.tsx — promote a lead to a Patient.
 *
 * Backend creates the Patient atomically + marks lead WON + sets
 * back-pointer in one transaction (LeadService.convert_to_patient).
 * We only need to collect the few fields the backend asks for that
 * weren't already on the lead.
 *
 * On success the parent navigates to the new patient record.
 */
import { CheckCircle2 } from 'lucide-react'
import { useEffect, useState } from 'react'

import { useConvertLead } from '@/api/leads'
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { cn } from '@/lib/utils'

interface Props {
  leadId: string
  defaultName: string
  defaultBranchId: string
  open: boolean
  onOpenChange: (open: boolean) => void
  onSuccess: (patientId: string) => void
}

export function LeadConvertDialog({
  leadId, defaultName, defaultBranchId, open, onOpenChange, onSuccess,
}: Props) {
  // Split the lead's full_name into first/last as a suggestion.
  const parts = defaultName.trim().split(/\s+/)
  const suggestedFirst = parts.slice(0, -1).join(' ') || parts[0] || ''
  const suggestedLast  = parts.length > 1 ? parts[parts.length - 1]! : ''

  const [firstName, setFirstName] = useState(suggestedFirst)
  const [lastName,  setLastName]  = useState(suggestedLast)
  const [dob,    setDob]    = useState('')
  const [gender, setGender] = useState('')
  const [address, setAddress] = useState('')

  const convert = useConvertLead(leadId)

  useEffect(() => {
    if (!open) {
      setFirstName(suggestedFirst); setLastName(suggestedLast)
      setDob(''); setGender(''); setAddress('')
      convert.reset()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const canSubmit =
    firstName.trim().length > 0 && lastName.trim().length > 0 && defaultBranchId !== ''

  const submit = () => {
    if (!canSubmit) return
    convert.mutate(
      {
        branch_id:  defaultBranchId,
        first_name: firstName.trim(),
        last_name:  lastName.trim(),
        dob:        dob || undefined,
        gender:     gender || undefined,
        address:    address.trim() || undefined,
      },
      {
        onSuccess: (leadDetail) => {
          if (leadDetail.converted_patient_id) {
            onSuccess(leadDetail.converted_patient_id)
          } else {
            onOpenChange(false)
          }
        },
      },
    )
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 font-display font-semibold tracking-tight text-xl">
            <CheckCircle2 size={18} strokeWidth={1.75} className="text-emerald-600" />
            Convert to patient
          </DialogTitle>
          <DialogDescription>
            Creates a patient record and marks this lead as won. The action is permanent.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="First name *">
              <input
                type="text"
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                className={inputClass}
                autoFocus
              />
            </Field>
            <Field label="Last name *">
              <input
                type="text"
                value={lastName}
                onChange={(e) => setLastName(e.target.value)}
                className={inputClass}
              />
            </Field>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <Field label="Date of birth">
              <input
                type="date"
                value={dob}
                onChange={(e) => setDob(e.target.value)}
                className={inputClass}
              />
            </Field>
            <Field label="Gender">
              <select
                value={gender}
                onChange={(e) => setGender(e.target.value)}
                className={inputClass}
              >
                <option value="">—</option>
                <option value="MALE">Male</option>
                <option value="FEMALE">Female</option>
                <option value="OTHER">Other</option>
              </select>
            </Field>
          </div>

          <Field label="Address">
            <textarea
              rows={2}
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              placeholder="Optional — can be filled later"
              className={cn(inputClass, 'resize-none')}
            />
          </Field>

          {!defaultBranchId && (
            <div className="rounded-md border border-amber-200 bg-amber-50 p-2 text-[12px] text-amber-700">
              This lead doesn't have a branch assigned. Edit the lead first to set one.
            </div>
          )}

          {convert.isError && (
            <div className="rounded-md border border-rose-200 bg-rose-50 p-2 text-[12px] text-rose-700">
              {convert.error instanceof Error ? convert.error.message : 'Conversion failed.'}
            </div>
          )}
        </div>

        <div className="mt-4 flex justify-end gap-2">
          <button
            onClick={() => onOpenChange(false)}
            className="rounded-md border border-stone-200 bg-white px-3 py-1.5 text-[13px] text-stone-600 hover:bg-stone-50"
          >
            Cancel
          </button>
          <button
            onClick={submit}
            disabled={!canSubmit || convert.isPending}
            className="rounded-md bg-emerald-600 px-3 py-1.5 text-[13px] font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            {convert.isPending ? 'Converting…' : 'Convert'}
          </button>
        </div>
      </DialogContent>
    </Dialog>
  )
}

const inputClass =
  'h-9 w-full rounded-md border border-stone-200 bg-white px-3 text-[13px] placeholder:text-stone-400 focus:border-[var(--mon-400)] focus:outline-none'

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-stone-500">
        {label}
      </span>
      {children}
    </label>
  )
}
