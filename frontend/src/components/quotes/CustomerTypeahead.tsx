/**
 * CustomerTypeahead — S8
 *
 * Debounced search across either Patients or Leads. Replaces the
 * paste-in-UUID stub from S7's QuoteCreateDrawer.
 *
 * Three states the parent component cares about:
 *   - Nothing selected  → render a search input with a Patient/Lead toggle
 *   - Searching         → input + dropdown of matches
 *   - Selected          → compact "chip" showing the chosen entity with a
 *                          clear button
 *
 * Behaviour notes:
 *   - The dropdown closes when the user clicks outside it (capture-phase
 *     listener; lifted to document level so it survives portal-rendered
 *     children later).
 *   - Min query length is 2 chars — anything shorter shows the empty
 *     prompt, not network spam.
 *   - We deliberately don't auto-focus on mount: parents often render
 *     this inside a drawer, and the drawer transition fights focus moves.
 */
import { Loader2, Search, Target, User as UserIcon, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'

import { usePatients } from '@/api/patients'
import { useLeads }    from '@/api/leads'
import { cn }          from '@/lib/utils'


export type CustomerKind = 'patient' | 'lead'


export interface SelectedCustomer {
  kind:   CustomerKind
  id:     string
  name:   string
  phone?: string
}


interface Props {
  selected: SelectedCustomer | null
  onSelect: (sel: SelectedCustomer) => void
  onClear:  () => void
  /** Default mode when nothing is selected. Default: 'patient'. */
  initialKind?: CustomerKind
}


// ── Hook: debounced search term ─────────────────────────────────────────────

function useDebounced<T>(value: T, ms: number = 250): T {
  const [d, setD] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setD(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return d
}


export function CustomerTypeahead(props: Props) {
  const [mode, setMode]       = useState<CustomerKind>(
    props.initialKind ?? 'patient',
  )
  const [query, setQuery]     = useState('')
  const [open, setOpen]       = useState(false)
  const containerRef          = useRef<HTMLDivElement>(null)
  const debounced             = useDebounced(query, 250)

  // ── Outside-click handler ────────────────────────────────────────────────
  useEffect(() => {
    if (!open) return
    const handler = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handler, true)
    return () => document.removeEventListener('mousedown', handler, true)
  }, [open])

  // ── Selected chip render ─────────────────────────────────────────────────
  if (props.selected) {
    const Icon = props.selected.kind === 'patient' ? UserIcon : Target
    return (
      <div className="inline-flex items-center gap-2 rounded-full border border-stone-300 bg-stone-50 px-3 py-1.5">
        <Icon size={13} strokeWidth={1.75} className="text-stone-600" />
        <span className="text-[12px] font-medium text-stone-800">
          {props.selected.kind === 'patient' ? 'Patient' : 'Lead'}: {props.selected.name}
        </span>
        {props.selected.phone && (
          <span className="text-[11px] text-stone-500">· {props.selected.phone}</span>
        )}
        <button
          onClick={props.onClear}
          className="text-stone-400 hover:text-rose-600"
          title="Clear customer"
        >
          <X size={12} strokeWidth={1.75} />
        </button>
      </div>
    )
  }

  // ── Search render ────────────────────────────────────────────────────────
  const showDropdown = open && debounced.trim().length >= 2

  return (
    <div ref={containerRef} className="relative">
      {/* Mode toggle */}
      <div className="mb-2 flex gap-1.5">
        <ToggleBtn
          icon={<UserIcon size={12} strokeWidth={1.75} />}
          label="Patient"
          active={mode === 'patient'}
          onClick={() => { setMode('patient'); setQuery(''); setOpen(false) }}
        />
        <ToggleBtn
          icon={<Target size={12} strokeWidth={1.75} />}
          label="Lead"
          active={mode === 'lead'}
          onClick={() => { setMode('lead'); setQuery(''); setOpen(false) }}
        />
      </div>

      {/* Search input */}
      <div className="relative">
        <Search size={13} strokeWidth={1.75}
                className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-stone-400" />
        <input
          value={query}
          onChange={e => { setQuery(e.target.value); setOpen(true) }}
          onFocus={() => setOpen(true)}
          placeholder={`Search ${mode}s by name or phone…`}
          className="w-full rounded-md border border-stone-200 bg-white py-1.5 pl-8 pr-2 text-[13px] outline-none focus:border-stone-400"
        />
      </div>

      {/* Dropdown */}
      {showDropdown && (
        <SearchDropdown
          mode={mode}
          query={debounced}
          onPick={sel => {
            props.onSelect(sel)
            setQuery('')
            setOpen(false)
          }}
        />
      )}
    </div>
  )
}


// ── Dropdown body — fetches one of two hooks based on mode ──────────────────

function SearchDropdown({ mode, query, onPick }: {
  mode: CustomerKind
  query: string
  onPick: (sel: SelectedCustomer) => void
}) {
  return mode === 'patient'
    ? <PatientDropdownBody query={query} onPick={onPick} />
    : <LeadDropdownBody    query={query} onPick={onPick} />
}


function PatientDropdownBody({ query, onPick }: {
  query: string
  onPick: (sel: SelectedCustomer) => void
}) {
  const { data, isLoading } = usePatients({
    search:    query,
    page:      1,
    page_size: 8,
    is_active: true,
  })

  const items = useMemo(() => {
    // patientsApi.list returns a paged response — adapt either shape.
    const raw: any = data ?? {}
    return (raw.items ?? raw.patients ?? raw.results ?? []) as any[]
  }, [data])

  return (
    <DropdownShell isLoading={isLoading} count={items.length}>
      {items.map(p => (
        <DropdownRow
          key={p.id}
          icon={<UserIcon size={13} strokeWidth={1.75} className="text-stone-500" />}
          title={`${p.first_name ?? p.firstName ?? ''} ${p.last_name ?? p.lastName ?? ''}`.trim()}
          subtitle={[p.phone, p.email].filter(Boolean).join(' · ')}
          onClick={() => onPick({
            kind:  'patient',
            id:    p.id,
            name:  `${p.first_name ?? p.firstName ?? ''} ${p.last_name ?? p.lastName ?? ''}`.trim(),
            phone: p.phone,
          })}
        />
      ))}
    </DropdownShell>
  )
}


function LeadDropdownBody({ query, onPick }: {
  query: string
  onPick: (sel: SelectedCustomer) => void
}) {
  const { data, isLoading } = useLeads({
    q:          query,
    page:       1,
    page_size:  8,
  })

  // useLeads returns Lead[] directly (no pagination wrapper).
  const items = useMemo(() => (data ?? []) as any[], [data])

  return (
    <DropdownShell isLoading={isLoading} count={items.length}>
      {items.map(l => (
        <DropdownRow
          key={l.id}
          icon={<Target size={13} strokeWidth={1.75} className="text-stone-500" />}
          title={l.full_name ?? l.fullName ?? '(no name)'}
          subtitle={[l.phone, l.stage].filter(Boolean).join(' · ')}
          onClick={() => onPick({
            kind:  'lead',
            id:    l.id,
            name:  l.full_name ?? l.fullName ?? '',
            phone: l.phone,
          })}
        />
      ))}
    </DropdownShell>
  )
}


// ── Render primitives ───────────────────────────────────────────────────────

function ToggleBtn(props: {
  icon: React.ReactNode
  label: string
  active: boolean
  onClick: () => void
}) {
  return (
    <button
      onClick={props.onClick}
      className={cn(
        'inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[12px] transition',
        props.active
          ? 'border-stone-800 bg-stone-800 text-white'
          : 'border-stone-200 bg-white text-stone-700 hover:bg-stone-50',
      )}
    >
      {props.icon}
      {props.label}
    </button>
  )
}


function DropdownShell({ isLoading, count, children }: {
  isLoading: boolean
  count: number
  children: React.ReactNode
}) {
  return (
    <div className="absolute left-0 right-0 top-full z-40 mt-1 max-h-72 overflow-y-auto rounded-md border border-stone-200 bg-white shadow-lg">
      {isLoading && (
        <div className="flex items-center gap-2 px-3 py-3 text-[12px] text-stone-500">
          <Loader2 size={12} className="animate-spin" />
          Searching…
        </div>
      )}
      {!isLoading && count === 0 && (
        <div className="px-3 py-3 text-[12px] text-stone-500">
          No matches — try a different term, or paste the full phone number.
        </div>
      )}
      {!isLoading && count > 0 && children}
    </div>
  )
}


function DropdownRow(props: {
  icon: React.ReactNode
  title: string
  subtitle?: string
  onClick: () => void
}) {
  return (
    <button
      onClick={props.onClick}
      className="flex w-full items-start gap-2 border-b border-stone-100 px-3 py-2 text-left last:border-0 hover:bg-stone-50"
    >
      <span className="mt-0.5">{props.icon}</span>
      <span className="min-w-0 flex-1">
        <div className="truncate text-[13px] text-stone-800">{props.title || '(no name)'}</div>
        {props.subtitle && (
          <div className="truncate text-[11px] text-stone-500">{props.subtitle}</div>
        )}
      </span>
    </button>
  )
}
