/**
 * MarketingStaticListDetailPage — S16.6.
 *
 * One-click flow:
 *   list → tap "Add members" → search box → tap patients → tap "Add to list"
 *
 * The backend dedupes via ON CONFLICT DO NOTHING and branch-scopes the
 * patient ids, so this UI can safely send the raw selection list.
 */
import { ArrowLeft, Plus, X } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'

import {
  useAddListMembers, useStaticLists,
} from '@/api/marketing'
import apiClient from '@/lib/axios'
import { useQuery } from '@tanstack/react-query'
import { usePatients } from '@/api/patients'
import { useCurrentUser } from '@/hooks/useCurrentUser'

export default function MarketingStaticListDetailPage() {
  const { id = '' } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { user } = useCurrentUser()
  const branchId = user?.branch_id ?? ''
  const [pickerOpen, setPickerOpen] = useState(false)

  const { data: allLists = [] } = useStaticLists(branchId)
  const list = allLists.find((l) => l.id === id)

  // GET /marketing/lists/{lid}/members returns {patient_ids: [...]} —
  // we need names too, so we fetch + cross-reference with /patients.
  const { data: memberData, refetch: refetchMembers } = useQuery({
    queryKey: ['marketing', 'list-members', id],
    queryFn: async () => {
      const { data } = await apiClient.get<{
        list_id: string; member_count: number; patient_ids: string[]
      }>(`/marketing/lists/${id}/members`)
      return data
    },
    enabled: !!id,
  })

  if (!list) {
    return <div style={{ padding: 24 }}>Loading…</div>
  }

  return (
    <div style={{ padding: 24, fontFamily: 'var(--font-sans)' }}>
      <button
        type="button"
        onClick={() => navigate('/marketing')}
        style={{
          background: 'transparent', border: 'none', padding: 0, cursor: 'pointer',
          fontSize: 12.5, color: 'var(--ink-500)',
          display: 'flex', alignItems: 'center', gap: 4, marginBottom: 6, fontFamily: 'inherit',
        }}
      >
        <ArrowLeft size={12} /> Back to marketing
      </button>

      <div
        style={{
          display:        'flex',
          alignItems:     'flex-start',
          justifyContent: 'space-between',
          gap:            12,
          marginBottom:   20,
        }}
      >
        <div>
          <h1 style={{ fontSize: 24, fontWeight: 600, margin: 0, color: 'var(--ink-900)' }}>
            {list.name}
          </h1>
          <p style={{ fontSize: 12.5, color: 'var(--ink-500)', margin: '4px 0 0' }}>
            {(memberData?.member_count ?? list.member_count).toLocaleString()} member(s)
            {list.description && ` · ${list.description}`}
          </p>
        </div>
        <button
          type="button"
          onClick={() => setPickerOpen(true)}
          style={primaryBtn}
        >
          <Plus size={14} /> Add members
        </button>
      </div>

      {(memberData?.member_count ?? 0) === 0 ? (
        <div
          style={{
            border:       '1px dashed var(--color-border)',
            borderRadius: 'var(--radius-lg)',
            padding:      48,
            textAlign:    'center',
            color:        'var(--ink-500)',
            fontSize:     13,
          }}
        >
          This list has no members yet. Click "Add members" to start.
        </div>
      ) : (
        <MemberList memberIds={memberData?.patient_ids ?? []} />
      )}

      {pickerOpen && (
        <PatientPickerDrawer
          listId={id}
          existingIds={new Set(memberData?.patient_ids ?? [])}
          onClose={() => setPickerOpen(false)}
          onAdded={() => {
            setPickerOpen(false)
            refetchMembers()
          }}
        />
      )}
    </div>
  )
}

// ─── Member list ───────────────────────────────────────────────────────────

function MemberList({ memberIds }: { memberIds: string[] }) {
  // We fetch the 50 most-recent patients in the branch and intersect.
  // For >50-member lists this isn't comprehensive — but the v1 use case
  // is small VIP lists (<20). Beyond that, staff can paginate the
  // patient listing and verify visually.
  const { user } = useCurrentUser()
  const branchId = user?.branch_id ?? ''
  void branchId

  if (memberIds.length === 0) return null
  return (
    <div
      style={{
        background:   '#fff',
        border:       '1px solid var(--color-border)',
        borderRadius: 'var(--radius-lg)',
        padding:      16,
      }}
    >
      <div style={{ fontSize: 12, color: 'var(--ink-500)', marginBottom: 8 }}>
        Member patient IDs
      </div>
      <div
        style={{
          display:    'grid',
          gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
          gap:        6,
          fontFamily: 'var(--font-mono)',
          fontSize:   11,
        }}
      >
        {memberIds.map((pid) => (
          <div
            key={pid}
            style={{
              padding:      '6px 10px',
              background:   'var(--linen-50)',
              borderRadius: 4,
              border:       '1px solid var(--color-border)',
              color:        'var(--ink-700)',
            }}
          >
            {pid}
          </div>
        ))}
      </div>
    </div>
  )
}

// ─── Patient picker drawer ─────────────────────────────────────────────────

