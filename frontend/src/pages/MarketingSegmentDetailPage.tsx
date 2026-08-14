/**
 * MarketingSegmentDetailPage — S16.6.
 *
 * Visual rule editor with live "X patients match" count + sample
 * (10 patients matching the current rule set). Saving PATCHes the
 * segment; preview shows what the segment WOULD match if saved.
 */
import { ArrowLeft, Save } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'

import {
  usePreviewAdhocRules, useSegments,
  type SegmentRule,
} from '@/api/marketing'
import apiClient from '@/lib/axios'
import { SegmentRuleBuilder } from '@/components/marketing/SegmentRuleBuilder'
import { useCurrentUser } from '@/hooks/useCurrentUser'

export default function MarketingSegmentDetailPage() {
  const { id = '' } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { user } = useCurrentUser()
  const branchId = user?.branch_id ?? ''

  const { data: segments = [] } = useSegments(branchId)
  const seg = segments.find((s) => s.id === id)

  const [rules, setRules] = useState<SegmentRule[]>([])
  const [name, setName]   = useState('')
  const [saving, setSaving] = useState(false)

  // Initialise from server payload once
  useEffect(() => {
    if (seg) {
      setRules(seg.rules)
      setName(seg.name)
    }
  }, [seg?.id])

  // Sample/count for the CURRENT (possibly unsaved) rules — live count
  // sits inside the rule builder itself; the sample table here shows
  // who would match.
  const preview = usePreviewAdhocRules(branchId, rules, { enabled: !!branchId })

  if (!seg) return <div style={{ padding: 24 }}>Loading…</div>

  const dirty = JSON.stringify(rules) !== JSON.stringify(seg.rules) || name !== seg.name

  const handleSave = async () => {
    setSaving(true)
    try {
      await apiClient.patch(`/marketing/segments/${id}`, {
        name,
        rules,
      })
    } catch (err: any) {
      window.alert(`Save failed: ${err?.response?.data?.detail ?? err.message}`)
    } finally {
      setSaving(false)
    }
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
          justifyContent: 'space-between',
          alignItems:     'flex-start',
          gap:            12,
          marginBottom:   20,
          flexWrap:       'wrap',
        }}
      >
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          style={{
            fontSize:    22,
            fontWeight:  600,
            border:      'none',
            borderBottom: '1px dashed var(--color-border)',
            background:  'transparent',
            color:       'var(--ink-900)',
            fontFamily:  'inherit',
            padding:     '2px 0',
            minWidth:    280,
          }}
        />
        <button
          type="button"
          onClick={handleSave}
          disabled={!dirty || saving}
          style={{
            background:   'var(--color-primary)',
            color:        '#fff',
            border:       'none',
            borderRadius: 'var(--radius-md)',
            padding:      '8px 16px',
            fontSize:     13,
            fontWeight:   500,
            cursor:       (!dirty || saving) ? 'default' : 'pointer',
            opacity:      (!dirty || saving) ? 0.5 : 1,
            display:      'flex',
            alignItems:   'center',
            gap:          6,
            fontFamily:   'inherit',
          }}
        >
          <Save size={14} /> {saving ? 'Saving…' : 'Save'}
        </button>
      </div>

      <section
        style={{
          background:   '#fff',
          border:       '1px solid var(--color-border)',
          borderRadius: 'var(--radius-lg)',
          padding:      16,
          marginBottom: 16,
        }}
      >
        <SegmentRuleBuilder
          rules={rules}
          onChange={setRules}
          branchId={branchId}
        />
      </section>

      {/* Sample preview */}
      <section
        style={{
          background:   '#fff',
          border:       '1px solid var(--color-border)',
          borderRadius: 'var(--radius-lg)',
          padding:      16,
        }}
      >
        <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 10 }}>Sample (first 10)</div>
        {!preview.data && (
          <div style={{ fontSize: 12, color: 'var(--ink-500)' }}>Evaluating…</div>
        )}
        {preview.data && preview.data.sample.length === 0 && (
          <div style={{ fontSize: 12, color: 'var(--ink-500)' }}>
            No patients match these rules in this branch.
          </div>
        )}
        {preview.data?.sample.map((p) => (
          <div
            key={p.id}
            style={{
              display:        'flex',
              justifyContent: 'space-between',
              fontSize:       12.5,
              padding:        '6px 0',
              borderBottom:   '1px solid var(--linen-100)',
            }}
          >
            <span>{p.full_name}</span>
            <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--ink-500)' }}>
              {p.hac_code}
            </span>
          </div>
        ))}
      </section>
    </div>
  )
}
