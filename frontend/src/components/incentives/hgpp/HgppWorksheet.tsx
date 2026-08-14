/**
 * HgppWorksheet.tsx — the Doctor sheets: 12 FY months × one doctor at a time.
 *
 * Left columns come FROM THE LEDGER (collected / packages / procedures —
 * derived cash-basis from payments, read-only). Middle columns are the
 * MONTHLY INPUTS (editable while OPEN). Right columns are the computed
 * EARNINGS. Locking a month freezes its whole row forever.
 */
import { useMemo, useState } from 'react'
import { Loader2, Lock, LockOpen } from 'lucide-react'

import {
  formatINR,
  type HgppMonthRow,
  type HgppWorksheetDoctor,
  useHgppWorksheet,
  useLockMonth,
  useSaveMonthlyInputs,
  useUnlockMonth,
} from '@/api/hgpp'
import { HgppApiError } from './HgppApiError'
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { cn } from '@/lib/utils'

const MONTH_FMT = new Intl.DateTimeFormat('en-IN', { month: 'short', year: '2-digit' })

const INPUT_COLS: Array<{ key: string; label: string; pct?: boolean }> = [
  { key: 'consults_seen', label: 'Consults' },
  { key: 'conversion_pct', label: 'Conv %', pct: true },
  { key: 'repeat_patients', label: 'Repeats' },
  { key: 'google_reviews', label: 'Reviews' },
  { key: 'videos', label: 'Videos' },
  { key: 'camps', label: 'Camps' },
  { key: 'satisfaction_pct', label: 'Satisf %', pct: true },
  { key: 'responses', label: 'Resp.' },
]

export function HgppWorksheetPanel({ branchId, fyStart }: {
  branchId: string; fyStart: string
}) {
  const { data: ws, isLoading, isError, error } = useHgppWorksheet(branchId, fyStart)
  const [activeDoctor, setActiveDoctor] = useState<string | null>(null)

  if (isError) return <HgppApiError error={error} what="monthly worksheet" />
  if (isLoading) {
    return <div className="p-6"><Loader2 className="h-5 w-5 animate-spin text-stone-400" /></div>
  }
  if (!ws || ws.doctors.length === 0) {
    return (
      <div className="rounded-xl border border-stone-200 bg-white p-6 text-sm text-[var(--ink-500)]">
        No doctors on the scheme. Add participants in the Rate card tab first.
      </div>
    )
  }

  const current = ws.doctors.find(d => d.staff_id === activeDoctor) ?? ws.doctors[0]

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {ws.doctors.map(d => (
          <button key={d.staff_id}
            onClick={() => setActiveDoctor(d.staff_id)}
            className={cn(
              'rounded-full px-3.5 py-1.5 text-sm',
              d.staff_id === current.staff_id
                ? 'bg-emerald-600 text-white'
                : 'border border-stone-200 bg-white text-stone-700 hover:bg-stone-50',
            )}>
            {d.staff_name}
          </button>
        ))}
      </div>
      <DoctorGrid branchId={branchId} doctor={current} />
    </div>
  )
}