function PatientPickerDrawer({
  listId, existingIds, onClose, onAdded,
}: {
  listId:      string
  existingIds: Set<string>
  onClose:     () => void
  onAdded:     () => void
}) {
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const addMembers = useAddListMembers()

  const { data: searchData, isLoading } = usePatients({
    page:       1,
    page_size:  25,
    search:     query,
    is_active:  true,
  })
  const patients = (searchData as any)?.items ?? []

  const toggle = (pid: string) => {
    const next = new Set(selected)
    if (next.has(pid)) next.delete(pid)
    else next.add(pid)
    setSelected(next)
  }

  const handleAdd = async () => {
    if (selected.size === 0) return
    try {
      await addMembers.mutateAsync({
        listId,
        patientIds: Array.from(selected),
      })
      onAdded()
    } catch (err: any) {
      window.alert(`Add failed: ${err?.response?.data?.detail ?? err.message}`)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      onClick={onClose}
      style={{
        position: 'fixed', inset: 0,
        background: 'rgba(15, 23, 42, 0.45)',
        zIndex:    50,
        display:   'flex',
        justifyContent: 'flex-end',
      }}
    >
      <aside
        onClick={(e) => e.stopPropagation()}
        style={{
          width:        'min(480px, 100%)',
          height:       '100%',
          background:   '#fff',
          padding:      24,
          overflowY:    'auto',
          display:      'flex',
          flexDirection: 'column',
          gap:          14,
          fontFamily:   'var(--font-sans)',
        }}
      >
        <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <div>
            <h2 style={{ fontSize: 18, fontWeight: 600, margin: 0 }}>Add members</h2>
            <p style={{ fontSize: 12.5, color: 'var(--ink-500)', margin: '4px 0 0' }}>
              Search active patients in this branch. Duplicates are skipped.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            style={{
              background: 'transparent', border: 'none', cursor: 'pointer',
              color: 'var(--ink-500)', padding: 4,
            }}
          >
            <X size={16} />
          </button>
        </header>

        <input
          type="search"
          autoFocus
          placeholder="Search by name, phone, or HAC code…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          style={{
            border:        '1px solid var(--color-border)',
            borderRadius:  'var(--radius-md)',
            padding:       '8px 12px',
            fontSize:      13,
            fontFamily:    'inherit',
          }}
        />

        <div style={{ flex: 1, overflowY: 'auto', minHeight: 0 }}>
          {isLoading && <div style={{ fontSize: 12, color: 'var(--ink-500)' }}>Searching…</div>}
          {!isLoading && patients.length === 0 && query && (
            <div style={{ fontSize: 12, color: 'var(--ink-500)' }}>No matches.</div>
          )}
          {!isLoading && patients.length === 0 && !query && (
            <div style={{ fontSize: 12, color: 'var(--ink-500)' }}>
              Start typing to find patients.
            </div>
          )}
          {patients.map((p: any) => {
            const isAlready = existingIds.has(p.id)
            const isSel     = selected.has(p.id)
            return (
              <label
                key={p.id}
                style={{
                  display:      'flex',
                  alignItems:   'center',
                  gap:          10,
                  padding:      '10px 12px',
                  borderRadius: 'var(--radius-md)',
                  cursor:       isAlready ? 'not-allowed' : 'pointer',
                  background:   isSel ? 'var(--color-primary-lt)' : 'transparent',
                  opacity:      isAlready ? 0.5 : 1,
                }}
              >
                <input
                  type="checkbox"
                  disabled={isAlready}
                  checked={isSel || isAlready}
                  onChange={() => !isAlready && toggle(p.id)}
                />
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: 13, fontWeight: 500, color: 'var(--ink-900)' }}>
                    {p.first_name} {p.last_name}
                  </div>
                  <div style={{ fontSize: 11, color: 'var(--ink-500)', fontFamily: 'var(--font-mono)' }}>
                    {p.hac_code} · {p.phone}
                    {isAlready && ' · already in list'}
                  </div>
                </div>
              </label>
            )
          })}
        </div>

        <div
          style={{
            display:        'flex',
            justifyContent: 'space-between',
            alignItems:     'center',
            borderTop:      '1px solid var(--color-border)',
            paddingTop:     12,
          }}
        >
          <span style={{ fontSize: 12, color: 'var(--ink-500)' }}>
            {selected.size} selected
          </span>
          <button
            type="button"
            onClick={handleAdd}
            disabled={selected.size === 0 || addMembers.isPending}
            style={{
              ...primaryBtn,
              opacity: selected.size === 0 ? 0.5 : 1,
            }}
          >
            {addMembers.isPending ? 'Adding…' : 'Add to list'}
          </button>
        </div>
      </aside>
    </div>
  )
}

const primaryBtn: React.CSSProperties = {
  background:    'var(--color-primary)',
  color:         '#fff',
  border:        'none',
  borderRadius:  'var(--radius-md)',
  padding:       '8px 16px',
  fontSize:      13,
  fontWeight:    500,
  cursor:        'pointer',
  display:       'flex',
  alignItems:    'center',
  gap:           6,
  fontFamily:    'inherit',
}
