/**
 * SearchCommand — S25 (supersedes the S24 modal palette).
 *
 * The TopBar search box IS the input, and results drop down anchored directly
 * beneath it (no separate centered window). Pages (role-gated navigation) +
 * live patient lookup (GET /patients?search=, ≥ 2 chars). Opens on focus or
 * ⌘K (AppLayout focuses #hasta-search); closes on Esc or outside click.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Search, User, ArrowRight } from 'lucide-react'

import axios from '@/lib/axios'
import { useAuthStore } from '@/stores/authStore'
import type { UserRole } from '@/types'
import styles from './TopBar.module.css'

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

export default function SearchCommand() {
  const navigate = useNavigate()
  const role     = useAuthStore((s) => s.user?.role) as UserRole | undefined

  const [open, setOpen]     = useState(false)
  const [query, setQuery]   = useState('')
  const [active, setActive] = useState(0)
  const wrapRef  = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  // Close on outside click.
  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [open])

  const q = query.trim().toLowerCase()

  const navRows: Row[] = useMemo(() =>
    NAV_COMMANDS
      .filter((c) => c.roles.length === 0 || (role && c.roles.includes(role)))
      .filter((c) => !q || c.label.toLowerCase().includes(q) || c.group.toLowerCase().includes(q))
      .slice(0, 8)
      .map((c) => ({ kind: 'nav', key: `nav:${c.to}`, label: c.label, sub: c.group, to: c.to })),
  [q, role])

  const patientsQuery = useQuery<{ items: PatientHit[] }>({
    queryKey: ['command-patients', q],
    enabled:  open && q.length >= 2,
    queryFn:  () =>
      axios.get('/patients', { params: { search: query.trim(), page_size: 6 } }).then((r) => r.data),
  })

  const patientRows: Row[] = useMemo(() =>
    (patientsQuery.data?.items ?? []).map((p) => ({
      kind: 'patient' as const,
      key:  `patient:${p.id}`,
      label: p.full_name,
      sub:  [p.hac_code, p.phone].filter(Boolean).join(' · '),
      to:   `/patients/${p.id}`,
    })),
  [patientsQuery.data])

  const rows: Row[] = useMemo(() => [...navRows, ...patientRows], [navRows, patientRows])
  useEffect(() => { setActive((a) => Math.min(a, Math.max(0, rows.length - 1))) }, [rows.length])

  const go = (row?: Row) => {
    if (!row) return
    setOpen(false)
    setQuery('')
    inputRef.current?.blur()
    navigate(row.to)
  }

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setActive((a) => Math.min(a + 1, rows.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)) }
    else if (e.key === 'Enter') { e.preventDefault(); go(rows[active]) }
    else if (e.key === 'Escape') { e.preventDefault(); setOpen(false); inputRef.current?.blur() }
  }

  const firstPatientIdx = navRows.length

  return (
    <div ref={wrapRef} className={styles.searchWrap}>
      <div className={styles.searchBox} onClick={() => inputRef.current?.focus()}>
        <Search size={14} strokeWidth={1.75} className={styles.searchIcon} />
        <input
          id="hasta-search"
          ref={inputRef}
          type="text"
          value={query}
          onChange={(e) => { setQuery(e.target.value); setActive(0); setOpen(true) }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKeyDown}
          placeholder="Search pages and patients…"
          className={styles.searchInput}
          autoComplete="off"
          aria-label="Search"
        />
        <kbd className={styles.searchKbd}>⌘K</kbd>
      </div>

      {open && (
        <div className={styles.searchDropdown}>
          {rows.length === 0 && (
            <p className="px-4 py-5 text-center text-sm text-muted-foreground">
              {q ? 'No matches.' : 'Type to search pages and patients.'}
            </p>
          )}

          {navRows.length > 0 && (
            <div className="px-3 pb-1 pt-2 text-[11px] font-medium uppercase tracking-wide text-gray-400">Pages</div>
          )}
          {navRows.map((row, i) => (
            <Item key={row.key} row={row} activeRow={i === active}
                  onHover={() => setActive(i)} onClick={() => go(row)} />
          ))}

          {(patientRows.length > 0 || (q.length >= 2 && patientsQuery.isFetching)) && (
            <div className="px-3 pb-1 pt-2 text-[11px] font-medium uppercase tracking-wide text-gray-400">Patients</div>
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
      )}
    </div>
  )
}

function Item({ row, activeRow, onHover, onClick }: {
  row: Row; activeRow: boolean; onHover: () => void; onClick: () => void
}) {
  return (
    <button
      type="button"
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
