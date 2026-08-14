/**
 * HASTA — Leads · Editorial Wellness
 *
 * Pipeline-first view of the CRM:
 *   • Six columns: NEW → CONTACTED → QUALIFIED → CONSULTED → WON → LOST
 *   • Lead cards with gradient avatar, name (Fraunces), phone (mono),
 *     source pill, age-since-touch, and a red dot when SLA breached
 *   • Filter chips for source (Meta, Google, walk-in, etc.) + owner toggle
 *     ("My leads" vs "All leads")
 *   • Stage transitions via per-card dropdown (no DnD library — drag is
 *     a fiddly UX on web for this number of cards, and the dropdown is
 *     keyboard-accessible and screenshot-friendly for support tickets).
 *   • "New Lead" primary CTA opens LeadCreateDrawer
 *
 * Data wiring: useLeads({ branch_id, owner_id }) + useLeadPipeline(branch_id)
 */
import { formatDistanceToNow } from 'date-fns'
import {
  AlertCircle, ArrowRight, CheckSquare, Gauge, Loader2, Phone, Plus,
  Search, Square, User, UserPlus, X,
} from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import axios from '@/lib/axios'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import {
  isStale,
  useLeadPipeline,
  useLeads,
  useTransitionLead,
  type Lead,
  type LeadStage,
} from '@/api/leads'
import { LeadCreateDrawer } from '@/components/leads/LeadCreateDrawer'
import { useBulkAssign, useWorkload } from '@/api/allocation'   // S17-A
import { ScoreBadge } from '@/components/leads/scoring/ScoreBadge'        // S13
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { useDebounce } from '@/hooks/useDebounce'
import { cn } from '@/lib/utils'

const STAGES: LeadStage[] = ['NEW', 'CONTACTED', 'QUALIFIED', 'CONSULTED', 'WON', 'LOST']

const STAGE_LABEL: Record<LeadStage, string> = {
  NEW: 'New', CONTACTED: 'Contacted', QUALIFIED: 'Qualified',
  CONSULTED: 'Consulted', WON: 'Won', LOST: 'Lost',
}

// Editorial tones per stage. Light backgrounds; the column header carries the colour.
const STAGE_TONE: Record<LeadStage, string> = {
  NEW:       'bg-[var(--mon-50)]    border-[var(--mon-200)]    text-[var(--mon-700)]',
  CONTACTED: 'bg-[var(--gold-50)]   border-[var(--gold-200)]   text-[var(--gold-700)]',
  QUALIFIED: 'bg-[var(--kumkum-50)] border-[var(--kumkum-200)] text-[var(--kumkum-700)]',
  CONSULTED: 'bg-[var(--mon-50)]    border-[var(--mon-300)]    text-[var(--mon-700)]',
  WON:       'bg-emerald-50         border-emerald-200         text-emerald-700',
  LOST:      'bg-stone-100          border-stone-300           text-stone-600',
}

// Allowed next stages from the backend state machine (kept in sync manually).
const NEXT_STAGES: Record<LeadStage, LeadStage[]> = {
  NEW:       ['CONTACTED'],
  CONTACTED: ['QUALIFIED'],
  QUALIFIED: ['CONSULTED'],
  CONSULTED: [],  // WON via convert dialog from detail page
  WON:       [],
  LOST:      [],
}

function avatarGradient(id: string): string {
  const gradients = [
    'linear-gradient(135deg, var(--mon-500), var(--mon-700))',
    'linear-gradient(135deg, var(--gold-400), var(--gold-600))',
    'linear-gradient(135deg, var(--kumkum-400), var(--kumkum-600))',
    'linear-gradient(135deg, var(--mon-400), var(--mon-600))',
    'linear-gradient(135deg, var(--gold-500), var(--kumkum-500))',
  ]
  let h = 0
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) | 0
  return gradients[Math.abs(h) % gradients.length]
}

function initials(name: string): string {
  return name.split(' ').filter(Boolean).slice(0, 2).map(w => w[0]!.toUpperCase()).join('')
}

const SOURCE_LABEL: Record<string, string> = {
  customer_app: 'App',
  walk_in:      'Walk-in',
  meta_ad:      'Meta',
  google_ad:    'Google',
  instagram_dm: 'Insta DM',
  whatsapp_dm:  'WhatsApp',
  referral:     'Referral',
  phone_call:   'Phone',
  event:        'Event',
  unknown:      '—',
}

