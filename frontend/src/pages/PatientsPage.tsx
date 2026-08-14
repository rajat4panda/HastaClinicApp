/**
 * HASTA — Patients · Editorial Wellness
 *
 * Premium directory:
 *   • Editorial header with count + "Register" primary CTA
 *   • Filter chips (All / Active / Inactive) + search field with mono HAC hint
 *   • Table-like list with gradient avatars, Fraunces patient names, mono HAC
 *   • Consent pill (signed / pending) in monsoon / gold
 *   • Status pill (active / inactive) in monsoon / linen
 *   • Hover row lifts softly on linen-50
 *
 * Data wiring unchanged: usePatients({ page, page_size: 20, search, is_active })
 */
import { format } from 'date-fns'
import {
  ChevronLeft, ChevronRight, Search, UserCheck, UserPlus, UserX,
} from 'lucide-react'
import { useCallback, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { usePatients, type PatientSummary } from '@/api/patients'
import { PatientRegistrationDrawer } from '@/components/patients/PatientRegistrationDrawer'
import { useDebounce } from '@/hooks/useDebounce'
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { cn } from '@/lib/utils'

const WRITE_ROLES = ['SUPER_ADMIN', 'BRANCH_MGR', 'FRONT_DESK']

type StatusFilter = 'all' | 'active' | 'inactive'

// ── Gradient avatars — deterministic warm tint per patient id ────────────────
function avatarGradient(id: string): string {
  const gradients = [
    'linear-gradient(135deg, var(--mon-500), var(--mon-700))',
    'linear-gradient(135deg, var(--gold-400), var(--gold-600))',
    'linear-gradient(135deg, var(--kumkum-400), var(--kumkum-600))',
    'linear-gradient(135deg, var(--mon-400), var(--mon-600))',
    'linear-gradient(135deg, var(--gold-500), var(--kumkum-500))',
    'linear-gradient(135deg, #3D5F7A, var(--mon-700))',
  ]
  let h = 0
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) | 0
  return gradients[Math.abs(h) % gradients.length]
}

function initials(name: string): string {
  return name.split(' ').filter(Boolean).slice(0, 2).map(w => w[0]!.toUpperCase()).join('')
}

function age(dob: string | null): number | null {
  if (!dob) return null
  const birth = new Date(dob)
  const now = new Date()
  let a = now.getFullYear() - birth.getFullYear()
  const m = now.getMonth() - birth.getMonth()
  if (m < 0 || (m === 0 && now.getDate() < birth.getDate())) a--
  return a >= 0 ? a : null
}

const GENDER_LABEL: Record<string, string> = {
  MALE: 'Male',
  FEMALE: 'Female',
  OTHER: 'Other',
  PREFER_NOT_TO_SAY: '—',
}

// ═══════════════════════════════════════════════════════════════════════════
//  Page
// ═══════════════════════════════════════════════════════════════════════════

