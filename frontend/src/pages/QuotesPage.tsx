/**
 * HASTA — Quotes · Editorial Wellness
 *
 * List view of all quotes for the current branch. Status filter chips
 * across the top, search by quote number, click row to open detail.
 *
 * Data:  useQuotes({ branch_id, status })
 */
import { formatDistanceToNow, format } from 'date-fns'
import { FileText, Plus, Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { useQuotes, type Quote, type QuoteStatus, QUOTE_STATUSES } from '@/api/quotes'
import { QuoteCreateDrawer } from '@/components/quotes/QuoteCreateDrawer'
import { useAuthStore } from '@/stores/authStore'
import { cn } from '@/lib/utils'


// ── Status pill colours ─────────────────────────────────────────────────────

const STATUS_CLASS: Record<QuoteStatus, string> = {
  DRAFT:     'border-amber-200  bg-amber-50  text-amber-700',
  SENT:      'border-blue-200   bg-blue-50   text-blue-700',
  VIEWED:    'border-indigo-200 bg-indigo-50 text-indigo-700',
  ACCEPTED:  'border-emerald-200 bg-emerald-50 text-emerald-700',
  DECLINED:  'border-rose-200   bg-rose-50   text-rose-700',
  EXPIRED:   'border-amber-200  bg-amber-50  text-amber-800',
  CANCELLED: 'border-stone-200  bg-stone-100 text-stone-500',
}


function fmtINR(value: string | null | undefined): string {
  if (!value) return '—'
  const n = parseFloat(value)
  if (!Number.isFinite(n)) return '—'
  return `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
}


export default function QuotesPage() {
  const navigate = useNavigate()
  const currentUser = useAuthStore(s => s.user)

  const [statusFilter, setStatusFilter] = useState<QuoteStatus | null>(null)
  const [search,       setSearch]       = useState('')
  const [drawerOpen,   setDrawerOpen]   = useState(false)

  const { data: quotes, isLoading } = useQuotes({
    branch_id: currentUser?.branch_id ?? undefined,
    status:    statusFilter ?? undefined,
  })

  const filtered = useMemo(() => {
    if (!quotes) return []
    if (!search.trim()) return quotes
    const q = search.trim().toLowerCase()
    return quotes.filter(qu =>
      qu.quote_number.toLowerCase().includes(q) ||
      qu.title.toLowerCase().includes(q),
    )
  }, [quotes, search])

  return (
    <div className="flex h-full flex-col bg-stone-50">
      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <div className="border-b border-stone-200 bg-white px-6 py-4">
        <div className="flex items-end justify-between gap-4">
          <div>
            <div className="font-display font-semibold tracking-tight text-2xl text-stone-900">Quotes</div>
            <div className="mt-0.5 text-[12px] text-stone-500">
              Customer-facing proposals. Send via WhatsApp; convert to invoice on accept.
            </div>
          </div>
          <button
            onClick={() => setDrawerOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-md bg-stone-800 px-3 py-1.5 text-[13px] font-medium text-white hover:bg-stone-900"
          >
            <Plus size={14} strokeWidth={1.75} />
            New quote
          </button>
        </div>

        {/* ── Filters row ──────────────────────────────────────────────────── */}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {/* All chip + per-status chips */}
          <button
            onClick={() => setStatusFilter(null)}
            className={cn(
              'rounded-full border px-2.5 py-1 text-[11px] transition',
              statusFilter === null
                ? 'border-stone-800 bg-stone-800 text-white'
                : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50',
            )}
          >
            All
          </button>
          {QUOTE_STATUSES.map(s => (
            <button
              key={s}
              onClick={() => setStatusFilter(statusFilter === s ? null : s)}
              className={cn(
                'rounded-full border px-2.5 py-1 text-[11px] transition',
                statusFilter === s
                  ? 'border-stone-800 bg-stone-800 text-white'
                  : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50',
              )}
            >
              {s}
            </button>
          ))}

          {/* Search */}
          <div className="ml-auto flex items-center gap-1.5 rounded-md border border-stone-200 bg-white px-2 py-1">
            <Search size={13} strokeWidth={1.75} className="text-stone-400" />
            <input
              value={search}
              onChange={e => setSearch(e.target.value)}
              placeholder="Search quote # or title"
              className="w-56 bg-transparent text-[12px] outline-none placeholder:text-stone-400"
            />
          </div>
        </div>
      </div>

      {/* ── Body ───────────────────────────────────────────────────────────── */}
      <div className="flex-1 overflow-y-auto p-6">
        {isLoading ? (
          <div className="grid h-40 place-items-center rounded-lg border border-stone-200 bg-white text-stone-400">
            Loading…
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState onCreate={() => setDrawerOpen(true)} hasFilter={search !== '' || statusFilter !== null} />
        ) : (
          <div className="overflow-hidden rounded-lg border border-stone-200 bg-white">
            <table className="w-full text-[13px]">
              <thead>
                <tr className="border-b border-stone-200 bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
                  <th className="px-4 py-2.5 font-medium">Quote #</th>
                  <th className="px-4 py-2.5 font-medium">Title</th>
                  <th className="px-4 py-2.5 font-medium">Status</th>
                  <th className="px-4 py-2.5 text-right font-medium">Total</th>
                  <th className="px-4 py-2.5 font-medium">Valid until</th>
                  <th className="px-4 py-2.5 font-medium">Updated</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map(q => (
                  <QuoteRow
                    key={q.id}
                    quote={q}
                    onOpen={() => navigate(`/quotes/${q.id}`)}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <QuoteCreateDrawer
        open={drawerOpen}
        onOpenChange={setDrawerOpen}
      />
    </div>
  )
}


function EmptyState({ onCreate, hasFilter }: {
  onCreate: () => void
  hasFilter: boolean
}) {
  return (
    <div className="grid h-64 place-items-center rounded-lg border border-stone-200 bg-white">
      <div className="text-center">
        <FileText size={28} strokeWidth={1.25} className="mx-auto text-stone-300" />
        <div className="mt-2 font-display font-semibold tracking-tight text-lg text-stone-700">
          {hasFilter ? 'No quotes match' : 'No quotes yet'}
        </div>
        <div className="mt-1 max-w-md text-[13px] text-stone-500">
          {hasFilter
            ? 'Try clearing the status filter or the search box.'
            : 'Create a quote from a consultation or a walk-in enquiry.'}
        </div>
        {!hasFilter && (
          <button
            onClick={onCreate}
            className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-stone-800 px-3 py-1.5 text-[13px] font-medium text-white hover:bg-stone-900"
          >
            <Plus size={14} strokeWidth={1.75} />
            New quote
          </button>
        )}
      </div>
    </div>
  )
}


function QuoteRow({ quote, onOpen }: { quote: Quote; onOpen: () => void }) {
  return (
    <tr
      onClick={onOpen}
      className="cursor-pointer border-b border-stone-100 last:border-0 hover:bg-stone-50"
    >
      <td className="px-4 py-3">
        <div className="font-mono text-[12px] text-stone-800">{quote.quote_number}</div>
      </td>
      <td className="px-4 py-3">
        <div className="text-stone-800">{quote.title}</div>
      </td>
      <td className="px-4 py-3">
        <span className={cn(
          'inline-block rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wide',
          STATUS_CLASS[quote.status],
        )}>
          {quote.status}
        </span>
      </td>
      <td className="px-4 py-3 text-right font-mono text-stone-700">
        {fmtINR(quote.total)}
      </td>
      <td className="px-4 py-3 text-[12px] text-stone-600">
        {format(new Date(quote.valid_until), 'd MMM yyyy')}
      </td>
      <td className="px-4 py-3 text-[12px] text-stone-500">
        {formatDistanceToNow(new Date(quote.updated_at), { addSuffix: true })}
      </td>
    </tr>
  )
}
