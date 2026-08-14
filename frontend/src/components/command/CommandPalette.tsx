/**
 * CommandPalette — S24.
 *
 * The ⌘K palette behind the TopBar search box (which was previously a dead,
 * read-only input). Two result groups:
 *   • Pages    — role-gated navigation commands (mirrors the sidebar + settings
 *                nav, the single source of truth for what a role can reach).
 *   • Patients — live lookup via GET /patients?search= (name / phone / email /
 *                HAC code), only when the query is ≥ 2 chars.
 *
 * Keyboard: ⌘K / Ctrl-K toggles (handled in AppLayout); ↑/↓ move, Enter opens,
 * Esc closes. Self-contained — no new dependency.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Search, CornerDownLeft, User, ArrowRight } from 'lucide-react'

import axios from '@/lib/axios'
import { useAuthStore } from '@/stores/authStore'
import { useCommandPaletteStore } from '@/stores/commandPaletteStore'
import type { UserRole } from '@/types'

// ── Navigation commands (role-gated; [] = every role) ──────────────────────────
const ADMIN: UserRole[] = ['BRANCH_MGR', 'SUPER_ADMIN']
const SUPER: UserRole[] = ['SUPER_ADMIN']
const CLINICAL: UserRole[] = ['DOCTOR', 'BRANCH_MGR', 'SUPER_ADMIN']
const REVENUE: UserRole[] = ['FRONT_DESK', 'CASHIER', 'BRANCH_MGR', 'SUPER_ADMIN']
const CASHIER: UserRole[] = ['CASHIER', 'BRANCH_MGR', 'SUPER_ADMIN']
const INVENTORY: UserRole[] = ['INVENTORY_MGR', 'BRANCH_MGR', 'SUPER_ADMIN']

interface NavCommand { label: string; to: string; group: string; roles: UserRole[] }

const NAV_COMMANDS: NavCommand[] = [
  { label: 'Dashboard',        to: '/dashboard',     group: 'Overview',   roles: [] },
  { label: 'Appointments',     to: '/appointments',  group: 'Front Desk', roles: [] },
  { label: 'Queue Board',      to: '/queue',         group: 'Front Desk', roles: [] },
  { label: 'Patients',         to: '/patients',      group: 'Front Desk', roles: [] },
  { label: 'Clinical Notes',   to: '/clinical',      group: 'Clinical',   roles: CLINICAL },
  { label: 'Dental Courses',   to: '/dental-courses',group: 'Clinical',   roles: ['DOCTOR', 'FRONT_DESK', 'BRANCH_MGR', 'SUPER_ADMIN'] },
  { label: 'Leads',            to: '/leads',         group: 'Sales',      roles: [] },
  { label: 'Quotes',           to: '/quotes',        group: 'Sales',      roles: [] },
  { label: 'Memberships',      to: '/memberships',   group: 'Sales',      roles: [] },
  { label: 'Packages',         to: '/packages',      group: 'Sales',      roles: [] },
  { label: 'Wallet',           to: '/wallet',        group: 'Sales',      roles: [] },
  { label: 'POS',              to: '/pos',           group: 'Billing',    roles: REVENUE },
  { label: 'Invoices',         to: '/invoices',      group: 'Billing',    roles: [] },
  { label: 'Payments',         to: '/payments',      group: 'Billing',    roles: CASHIER },
  { label: 'Reconciliation',   to: '/reconciliation',group: 'Billing',    roles: CASHIER },
  { label: 'Inventory',        to: '/inventory',     group: 'Operations', roles: INVENTORY },
  { label: 'Marketing',        to: '/marketing',     group: 'Marketing',  roles: ADMIN },
  { label: 'Ad Attribution',   to: '/ad-attribution',group: 'Marketing',  roles: ADMIN },
  { label: 'Recommendations',  to: '/recommendations-performance', group: 'Marketing', roles: ADMIN },
  { label: 'Reports',          to: '/reports',       group: 'Finance',    roles: ADMIN },
  { label: 'Accounting',       to: '/accounting',    group: 'Finance',    roles: ADMIN },
  // Settings sub-pages
  { label: 'Settings',         to: '/settings',          group: 'Settings', roles: ADMIN },
  { label: 'Branches',         to: '/settings/branches', group: 'Settings', roles: SUPER },
  { label: 'Staff',            to: '/settings/staff',    group: 'Settings', roles: ADMIN },
  { label: 'Rooms',            to: '/settings/rooms',    group: 'Settings', roles: ADMIN },
  { label: 'Services',         to: '/settings/services', group: 'Settings', roles: ADMIN },
  { label: 'Incentives',       to: '/settings/incentives', group: 'Settings', roles: ADMIN },
  { label: 'Communications',   to: '/settings/communications', group: 'Settings', roles: ADMIN },
  { label: 'Zoho Books',       to: '/settings/zoho',     group: 'Settings', roles: ADMIN },
  { label: 'Ad Accounts',      to: '/settings/ad-accounts', group: 'Settings', roles: SUPER },
  { label: 'Automation Rules', to: '/settings/automation', group: 'Settings', roles: ADMIN },
  { label: 'Lead Allocation',  to: '/settings/lead-allocation', group: 'Settings', roles: ADMIN },
]

interface PatientHit { id: string; full_name: string; hac_code: string; phone: string }

type Row =
  | { kind: 'nav'; key: string; label: string; sub: string; to: string }
  | { kind: 'patient'; key: string; label: string; sub: string; to: string }

export default function CommandPalette() {
  const navigate  = useNavigate()
  const open      = useCommandPaletteStore((s) => s.open)
  const setOpen   = useCommandPaletteStore((s) => s.setOpen)
  const role      = useAuthStore((s) => s.user?.role) as UserRole | undefined

  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)

  // Reset + focus when opened.
  useEffect(() => {
    if (open) {
      setQuery('')
      setActive(0)
      setTimeout(() => inputRef.current?.focus(), 0)
    }
  }, [open])

  const q = query.trim().toLowerCase()

  const navRows: Row[] = useMemo(() => {
    return NAV_COMMANDS
      .filter((c) => c.roles.length === 0 || (role && c.roles.includes(role)))
      .filter((c) => !q || c.label.toLowerCase().includes(q) || c.group.toLowerCase().includes(q))
      .slice(0, 8)
      .map((c) => ({ kind: 'nav', key: `nav:${c.to}`, label: c.label, sub: c.group, to: c.to }))
  }, [q, role])

  // Live patient lookup (≥ 2 chars). Only fires while the palette is open.
  const patientsQuery = useQuery<{ items: PatientHit[] }>({
    queryKey: ['command-patients', q],
    enabled:  open && q.length >= 2,
    queryFn:  () =>
      axios.get('/patients', { params: { search: query.trim(), page_size: 6 } }).then((r) => r.data),
  })

  const patientRows: Row[] = useMemo(
    () =>
      (patientsQuery.data?.items ?? []).map((p) => ({
        kind: 'patient' as const,
        key:  `patient:${p.id}`,
        label: p.full_name,
        sub:  [p.hac_code, p.phone].filter(Boolean).join(' · '),
        to:   `/patients/${p.id}`,
      })),
    [patientsQuery.data],
  )

  const rows: Row[] = useMemo(() => [...navRows, ...patientRows], [navRows, patientRows])

  // Keep the active index in range as results change.
  useEffect(() => { setActive((a) => Math.min(a, Math.max(0, rows.length - 1))) }, [rows.length])

  const go = (row?: Row) => {
    if (!row) return
    setOpen(false)
    navigate(row.to)
  }

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive((a) => Math.min(a + 1, rows.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)) }
    else if (e.key === 'Enter') { e.preventDefault(); go(rows[active]) }
    else if (e.key === 'Escape') { e.preventDefault(); setOpen(false) }
  }

  if (!open) return null

  const firstPatientIdx = navRows.length

  return (
    <div
      className="fixed inset-0 z-[100] flex items-start justify-center bg-black/30 pt-[12vh] px-4"
      onClick={() => setOpen(false)}
    >
      <div
        className="w-full max-w-xl overflow-hidden rounded-xl border bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b px-3.5 py-3">
          <Search className="h-4 w-4 text-gray-400" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => { setQuery(e.target.value); setActive(0) }}
            onKeyDown={onKeyDown}
            placeholder="Search pages and patients…"
            className="flex-1 bg-transparent text-sm outline-none placeholder:text-gray-400"
          />
          <kbd className="rounded border bg-gray-50 px-1.5 py-0.5 text-[10px] text-gray-400">Esc</kbd>
        </div>

        <div className="max-h-[55vh] overflow-y-auto py-1">
          {rows.length === 0 && (
            <p className="px-4 py-6 text-center text-sm text-muted-foreground">
              {q ? 'No matches.' : 'Type to search pages and patients.'}
            </p>
          )}

          {navRows.length > 0 && (
            <div className="px-2 pb-1 pt-2 text-[11px] font-medium uppercase tracking-wide text-gray-400">Pages</div>
          )}
          {navRows.map((row, i) => (
            <Item key={row.key} row={row} activeRow={i === active}
                  onHover={() => setActive(i)} onClick={() => go(row)} />
          ))}

          {(patientRows.length > 0 || (q.length >= 2 && patientsQuery.isFetching)) && (
            <div className="px-2 pb-1 pt-2 text-[11px] font-medium uppercase tracking-wide text-gray-400">Patients</div>
          )}
          {q.length >= 2 && patientsQuery.isFetching && patientRows.length === 0 && (
            <p className="px-4 py-2 text-xs text-muted-foreground">Searching…</p>
          )}
          {patientRows.map((row, i) => {
            const idx = firstPatientIdx + i
            return (
              <Item key={row.key} row={row} activeRow={idx === active}
                    onHover={() => setActive(idx)} onClick={() => go(row)} />
            )
          })}
        </div>

        <div className="flex items-center gap-3 border-t px-3.5 py-2 text-[11px] text-gray-400">
          <span className="inline-flex items-center gap-1"><CornerDownLeft className="h-3 w-3" /> to open</span>
          <span>↑↓ to navigate</span>
        </div>
      </div>
    </div>
  )
}

function Item({ row, activeRow, onHover, onClick }: {
  row: Row; activeRow: boolean; onHover: () => void; onClick: () => void
}) {
  return (
    <button
      onMouseEnter={onHover}
      onClick={onClick}
      className={`flex w-full items-center gap-3 px-3.5 py-2 text-left text-sm ${activeRow ? 'bg-teal-50' : ''}`}
    >
      {row.kind === 'patient'
        ? <User className="h-4 w-4 shrink-0 text-gray-400" />
        : <ArrowRight className="h-4 w-4 shrink-0 text-gray-400" />}
      <span className="flex-1 truncate">{row.label}</span>
      <span className="truncate text-xs text-muted-foreground">{row.sub}</span>
    </button>
  )
}
