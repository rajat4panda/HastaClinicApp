/**
 * LeadCreateDrawer.tsx — staff-initiated lead intake.
 *
 * Triggered from the "New Lead" CTA on LeadsPage. Used primarily by
 * front desk when a walk-in says "I'd like to know more about laser…"
 * before they commit to becoming a patient.
 */
import { UserPlus } from 'lucide-react'
import { useEffect, useState } from 'react'

import { useCreateLead } from '@/api/leads'
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { cn } from '@/lib/utils'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  defaultBranchId?: string
  onSuccess?: (leadId: string) => void
}

const SOURCE_OPTIONS = [
  { value: 'walk_in',      label: 'Walk-in' },
  { value: 'phone_call',   label: 'Phone call' },
  { value: 'whatsapp_dm',  label: 'WhatsApp DM' },
  { value: 'instagram_dm', label: 'Instagram DM' },
  { value: 'meta_ad',      label: 'Meta ad' },
  { value: 'google_ad',    label: 'Google ad' },
  { value: 'referral',     label: 'Referral' },
  { value: 'event',        label: 'Event' },
  { value: 'unknown',      label: 'Other' },
]

export function LeadCreateDrawer({ open, onOpenChange, defaultBranchId, onSuccess }: Props) {
  const [name, setName] = useState('')
  const [phone, setPhone] = useState('')
  const [email, setEmail] = useState('')
  const [source, setSource] = useState('walk_in')
  const [notes, setNotes] = useState('')

  const create = useCreateLead()

  // Reset when drawer closes.
  useEffect(() => {
    if (!open) {
      setName(''); setPhone(''); setEmail('')
      setSource('walk_in'); setNotes('')
      create.reset()
    }
  }, [open, create])

  const canSubmit = name.trim().length > 0 && phone.trim().length >= 8

  const submit = () => {
    if (!canSubmit) return
    create.mutate(
      {
        full_name: name.trim(),
        phone:     phone.trim(),
        email:     email.trim() || undefined,
        source,
        notes:     notes.trim() || undefined,
        branch_id: defaultBranchId,
      },
      {
        onSuccess: (lead) => {
          onSuccess?.(lead.id)
          onOpenChange(false)
        },
      },
    )
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 font-display font-semibold tracking-tight text-xl">
            <UserPlus size={18} strokeWidth={1.75} />
            New Lead
          </DialogTitle>
          <DialogDescription>
            Capture an enquiry. A duplicate (same phone) returns the existing lead — that's expected.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          <Field label="Full name *">
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Anita Menon"
              autoFocus
              className={inputClass}
            />
          </Field>

          <div className="grid grid-cols-2 gap-3">
            <Field label="Phone *">
              <input
                type="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+919876543210"
                className={inputClass}
              />
            </Field>
            <Field label="Email">
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="optional"
                className={inputClass}
              />
            </Field>
          </div>

          <Field label="Source">
            <select
              value={source}
              onChange={(e) => setSource(e.target.value)}
              className={inputClass}
            >
              {SOURCE_OPTIONS.map(s => (
                <option key={s.value} value={s.value}>{s.label}</option>
              ))}
            </select>
          </Field>

          <Field label="Notes">
            <textarea
              rows={3}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="What is the customer interested in? Any context the next staff member should know."
              className={cn(inputClass, 'resize-none')}
            />
          </Field>

          {create.isError && (
            <div className="rounded-md border border-rose-200 bg-rose-50 p-2 text-[12px] text-rose-700">
              {create.error instanceof Error ? create.error.message : 'Failed to create lead.'}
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
            disabled={!canSubmit || create.isPending}
            className="rounded-md bg-[var(--mon-700)] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[var(--mon-800)] disabled:opacity-50"
          >
            {create.isPending ? 'Creating…' : 'Create lead'}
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
