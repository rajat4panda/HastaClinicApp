/**
 * LeadLostDialog.tsx — capture the lost reason + optional context.
 *
 * Reason is a required enum field on the backend (LeadLostReason). The
 * analytics tiles use these counts to surface "why we're losing leads",
 * so freeform text without a reason doesn't make the cut.
 */
import { XCircle } from 'lucide-react'
import { useEffect, useState } from 'react'

import { LEAD_LOST_REASONS, useMarkLostLead, type LeadLostReason } from '@/api/leads'
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'

interface Props {
  leadId: string
  open: boolean
  onOpenChange: (open: boolean) => void
}

const REASON_LABEL: Record<LeadLostReason, string> = {
  PRICE:        'Too expensive',
  UNREACHABLE:  "Couldn't reach",
  NOT_ELIGIBLE: 'Not eligible',
  COMPETITOR:   'Went to competitor',
  NO_INTEREST:  'No longer interested',
  DUPLICATE:    'Duplicate of another lead',
  OTHER:        'Other',
}

export function LeadLostDialog({ leadId, open, onOpenChange }: Props) {
  const [reason, setReason] = useState<LeadLostReason | ''>('')
  const [notes, setNotes] = useState('')
  const markLost = useMarkLostLead(leadId)

  useEffect(() => {
    if (!open) {
      setReason(''); setNotes('')
      markLost.reset()
    }
  }, [open, markLost])

  const submit = () => {
    if (!reason) return
    markLost.mutate(
      { reason: reason as LeadLostReason, notes: notes.trim() || undefined },
      { onSuccess: () => onOpenChange(false) },
    )
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 font-display font-semibold tracking-tight text-xl">
            <XCircle size={18} strokeWidth={1.75} className="text-stone-500" />
            Mark as lost
          </DialogTitle>
          <DialogDescription>
            Capture the reason so the team can spot patterns. This is terminal — the lead won't move back into the pipeline.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          <div>
            <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-stone-500">
              Reason *
            </span>
            <div className="grid grid-cols-2 gap-1.5">
              {LEAD_LOST_REASONS.map(r => (
                <button
                  key={r}
                  onClick={() => setReason(r)}
                  className={
                    'rounded-md border px-2.5 py-1.5 text-left text-[12px] ' +
                    (reason === r
                      ? 'border-stone-800 bg-stone-800 text-white'
                      : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50')
                  }
                >
                  {REASON_LABEL[r]}
                </button>
              ))}
            </div>
          </div>

          <label className="block">
            <span className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-stone-500">
              Notes
            </span>
            <textarea
              rows={3}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Optional context — what did the customer say?"
              className="h-auto w-full resize-none rounded-md border border-stone-200 bg-white p-2 text-[13px] placeholder:text-stone-400 focus:border-[var(--mon-400)] focus:outline-none"
            />
          </label>

          {markLost.isError && (
            <div className="rounded-md border border-rose-200 bg-rose-50 p-2 text-[12px] text-rose-700">
              {markLost.error instanceof Error ? markLost.error.message : 'Failed.'}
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
            disabled={!reason || markLost.isPending}
            className="rounded-md bg-stone-700 px-3 py-1.5 text-[13px] font-medium text-white hover:bg-stone-800 disabled:opacity-50"
          >
            {markLost.isPending ? 'Saving…' : 'Mark lost'}
          </button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