export default function PatientsPage() {
  const navigate = useNavigate()
  const { user } = useCurrentUser()
  const canRegister = WRITE_ROLES.includes(user?.role ?? '')

  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('active')
  const [page, setPage] = useState(1)
  const [drawerOpen, setDrawerOpen] = useState(false)

  const debouncedSearch = useDebounce(search, 400)

  const isActiveParam =
    statusFilter === 'all' ? undefined : statusFilter === 'active' ? true : false

  const { data, isFetching, isError } = usePatients({
    page,
    page_size: 20,
    search:    debouncedSearch || undefined,
    is_active: isActiveParam,
  })

  const handleSearchChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      setSearch(e.target.value)
      setPage(1)
    }, [],
  )

  const handleStatusChange = useCallback((s: StatusFilter) => {
    setStatusFilter(s)
    setPage(1)
  }, [])

  const countLine = useMemo(() => {
    if (!data) return '—'
    const n = data.total.toLocaleString('en-IN')
    const noun = data.total === 1 ? 'patient' : 'patients'
    const status = statusFilter === 'all' ? '' : ` · ${statusFilter}`
    return `${n} ${noun}${status}`
  }, [data, statusFilter])

  return (
    <div
      className="page-fade flex flex-col h-full"
      style={{ background: 'var(--linen-50)' }}
    >
      <div className="px-8 pt-8 pb-4 max-w-[1400px] mx-auto w-full">
        {/* ── Header ────────────────────────────────────────────────────── */}
        <div className="flex items-end justify-between flex-wrap gap-4">
          <div>
            <h1
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '32px',
                fontWeight: 400,
                color: 'var(--ink-900)',
                letterSpacing: '-0.02em',
                lineHeight: 1.1,
              }}
            >
              Patients
            </h1>
            <p
              className="mt-1.5"
              style={{ fontSize: '13px', color: 'var(--ink-500)' }}
            >
              {countLine}
            </p>
          </div>
          {canRegister && (
            <button
              onClick={() => setDrawerOpen(true)}
              className="inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98]"
              style={{
                background: 'var(--mon-800)',
                color: 'var(--linen-50)',
                boxShadow: '0 1px 2px rgba(11,24,17,0.3), 0 0 0 1px rgba(0,0,0,0.04)',
                letterSpacing: '-0.005em',
              }}
            >
              <UserPlus size={15} />
              Register patient
            </button>
          )}
        </div>

        {/* ── Filters row ──────────────────────────────────────────────── */}
        <div className="mt-6 flex items-center gap-3 flex-wrap">
          <StatusChips value={statusFilter} onChange={handleStatusChange} />
          <div className="flex-1 min-w-[280px] max-w-[440px] relative">
            <Search
              size={15}
              className="absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none"
              style={{ color: 'var(--ink-400)' }}
            />
            <input
              type="text"
              placeholder="Search name, phone or HAC code…"
              value={search}
              onChange={handleSearchChange}
              className="w-full rounded-full pl-10 pr-4 py-2.5 text-[13px] transition-shadow duration-considered"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
                color: 'var(--ink-900)',
                letterSpacing: '-0.005em',
                boxShadow: 'var(--shadow-xs)',
              }}
              onFocus={(e) => {
                e.currentTarget.style.borderColor = 'var(--mon-500)'
                e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
              }}
              onBlur={(e) => {
                e.currentTarget.style.borderColor = 'var(--linen-300)'
                e.currentTarget.style.boxShadow = 'var(--shadow-xs)'
              }}
            />
          </div>
          {isFetching && data && (
            <span
              style={{ fontSize: '11px', color: 'var(--ink-400)' }}
            >
              Refreshing…
            </span>
          )}
        </div>
      </div>

      {/* ── List body ───────────────────────────────────────────────────── */}
      <div className="flex-1 overflow-y-auto px-8 pb-8">
        <div className="max-w-[1400px] mx-auto">
          <div
            className="rounded-2xl overflow-hidden"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              boxShadow: 'var(--shadow-sm)',
            }}
          >
            <ListHeader />

            {isFetching && !data && (
              <div className="flex items-center justify-center py-16" style={{ color: 'var(--ink-400)', fontSize: '13px' }}>
                Loading patients…
              </div>
            )}

            {isError && (
              <div className="flex items-center justify-center py-16" style={{ color: 'var(--kumkum-600)', fontSize: '13px' }}>
                Failed to load patients. Please try again.
              </div>
            )}

            {data?.items.length === 0 && (
              <EmptyState search={debouncedSearch} onRegister={canRegister ? () => setDrawerOpen(true) : undefined} />
            )}

            {data?.items.map(p => (
              <PatientRow
                key={p.id}
                patient={p}
                onClick={() => navigate(`/patients/${p.id}`)}
              />
            ))}
          </div>

          {/* ── Pagination ────────────────────────────────────────────── */}
          {data && data.pages > 1 && (
            <div className="mt-4 flex items-center justify-between">
              <span style={{ fontSize: '12px', color: 'var(--ink-500)' }}>
                Page <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--ink-800)' }}>
                  {data.page}
                </span> of <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--ink-800)' }}>
                  {data.pages}
                </span>
                {' · '}
                showing {((data.page - 1) * data.page_size) + 1}–{Math.min(data.page * data.page_size, data.total)}
              </span>
              <div className="flex gap-1.5">
                <PagerButton
                  onClick={() => setPage(p => Math.max(1, p - 1))}
                  disabled={page === 1 || isFetching}
                  icon={<ChevronLeft size={14} />}
                />
                <PagerButton
                  onClick={() => setPage(p => Math.min(data.pages, p + 1))}
                  disabled={page === data.pages || isFetching}
                  icon={<ChevronRight size={14} />}
                />
              </div>
            </div>
          )}
        </div>
      </div>

      <PatientRegistrationDrawer
        open={drawerOpen}
        onOpenChange={setDrawerOpen}
        onSuccess={() => setDrawerOpen(false)}
      />
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Status chips
// ═══════════════════════════════════════════════════════════════════════════