// ── Card ─────────────────────────────────────────────────────────────────────

function LeadCard({ lead, onOpen, selectMode = false, selected = false, onToggleSelect }: {
  lead: Lead
  onOpen: (id: string) => void
  selectMode?: boolean            // S17-A — bulk reassign
  selected?: boolean
  onToggleSelect?: (id: string) => void
}) {
  const stale = isStale(lead)
  const lastTouch =
    lead.last_contacted_at ?? lead.first_contacted_at ?? lead.created_at
  const nextStages = NEXT_STAGES[lead.stage]
  const transition = useTransitionLead(lead.id)

  return (
    <div
      onClick={() => (selectMode ? onToggleSelect?.(lead.id) : onOpen(lead.id))}
      className={cn(
        'group relative cursor-pointer rounded-lg border bg-white p-3 transition',
        'hover:-translate-y-0.5 hover:shadow-sm',
        stale && 'ring-1 ring-rose-300',
        selectMode && selected && 'border-[var(--mon-400)] bg-[var(--mon-50)]',
      )}
    >
      {selectMode && (
        <div className={cn(
          'absolute -left-1.5 -top-1.5 grid h-5 w-5 place-items-center rounded-md border bg-white',
          selected ? 'border-[var(--mon-500)] text-[var(--mon-700)]' : 'border-stone-300 text-stone-300',
        )}>
          {selected
            ? <CheckSquare size={13} strokeWidth={2} />
            : <Square size={13} strokeWidth={2} />}
        </div>
      )}
      {stale && (
        <div className="absolute -right-1.5 -top-1.5 flex h-4 w-4 items-center justify-center rounded-full bg-rose-500 text-white">
          <AlertCircle size={12} strokeWidth={2.25} />
        </div>
      )}

      <div className="flex items-start gap-3">
        <div
          className="grid h-9 w-9 flex-shrink-0 place-items-center rounded-full text-[11px] font-semibold text-white"
          style={{ background: avatarGradient(lead.id) }}
        >
          {initials(lead.full_name)}
        </div>
        <div className="min-w-0 flex-1">
          <div className="truncate font-display font-semibold tracking-tight text-[15px] leading-tight text-stone-800">
            {lead.full_name}
          </div>
          <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-stone-500">
            <Phone size={11} strokeWidth={1.75} />
            <span className="font-mono">{lead.phone}</span>
          </div>
        </div>
      </div>

      <div className="mt-2.5 flex items-center justify-between">
        <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] uppercase tracking-wide text-stone-600">
          {SOURCE_LABEL[lead.source] ?? lead.source}
        </span>
        {lead.score != null && lead.score_bucket && (
          // S13 — compact score badge on every card. Hidden in WON/LOST stages
          // (score is 0 for those — the bucket badge would be misleading).
          lead.stage !== 'WON' && lead.stage !== 'LOST' && (
            <ScoreBadge
              score={lead.score}
              bucket={lead.score_bucket}
              updatedAt={lead.score_updated_at}
              size="sm"
            />
          )
        )}
        <span className={cn(
          'text-[11px] tabular-nums',
          stale ? 'text-rose-600 font-medium' : 'text-stone-400',
        )}>
          {formatDistanceToNow(new Date(lastTouch), { addSuffix: false })}
        </span>
      </div>

      {nextStages.length > 0 && (
        <div className="mt-2 flex gap-1 opacity-0 transition group-hover:opacity-100">
          {nextStages.map(next => (
            <button
              key={next}
              onClick={(e) => {
                e.stopPropagation()
                transition.mutate({ new_stage: next })
              }}
              disabled={transition.isPending}
              className="inline-flex items-center gap-1 rounded border border-stone-200 bg-stone-50 px-2 py-0.5 text-[10px] text-stone-700 hover:bg-stone-100 disabled:opacity-50"
            >
              <ArrowRight size={10} strokeWidth={2} />
              {STAGE_LABEL[next]}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

// ── Column ───────────────────────────────────────────────────────────────────

function StageColumn({
  stage,
  leads,
  onOpen,
  selectMode,
  selectedIds,
  onToggleSelect,
}: {
  stage: LeadStage
  leads: Lead[]
  onOpen: (id: string) => void
  selectMode: boolean
  selectedIds: Set<string>
  onToggleSelect: (id: string) => void
}) {
  return (
    <div className="flex w-72 flex-shrink-0 flex-col">
      <div className={cn(
        'mb-2 rounded-md border px-2.5 py-1.5 text-[12px] font-medium uppercase tracking-wider',
        STAGE_TONE[stage],
      )}>
        <div className="flex items-center justify-between">
          <span>{STAGE_LABEL[stage]}</span>
          <span className="tabular-nums text-[11px] opacity-70">{leads.length}</span>
        </div>
      </div>
      <div className="flex flex-1 flex-col gap-2 overflow-y-auto pr-1">
        {leads.length === 0 && (
          <div className="rounded-md border border-dashed border-stone-200 bg-stone-50 p-3 text-center text-[11px] text-stone-400">
            No leads
          </div>
        )}
        {leads.map(l => (
          <LeadCard
            key={l.id}
            lead={l}
            onOpen={onOpen}
            selectMode={selectMode}
            selected={selectedIds.has(l.id)}
            onToggleSelect={onToggleSelect}
          />
        ))}
      </div>
    </div>
  )
}

// ── Bulk assign bar (S17-A) ──────────────────────────────────────────────────
// Floating action bar shown while select-mode is active. Assign the
// selection to one user, or distribute round-robin across several.

interface StaffLite { id: string; full_name: string; role: string; is_active: boolean }

function BulkAssignBar({
  selectedIds, onDone, onCancel,
}: {
  selectedIds: Set<string>
  onDone: () => void
  onCancel: () => void
}) {
  const { data: staff = [] } = useQuery<StaffLite[]>({
    queryKey: ['staff', 'for-allocation'],
    queryFn: () => axios.get('/staff').then(r => r.data),
  })
  const bulk = useBulkAssign()
  const [targets, setTargets] = useState<string[]>([])

  const toggleTarget = (id: string) =>
    setTargets(t => t.includes(id) ? t.filter(x => x !== id) : [...t, id])

  const submit = () => {
    if (selectedIds.size === 0 || targets.length === 0) return
    const payload = targets.length === 1
      ? { lead_ids: [...selectedIds], owner_id: targets[0] }
      : { lead_ids: [...selectedIds], user_ids: targets }
    bulk.mutate(payload, { onSuccess: onDone })
  }

  return (
    <div className="pointer-events-auto fixed bottom-5 left-1/2 z-40 w-[min(680px,92vw)] -translate-x-1/2 rounded-xl border border-stone-200 bg-white p-3 shadow-xl">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[13px] font-medium text-stone-700">
          {selectedIds.size} lead{selectedIds.size === 1 ? '' : 's'} selected
        </span>
        <button onClick={onCancel} className="rounded p-1 text-stone-400 hover:bg-stone-50 hover:text-stone-700">
          <X size={15} strokeWidth={2} />
        </button>
      </div>
      <div className="mt-2 flex max-h-24 flex-wrap gap-1 overflow-y-auto">
        {staff.filter(u => u.is_active).map(u => (
          <button
            key={u.id}
            onClick={() => toggleTarget(u.id)}
            className={cn(
              'rounded-full border px-2 py-0.5 text-[11px]',
              targets.includes(u.id)
                ? 'border-[var(--mon-600)] bg-[var(--mon-600)] text-white'
                : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50',
            )}
          >
            {u.full_name}
          </button>
        ))}
      </div>
      <div className="mt-2.5 flex items-center justify-between">
        <span className="text-[11px] text-stone-400">
          {targets.length <= 1
            ? 'Pick one person to assign all, or several to distribute round-robin.'
            : `Distributing across ${targets.length} people, round-robin.`}
        </span>
        <button
          onClick={submit}
          disabled={bulk.isPending || selectedIds.size === 0 || targets.length === 0}
          className="inline-flex items-center gap-1.5 rounded-md bg-[var(--mon-700)] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[var(--mon-800)] disabled:opacity-50"
        >
          {bulk.isPending && <Loader2 size={13} className="animate-spin" />}
          Assign
        </button>
      </div>
    </div>
  )
}

// ── Page ─────────────────────────────────────────────────────────────────────

export default function LeadsPage() {
  const navigate = useNavigate()
  const { user: currentUser } = useCurrentUser()
  const [search, setSearch] = useState('')
  const [sourceFilter, setSourceFilter] = useState<string | null>(null)
  const [onlyMine, setOnlyMine] = useState(false)
  const [sortByScore, setSortByScore] = useState(false)    // S13
  const [drawerOpen, setDrawerOpen] = useState(false)
  // S17-A — bulk reassign + workload strip
  const [selectMode, setSelectMode] = useState(false)
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [showWorkload, setShowWorkload] = useState(false)

  const debouncedSearch = useDebounce(search, 200)

  const listParams = useMemo(() => ({
    branch_id: currentUser?.branch_id ?? undefined,
    owner_id:  onlyMine ? currentUser?.id : undefined,
    source:    sourceFilter ?? undefined,
    sort_by:   sortByScore ? ('score' as const) : ('created_at' as const),  // S13
    limit:     200,
  }), [currentUser?.branch_id, currentUser?.id, onlyMine, sourceFilter, sortByScore])

  const { data: leads = [], isLoading } = useLeads(listParams)
  const { data: pipeline } = useLeadPipeline(currentUser?.branch_id ?? undefined)
  const { data: workload = [] } = useWorkload(currentUser?.branch_id ?? undefined, showWorkload)  // S17-A

  const filtered = useMemo(() => {
    if (!debouncedSearch) return leads
    const q = debouncedSearch.toLowerCase()
    return leads.filter(l =>
      l.full_name.toLowerCase().includes(q) ||
      l.phone.includes(q) ||
      (l.email ?? '').toLowerCase().includes(q),
    )
  }, [leads, debouncedSearch])

  const byStage = useMemo(() => {
    const out: Record<LeadStage, Lead[]> = {
      NEW: [], CONTACTED: [], QUALIFIED: [], CONSULTED: [], WON: [], LOST: [],
    }
    for (const l of filtered) out[l.stage].push(l)
    return out
  }, [filtered])

  const totalCount = pipeline?.total ?? leads.length
  const staleCount = useMemo(() => leads.filter(isStale).length, [leads])

  const sources = useMemo(() => {
    const set = new Set(leads.map(l => l.source))
    return Array.from(set).sort()
  }, [leads])

  const onOpen = (id: string) => navigate(`/leads/${id}`)

  return (
    <div className="flex h-full flex-col px-6 py-6">
      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h1 className="font-display font-semibold tracking-tight text-2xl text-stone-800">Leads</h1>
          <div className="mt-1 flex items-center gap-3 text-[12px] text-stone-500">
            <span className="tabular-nums">{totalCount} in pipeline</span>
            {staleCount > 0 && (
              <span className="inline-flex items-center gap-1 text-rose-600">
                <AlertCircle size={11} strokeWidth={2} />
                {staleCount} need attention
              </span>
            )}
          </div>
        </div>
        <button
          onClick={() => setDrawerOpen(true)}
          className="inline-flex items-center gap-1.5 rounded-md bg-[var(--mon-700)] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[var(--mon-800)]"
        >
          <Plus size={14} strokeWidth={2} />
          New Lead
        </button>
      </div>

      {/* ── Filters ────────────────────────────────────────────────────────── */}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative">
          <Search
            size={13}
            strokeWidth={1.75}
            className="absolute left-2.5 top-1/2 -translate-y-1/2 text-stone-400"
          />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search name, phone, email…"
            className="h-8 w-64 rounded-md border border-stone-200 bg-white pl-7 pr-3 text-[13px] placeholder:text-stone-400 focus:border-[var(--mon-400)] focus:outline-none"
          />
        </div>

        <button
          onClick={() => setOnlyMine(v => !v)}
          className={cn(
            'inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[12px]',
            onlyMine
              ? 'border-[var(--mon-300)] bg-[var(--mon-50)] text-[var(--mon-700)]'
              : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50',
          )}
        >
          <User size={12} strokeWidth={1.75} />
          {onlyMine ? 'My leads' : 'All leads'}
        </button>

        {/* S13 — sort by score toggle */}
        <button
          onClick={() => setSortByScore(v => !v)}
          className={cn(
            'inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[12px]',
            sortByScore
              ? 'border-[var(--kumkum-300)] bg-[var(--kumkum-50)] text-[var(--kumkum-700)]'
              : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50',
          )}
          title="Sort each column with hottest leads first"
        >
          <span className="font-mono text-[10px]">↓</span>
          {sortByScore ? 'By score' : 'By age'}
        </button>

        {/* S17-A — bulk reassign mode */}
        <button
          onClick={() => {
            setSelectMode(v => !v)
            setSelectedIds(new Set())
          }}
          className={cn(
            'inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[12px]',
            selectMode
              ? 'border-[var(--mon-300)] bg-[var(--mon-50)] text-[var(--mon-700)]'
              : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50',
          )}
          title="Select leads to reassign in bulk"
        >
          <UserPlus size={12} strokeWidth={1.75} />
          {selectMode ? 'Cancel reassign' : 'Reassign'}
        </button>

        {/* S17-A — workload strip toggle */}
        <button
          onClick={() => setShowWorkload(v => !v)}
          className={cn(
            'inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[12px]',
            showWorkload
              ? 'border-[var(--gold-300)] bg-[var(--gold-50)] text-[var(--gold-700)]'
              : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50',
          )}
          title="Open leads per staff member"
        >
          <Gauge size={12} strokeWidth={1.75} />
          Workload
        </button>

        <div className="ml-2 flex flex-wrap gap-1">
          <button
            onClick={() => setSourceFilter(null)}
            className={cn(
              'rounded-full border px-2 py-0.5 text-[11px]',
              !sourceFilter
                ? 'border-stone-800 bg-stone-800 text-white'
                : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50',
            )}
          >
            All sources
          </button>
          {sources.map(s => (
            <button
              key={s}
              onClick={() => setSourceFilter(s)}
              className={cn(
                'rounded-full border px-2 py-0.5 text-[11px]',
                sourceFilter === s
                  ? 'border-stone-800 bg-stone-800 text-white'
                  : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50',
              )}
            >
              {SOURCE_LABEL[s] ?? s}
            </button>
          ))}
        </div>
      </div>

      {/* ── Workload strip (S17-A) ─────────────────────────────────────────── */}
      {showWorkload && (
        <div className="mb-3 flex flex-wrap gap-2 rounded-lg border border-stone-200 bg-white p-3">
          {workload.length === 0 ? (
            <span className="text-[12px] text-stone-400">No staff workload data.</span>
          ) : workload.map(w => (
            <div key={w.user_id} className="flex items-center gap-2 rounded-md border border-stone-100 bg-stone-50 px-2.5 py-1.5">
              <span className="text-[12px] text-stone-700">{w.full_name}</span>
              <span className="rounded-full bg-[var(--mon-100)] px-1.5 py-0.5 text-[11px] font-medium tabular-nums text-[var(--mon-800)]">
                {w.total}
              </span>
              <span className="text-[10px] text-stone-400">
                {Object.entries(w.by_stage).map(([st, n]) => `${st.slice(0, 1)}${n}`).join(' ')}
              </span>
            </div>
          ))}
        </div>
      )}

      {/* ── Board ──────────────────────────────────────────────────────────── */}
      {isLoading ? (
        <div className="grid flex-1 place-items-center text-stone-400">Loading…</div>
      ) : (
        <div className="flex flex-1 gap-3 overflow-x-auto pb-4">
          {STAGES.map(stage => (
            <StageColumn
              key={stage}
              stage={stage}
              leads={byStage[stage]}
              onOpen={onOpen}
              selectMode={selectMode}
              selectedIds={selectedIds}
              onToggleSelect={(id) => setSelectedIds(prev => {
                const next = new Set(prev)
                next.has(id) ? next.delete(id) : next.add(id)
                return next
              })}
            />
          ))}
        </div>
      )}

      {/* S17-A — floating bulk-assign bar */}
      {selectMode && selectedIds.size > 0 && (
        <BulkAssignBar
          selectedIds={selectedIds}
          onDone={() => { setSelectMode(false); setSelectedIds(new Set()) }}
          onCancel={() => { setSelectMode(false); setSelectedIds(new Set()) }}
        />
      )}

      <LeadCreateDrawer
        open={drawerOpen}
        onOpenChange={setDrawerOpen}
        defaultBranchId={currentUser?.branch_id ?? undefined}
      />
    </div>
  )
}