function DoctorGrid({ branchId, doctor }: {
  branchId: string; doctor: HgppWorksheetDoctor
}) {
  const { user } = useCurrentUser()
  const saveInputs = useSaveMonthlyInputs(branchId)
  const lock = useLockMonth(branchId)
  const unlock = useUnlockMonth(branchId)

  const totals = useMemo(() => {
    const sum = (fn: (r: HgppMonthRow) => number) =>
      doctor.months.reduce((a, r) => a + fn(r), 0)
    return {
      collected: sum(r => parseFloat(r.collected)),
      takeHome: sum(r => parseFloat(r.earnings.total_take_home)),
      incentive: sum(r => parseFloat(r.earnings.incentive_only)),
    }
  }, [doctor])

  const onCellSave = (row: HgppMonthRow, key: string, raw: string) => {
    const col = INPUT_COLS.find(c => c.key === key)!
    const num = col.pct ? (Number(raw) || 0) / 100 : Number(raw) || 0
    const currentVal = col.pct
      ? parseFloat(row.inputs[key as keyof typeof row.inputs] as string)
      : Number(row.inputs[key as keyof typeof row.inputs])
    if (num === currentVal) return
    saveInputs.mutate({
      staffId: doctor.staff_id, month: row.month, inputs: { [key]: num } as any,
    })
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-stone-200 bg-white">
      <table className="w-full min-w-[1100px] text-sm">
        <thead>
          <tr className="border-b border-stone-100 bg-stone-50 text-[11px] uppercase tracking-wide text-[var(--ink-500)]">
            <th className="px-3 py-2 text-left font-medium">Month</th>
            <th className="px-2 py-2 text-right font-medium" title="From payments ledger">Collected</th>
            <th className="px-2 py-2 text-right font-medium" title="Fully-settled packages">Pkg</th>
            <th className="px-2 py-2 text-right font-medium" title="Fully-settled procedures">Proc</th>
            {INPUT_COLS.map(c => (
              <th key={c.key} className="px-2 py-2 text-right font-medium text-amber-700">
                {c.label}
              </th>
            ))}
            <th className="px-2 py-2 text-right font-medium">Incentive</th>
            <th className="px-2 py-2 text-right font-medium">Take-home</th>
            <th className="px-2 py-2 text-center font-medium">Lock</th>
          </tr>
        </thead>
        <tbody>
          {doctor.months.map(row => {
            const locked = row.status === 'LOCKED'
            return (
              <tr key={row.month}
                className={cn('border-b border-stone-50',
                  locked && 'bg-stone-50/60')}>
                <td className="px-3 py-1.5 whitespace-nowrap text-stone-700">
                  {MONTH_FMT.format(new Date(row.month))}
                </td>
                <td className="px-2 py-1.5 text-right tabular-nums">{formatINR(row.collected)}</td>
                <td className="px-2 py-1.5 text-right tabular-nums">{row.packages_done}</td>
                <td className="px-2 py-1.5 text-right tabular-nums">{row.procedures_done}</td>
                {INPUT_COLS.map(c => {
                  const raw = row.inputs[c.key as keyof typeof row.inputs]
                  const display = c.pct
                    ? Math.round(parseFloat(raw as string) * 100)
                    : Number(raw)
                  return (
                    <td key={c.key} className="px-1 py-1">
                      <input
                        type="number" min={0} max={c.pct ? 100 : undefined}
                        disabled={locked}
                        defaultValue={display}
                        onBlur={e => onCellSave(row, c.key, e.target.value)}
                        className={cn(
                          'w-16 rounded border border-transparent bg-transparent px-1.5 py-1 text-right text-sm tabular-nums',
                          locked
                            ? 'text-stone-400'
                            : 'hover:border-stone-200 focus:border-emerald-400 focus:bg-white focus:outline-none',
                        )}
                      />
                    </td>
                  )
                })}
                <td className="px-2 py-1.5 text-right tabular-nums text-emerald-700">
                  {formatINR(row.earnings.incentive_only)}
                </td>
                <td className="px-2 py-1.5 text-right font-medium tabular-nums text-stone-800">
                  {formatINR(row.earnings.total_take_home)}
                </td>
                <td className="px-2 py-1.5 text-center">
                  {locked ? (
                    <button
                      title={user?.role === 'SUPER_ADMIN'
                        ? 'Unlock (SUPER_ADMIN, audited)'
                        : `Locked ${row.locked_at?.slice(0, 10) ?? ''}`}
                      disabled={user?.role !== 'SUPER_ADMIN' || unlock.isPending}
                      onClick={() => {
                        const note = window.prompt(
                          'Unlocking rewrites a paid month. Reason (mandatory, audited):')
                        if (note && note.trim().length >= 5) {
                          unlock.mutate({ staffId: doctor.staff_id, month: row.month, note })
                        }
                      }}
                      className="rounded p-1 text-stone-500 disabled:cursor-not-allowed"
                    >
                      <Lock className="h-4 w-4" />
                    </button>
                  ) : (
                    <button
                      title="Lock this month (freezes the payout forever)"
                      disabled={lock.isPending}
                      onClick={() => {
                        if (window.confirm(
                          `Lock ${MONTH_FMT.format(new Date(row.month))} for ${doctor.staff_name}? ` +
                          'The payout freezes and never recomputes.')) {
                          lock.mutate({ staffId: doctor.staff_id, month: row.month })
                        }
                      }}
                      className="rounded p-1 text-stone-300 hover:bg-emerald-50 hover:text-emerald-600"
                    >
                      <LockOpen className="h-4 w-4" />
                    </button>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
        <tfoot>
          <tr className="bg-stone-50 font-medium text-stone-800">
            <td className="px-3 py-2">FY total</td>
            <td className="px-2 py-2 text-right tabular-nums">{formatINR(totals.collected)}</td>
            <td colSpan={INPUT_COLS.length + 2} />
            <td className="px-2 py-2 text-right tabular-nums text-emerald-700">
              {formatINR(totals.incentive)}
            </td>
            <td className="px-2 py-2 text-right tabular-nums">{formatINR(totals.takeHome)}</td>
            <td />
          </tr>
        </tfoot>
      </table>
      <p className="border-t border-stone-100 px-3 py-2 text-xs text-[var(--ink-500)]">
        Collected / Pkg / Proc derive live from the payments ledger (cash basis; a
        package counts in the month its final payment lands). Amber columns are
        manual monthly inputs — click a cell to edit; changes save on blur.
      </p>
    </div>
  )
}