function StatusChips({
  value, onChange,
}: {
  value: StatusFilter
  onChange: (v: StatusFilter) => void
}) {
  const items: { key: StatusFilter; label: string }[] = [
    { key: 'active',   label: 'Active' },
    { key: 'inactive', label: 'Inactive' },
    { key: 'all',      label: 'All' },
  ]
  return (
    <div
      className="inline-flex items-center rounded-full p-1"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-xs)',
      }}
    >
      {items.map(it => {
        const active = value === it.key
        return (
          <button
            key={it.key}
            onClick={() => onChange(it.key)}
            className="px-3.5 py-1.5 rounded-full transition-all duration-considered ease-considered"
            style={{
              fontSize: '12.5px',
              fontWeight: active ? 500 : 450,
              color: active ? 'var(--linen-50)' : 'var(--ink-500)',
              background: active ? 'var(--ink-900)' : 'transparent',
              letterSpacing: '-0.005em',
            }}
          >
            {it.label}
          </button>
        )
      })}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  List header & row
// ═══════════════════════════════════════════════════════════════════════════

const COL_WIDTHS = 'grid-cols-[minmax(220px,1.4fr)_minmax(110px,0.9fr)_minmax(140px,1fr)_minmax(100px,0.8fr)_minmax(100px,0.8fr)_minmax(90px,0.6fr)]'

function ListHeader() {
  const cells = ['Patient', 'HAC Code', 'Contact', 'Gender', 'Consent', 'Status']
  return (
    <div
      className={cn('hidden md:grid items-center px-5 py-3', COL_WIDTHS)}
      style={{
        borderBottom: '1px solid var(--linen-300)',
        background: 'var(--linen-50)',
      }}
    >
      {cells.map(c => (
        <div
          key={c}
          style={{
            fontSize: '10px',
            fontWeight: 600,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: 'var(--ink-400)',
            fontFamily: 'var(--font-mono)',
          }}
        >
          {c}
        </div>
      ))}
    </div>
  )
}

function PatientRow({
  patient, onClick,
}: {
  patient: PatientSummary
  onClick: () => void
}) {
  const patientAge = age(patient.dob)
  const genderLbl = patient.gender ? GENDER_LABEL[patient.gender] ?? patient.gender : '—'

  return (
    <button
      onClick={onClick}
      className={cn(
        'w-full text-left px-5 py-3.5 transition-all duration-decisive',
        'md:grid items-center', COL_WIDTHS,
      )}
      style={{
        borderBottom: '1px solid var(--linen-200)',
        background: 'transparent',
        opacity: patient.is_active ? 1 : 0.5,
      }}
      onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-50)' }}
      onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
    >
      {/* Patient — avatar + name + dob meta */}
      <div className="flex items-center gap-3 min-w-0">
        <div
          className="w-10 h-10 rounded-full flex items-center justify-center shrink-0 text-[12px] font-semibold"
          style={{
            background: avatarGradient(patient.id),
            color: 'var(--linen-50)',
            letterSpacing: '0.02em',
            boxShadow: '0 1px 2px rgba(11,24,17,0.2)',
          }}
        >
          {initials(patient.full_name)}
        </div>
        <div className="min-w-0">
          <p
            className="truncate"
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '16px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.01em',
              lineHeight: 1.2,
            }}
          >
            {patient.full_name}
          </p>
          <p
            className="mt-0.5 truncate"
            style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}
          >
            {patient.dob ? format(new Date(patient.dob), 'd MMM yyyy') : '—'}
            {patientAge !== null && ` · ${patientAge} yrs`}
          </p>
        </div>
      </div>

      {/* HAC */}
      <div
        style={{
          fontFamily: 'var(--font-mono)',
          fontSize: '11.5px',
          fontWeight: 500,
          color: 'var(--mon-700)',
          letterSpacing: '0.02em',
        }}
      >
        {patient.hac_code}
      </div>

      {/* Contact — phone + email */}
      <div className="min-w-0">
        <p
          className="truncate"
          style={{ fontSize: '13px', color: 'var(--ink-800)', letterSpacing: '-0.005em' }}
        >
          {patient.phone}
        </p>
        <p
          className="mt-0.5 truncate"
          style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}
        >
          {patient.email ?? '—'}
        </p>
      </div>

      {/* Gender */}
      <div style={{ fontSize: '13px', color: 'var(--ink-700)' }}>{genderLbl}</div>

      {/* Consent pill */}
      <div>
        {patient.consent_signed_at ? (
          <span
            className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full"
            style={{
              background: 'var(--mon-100)',
              color: 'var(--mon-800)',
              fontSize: '11px',
              fontWeight: 500,
              letterSpacing: '-0.005em',
            }}
          >
            <UserCheck size={11} />
            Signed
          </span>
        ) : (
          <span
            className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full"
            style={{
              background: 'var(--gold-100)',
              color: 'var(--gold-800)',
              fontSize: '11px',
              fontWeight: 500,
              letterSpacing: '-0.005em',
            }}
          >
            <UserX size={11} />
            Pending
          </span>
        )}
      </div>

      {/* Status pill */}
      <div>
        <span
          className="inline-flex items-center px-2 py-0.5 rounded-full"
          style={{
            background: patient.is_active ? 'var(--mon-100)' : 'var(--linen-200)',
            color:      patient.is_active ? 'var(--mon-800)' : 'var(--ink-500)',
            fontSize: '11px',
            fontWeight: 500,
            letterSpacing: '0.02em',
            textTransform: 'uppercase',
          }}
        >
          {patient.is_active ? 'Active' : 'Inactive'}
        </span>
      </div>
    </button>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Empty state & pager
// ═══════════════════════════════════════════════════════════════════════════

function EmptyState({ search, onRegister }: { search?: string; onRegister?: () => void }) {
  return (
    <div className="flex flex-col items-center justify-center py-16 px-6 text-center">
      <div
        className="w-14 h-14 rounded-full flex items-center justify-center mb-4"
        style={{ background: 'var(--linen-200)', color: 'var(--ink-400)' }}
      >
        <UserPlus size={22} />
      </div>
      <p
        style={{
          fontFamily: 'var(--font-display)',
          fontSize: '18px',
          color: 'var(--ink-800)',
          letterSpacing: '-0.01em',
        }}
      >
        {search ? 'No patients match that search' : 'No patients yet'}
      </p>
      <p
        className="mt-1.5 max-w-sm"
        style={{ fontSize: '13px', color: 'var(--ink-500)', lineHeight: 1.5 }}
      >
        {search
          ? <>Try searching by phone number or the full HAC code.</>
          : <>Register the first patient to start building the clinic directory.</>}
      </p>
      {!search && onRegister && (
        <button
          onClick={onRegister}
          className="mt-5 inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] font-medium"
          style={{
            background: 'var(--mon-700)',
            color: 'var(--linen-50)',
            boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
          }}
        >
          <UserPlus size={13} />
          Register patient
        </button>
      )}
    </div>
  )
}

function PagerButton({
  onClick, disabled, icon,
}: {
  onClick: () => void
  disabled: boolean
  icon: React.ReactNode
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="w-8 h-8 rounded-full flex items-center justify-center transition-colors duration-decisive disabled:opacity-40 disabled:cursor-not-allowed"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        color: 'var(--ink-700)',
        boxShadow: 'var(--shadow-xs)',
      }}
      onMouseEnter={(e) => { if (!disabled) e.currentTarget.style.background = 'var(--linen-100)' }}
      onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
    >
      {icon}
    </button>
  )
}
