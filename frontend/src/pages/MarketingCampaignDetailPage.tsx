/**
 * MarketingCampaignDetailPage — S16.5.
 *
 * One page covers both the campaign builder (Edit tab) and the
 * performance dashboard (Performance tab). For new campaigns the
 * builder is the default; for ACTIVE/PAUSED/ARCHIVED campaigns we
 * open on Performance because that's what staff actually look at.
 *
 * Build flow
 * ----------
 * The builder edits a draft in local state. "Save" PATCHes the
 * campaign; "Activate" / "Pause" / "Archive" hit the lifecycle
 * endpoints. The builder edits are intentionally NOT auto-saved —
 * a half-built drip is the kind of thing where an accidental
 * keystroke shouldn't go live.
 */
import { ArrowLeft, Pause, Play, Save, Send, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'

import {
  useCampaign, useCampaignLifecycle, useCampaignPerformance,
  useMarketingTemplates, useSegments, useStaticLists,
  useTestSend, useUpdateCampaign,
  type CampaignResponse, type CampaignStep, type TestSendRequest,
} from '@/api/marketing'
import { CampaignPerformanceDashboard } from '@/components/marketing/CampaignPerformanceDashboard'
import { CampaignStepBuilder } from '@/components/marketing/CampaignStepBuilder'
import { useCurrentUser } from '@/hooks/useCurrentUser'

type Tab = 'edit' | 'performance'

export default function MarketingCampaignDetailPage() {
  const { id = '' } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { user } = useCurrentUser()
  const branchId = user?.branch_id ?? ''

  const { data: campaign, isLoading } = useCampaign(id)
  const { data: templates = [] } = useMarketingTemplates()
  const { data: segments = [] } = useSegments(branchId)
  const { data: staticLists = [] } = useStaticLists(branchId)
  const update    = useUpdateCampaign()
  const lifecycle = useCampaignLifecycle()

  // Default tab: Performance for non-DRAFT campaigns, Edit otherwise.
  const [tab, setTab] = useState<Tab>('edit')
  const [testSendOpen, setTestSendOpen] = useState(false)
  useEffect(() => {
    if (campaign && campaign.status !== 'DRAFT') setTab('performance')
  }, [campaign?.id, campaign?.status])

  // Local draft of editable fields. Initialised from the loaded campaign
  // and synced when the campaign id changes (i.e. user navigates to a
  // different campaign without unmounting the page).
  const [draft, setDraft] = useState<Partial<CampaignResponse>>({})
  useEffect(() => {
    if (campaign) {
      setDraft({
        name:               campaign.name,
        description:        campaign.description,
        audience_kind:      campaign.audience_kind,
        audience_ref_id:    campaign.audience_ref_id,
        trigger_kind:       campaign.trigger_kind,
        trigger_config:     campaign.trigger_config,
        steps:              campaign.steps,
        max_per_day:        campaign.max_per_day,
        quiet_hours_start:  campaign.quiet_hours_start,
        quiet_hours_end:    campaign.quiet_hours_end,
        throttle_days:      campaign.throttle_days,
      })
    }
  }, [campaign?.id])

  const dirty = useMemo(() => {
    if (!campaign) return false
    // Cheap shallow check — re-serialise the local + server views and
    // compare. The draft only holds editable fields so they're
    // round-trippable.
    return JSON.stringify(draft) !== JSON.stringify({
      name:               campaign.name,
      description:        campaign.description,
      audience_kind:      campaign.audience_kind,
      audience_ref_id:    campaign.audience_ref_id,
      trigger_kind:       campaign.trigger_kind,
      trigger_config:     campaign.trigger_config,
      steps:              campaign.steps,
      max_per_day:        campaign.max_per_day,
      quiet_hours_start:  campaign.quiet_hours_start,
      quiet_hours_end:    campaign.quiet_hours_end,
      throttle_days:      campaign.throttle_days,
    })
  }, [draft, campaign])

  if (isLoading || !campaign) {
    return (
      <div style={{ padding: 24, color: 'var(--ink-500)', fontSize: 13 }}>
        Loading…
      </div>
    )
  }

  const updateDraft = (patch: Partial<CampaignResponse>) =>
    setDraft({ ...draft, ...patch })

  const handleSave = async () => {
    try {
      await update.mutateAsync({ campaignId: campaign.id, payload: draft })
    } catch (err: any) {
      window.alert(`Save failed: ${err?.response?.data?.detail ?? err.message}`)
    }
  }

  const handleLifecycle = async (action: 'activate' | 'pause' | 'archive') => {
    if (dirty) {
      const ok = window.confirm('You have unsaved changes. Discard them and continue?')
      if (!ok) return
    }
    try {
      await lifecycle.mutateAsync({ campaignId: campaign.id, action })
      if (action === 'archive') navigate('/marketing')
    } catch (err: any) {
      window.alert(`${action} failed: ${err?.response?.data?.detail ?? err.message}`)
    }
  }

  return (
    <div style={{ padding: 24, fontFamily: 'var(--font-sans)' }}>
      {/* Breadcrumb + name + actions */}
      <div
        style={{
          display:        'flex',
          alignItems:     'flex-start',
          justifyContent: 'space-between',
          marginBottom:   18,
          gap:            16,
          flexWrap:       'wrap',
        }}
      >
        <div>
          <button
            type="button"
            onClick={() => navigate('/marketing')}
            style={{
              background:    'transparent',
              border:        'none',
              padding:       0,
              cursor:        'pointer',
              fontSize:      12.5,
              color:         'var(--ink-500)',
              display:       'flex',
              alignItems:    'center',
              gap:           4,
              marginBottom:  6,
              fontFamily:    'inherit',
            }}
          >
            <ArrowLeft size={12} /> Back to campaigns
          </button>
          <h1
            style={{
              fontSize:      24,
              fontWeight:    600,
              letterSpacing: '-0.02em',
              color:         'var(--ink-900)',
              margin:        0,
            }}
          >
            {campaign.name}
          </h1>
          <div
            style={{
              fontSize:    12.5,
              color:       'var(--ink-500)',
              marginTop:   3,
              display:     'flex',
              alignItems:  'center',
              gap:         8,
            }}
          >
            <StatusBadge status={campaign.status} />
            {dirty && (
              <span style={{ color: '#a16207', fontWeight: 500 }}>· unsaved changes</span>
            )}
          </div>
        </div>

        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          {tab === 'edit' && (
            <button
              type="button"
              onClick={() => setTestSendOpen(true)}
              disabled={(draft.steps ?? []).length === 0}
              style={{
                ...subtleButtonStyle,
                opacity: (draft.steps ?? []).length === 0 ? 0.5 : 1,
              }}
            >
              <Send size={14} /> Send test
            </button>
          )}
          {tab === 'edit' && (
            <button
              type="button"
              onClick={handleSave}
              disabled={!dirty || update.isPending}
              style={{
                ...primaryButtonStyle,
                opacity: !dirty || update.isPending ? 0.5 : 1,
                cursor:  !dirty || update.isPending ? 'default' : 'pointer',
              }}
            >
              <Save size={14} />
              {update.isPending ? 'Saving…' : 'Save'}
            </button>
          )}
          {campaign.status === 'DRAFT' || campaign.status === 'PAUSED' ? (
            <button
              type="button"
              onClick={() => handleLifecycle('activate')}
              disabled={lifecycle.isPending}
              style={successButtonStyle}
            >
              <Play size={14} /> Activate
            </button>
          ) : null}
          {campaign.status === 'ACTIVE' && (
            <button
              type="button"
              onClick={() => handleLifecycle('pause')}
              disabled={lifecycle.isPending}
              style={subtleButtonStyle}
            >
              <Pause size={14} /> Pause
            </button>
          )}
          {campaign.status !== 'ARCHIVED' && (
            <button
              type="button"
              onClick={() => handleLifecycle('archive')}
              disabled={lifecycle.isPending}
              style={dangerButtonStyle}
            >
              <Trash2 size={14} /> Archive
            </button>
          )}
        </div>
      </div>

      {/* Tab nav */}
      <div
        role="tablist"
        style={{
          display:      'flex',
          gap:          4,
          borderBottom: '1px solid var(--color-border)',
          marginBottom: 20,
        }}
      >
        <TabButton active={tab === 'edit'} onClick={() => setTab('edit')}>
          Edit
        </TabButton>
        <TabButton active={tab === 'performance'} onClick={() => setTab('performance')}>
          Performance
        </TabButton>
      </div>

      {tab === 'edit' && (
        <EditTab
          draft={draft}
          campaign={campaign}
          updateDraft={updateDraft}
          segments={segments}
          staticLists={staticLists}
          templates={templates}
        />
      )}
      {tab === 'performance' && <PerformanceTab campaignId={campaign.id} />}

      {testSendOpen && (
        <TestSendDrawer
          campaignId={campaign.id}
          steps={draft.steps ?? campaign.steps}
          templates={templates}
          onClose={() => setTestSendOpen(false)}
        />
      )}
    </div>
  )
}

// ─── Edit tab ──────────────────────────────────────────────────────────────

function EditTab({
  draft, campaign, updateDraft, segments, staticLists, templates,
}: {
  draft:       Partial<CampaignResponse>
  campaign:    CampaignResponse
  updateDraft: (patch: Partial<CampaignResponse>) => void
  segments:    { id: string; name: string }[]
  staticLists: { id: string; name: string }[]
  templates:   { key: string; name: string; channels: string[] }[]
}) {
  const isLive = campaign.status === 'ACTIVE'

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 880 }}>
      {isLive && (
        <Banner tone="warning">
          This campaign is ACTIVE. Pause before making changes — edits to a live
          campaign apply to future sends only.
        </Banner>
      )}

      {/* Basics */}
      <Section title="Basics">
        <FieldRow label="Name">
          <input
            type="text"
            value={draft.name ?? ''}
            onChange={(e) => updateDraft({ name: e.target.value })}
            style={{ ...inputStyle, flex: 1, maxWidth: 480 }}
          />
        </FieldRow>
        <FieldRow label="Description">
          <textarea
            value={draft.description ?? ''}
            onChange={(e) => updateDraft({ description: e.target.value })}
            rows={2}
            style={{ ...inputStyle, flex: 1, maxWidth: 480, fontFamily: 'inherit' }}
          />
        </FieldRow>
      </Section>

      {/* Audience */}
      <Section title="Audience">
        <FieldRow label="Type">
          <select
            value={draft.audience_kind ?? 'TRIGGER_ONLY'}
            onChange={(e) => {
              const kind = e.target.value as CampaignResponse['audience_kind']
              updateDraft({
                audience_kind:   kind,
                audience_ref_id: kind === 'TRIGGER_ONLY' ? null : draft.audience_ref_id ?? null,
              })
            }}
            style={selectStyle}
          >
            <option value="TRIGGER_ONLY">Trigger-only (event-driven)</option>
            <option value="SEGMENT">Segment</option>
            <option value="STATIC_LIST">Static list</option>
          </select>
        </FieldRow>
        {draft.audience_kind === 'SEGMENT' && (
          <FieldRow label="Segment">
            <select
              value={draft.audience_ref_id ?? ''}
              onChange={(e) => updateDraft({ audience_ref_id: e.target.value || null })}
              style={selectStyle}
            >
              <option value="">— Pick a segment —</option>
              {segments.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </FieldRow>
        )}
        {draft.audience_kind === 'STATIC_LIST' && (
          <FieldRow label="List">
            <select
              value={draft.audience_ref_id ?? ''}
              onChange={(e) => updateDraft({ audience_ref_id: e.target.value || null })}
              style={selectStyle}
            >
              <option value="">— Pick a list —</option>
              {staticLists.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select>
          </FieldRow>
        )}
      </Section>

      {/* Trigger */}
      <Section title="Trigger">
        <FieldRow label="Kind">
          <select
            value={draft.trigger_kind ?? 'EVENT'}
            onChange={(e) =>
              updateDraft({ trigger_kind: e.target.value as CampaignResponse['trigger_kind'] })
            }
            style={selectStyle}
          >
            <option value="EVENT">Event-driven (real-time)</option>
            <option value="CRON">Scheduled (daily sweep)</option>
            <option value="MANUAL">Manual broadcast</option>
          </select>
        </FieldRow>
        {draft.trigger_kind === 'EVENT' && (
          <FieldRow label="Event name">
            <select
              value={(draft.trigger_config as { event_name?: string })?.event_name ?? ''}
              onChange={(e) =>
                updateDraft({
                  trigger_config: {
                    ...(draft.trigger_config ?? {}),
                    event_name: e.target.value,
                  },
                })
              }
              style={selectStyle}
            >
              <option value="">— Pick an event —</option>
              <option value="lead.score_bucket_crossed">Lead score crossed bucket</option>
              <option value="package.80_used">Package 80% used</option>
              <option value="recommendation.generated">Recommendation generated</option>
            </select>
          </FieldRow>
        )}
        {draft.trigger_kind === 'CRON' && (
          <FieldRow label="Schedule kind">
            <select
              value={(draft.trigger_config as { cron_kind?: string })?.cron_kind ?? ''}
              onChange={(e) =>
                updateDraft({
                  trigger_config: {
                    ...(draft.trigger_config ?? {}),
                    cron_kind: e.target.value,
                  },
                })
              }
              style={selectStyle}
            >
              <option value="">— Pick —</option>
              <option value="birthday">Birthday sweep</option>
              <option value="segment_refresh">Segment refresh (daily 06:00 IST)</option>
            </select>
          </FieldRow>
        )}
      </Section>

      {/* Steps */}
      <Section title="Drip steps">
        <CampaignStepBuilder
          steps={draft.steps ?? []}
          templates={templates as any}
          onChange={(steps: CampaignStep[]) => updateDraft({ steps })}
        />
      </Section>

      {/* Sending policy */}
      <Section title="Sending policy">
        <FieldRow label="Max sends per day">
          <input
            type="number"
            min={1}
            max={10000}
            value={draft.max_per_day ?? 500}
            onChange={(e) => updateDraft({ max_per_day: Number(e.target.value) })}
            style={{ ...inputStyle, width: 100 }}
          />
        </FieldRow>
        <FieldRow label="Quiet hours (IST)">
          <input
            type="number"
            min={0}
            max={23}
            value={draft.quiet_hours_start ?? 9}
            onChange={(e) => updateDraft({ quiet_hours_start: Number(e.target.value) })}
            style={{ ...inputStyle, width: 70 }}
          />
          <span style={{ margin: '0 6px', color: 'var(--ink-500)' }}>to</span>
          <input
            type="number"
            min={1}
            max={24}
            value={draft.quiet_hours_end ?? 21}
            onChange={(e) => updateDraft({ quiet_hours_end: Number(e.target.value) })}
            style={{ ...inputStyle, width: 70 }}
          />
          <span style={{ marginLeft: 6, fontSize: 12, color: 'var(--ink-500)' }}>
            (sends only between these hours)
          </span>
        </FieldRow>
        <FieldRow label="Throttle (days)">
          <input
            type="number"
            min={0}
            max={365}
            value={draft.throttle_days ?? 14}
            onChange={(e) => updateDraft({ throttle_days: Number(e.target.value) })}
            style={{ ...inputStyle, width: 100 }}
          />
          <span style={{ marginLeft: 6, fontSize: 12, color: 'var(--ink-500)' }}>
            Don't re-send the same template to a patient within this window
          </span>
        </FieldRow>
      </Section>
    </div>
  )
}

// ─── Performance tab ───────────────────────────────────────────────────────

function PerformanceTab({ campaignId }: { campaignId: string }) {
  const { data, isLoading, error } = useCampaignPerformance(campaignId)

  if (isLoading || !data) {
    return <div style={{ color: 'var(--ink-500)', fontSize: 13 }}>Loading performance…</div>
  }
  if (error) {
    return <div style={{ color: 'var(--color-red)', fontSize: 13 }}>Failed to load performance.</div>
  }

  return <CampaignPerformanceDashboard data={data} />
}

// ─── Shared primitives ─────────────────────────────────────────────────────

function StatusBadge({ status }: { status: CampaignResponse['status'] }) {
  const colors: Record<CampaignResponse['status'], { bg: string; fg: string }> = {
    DRAFT:    { bg: 'var(--linen-100)',    fg: 'var(--ink-700)' },
    ACTIVE:   { bg: '#dcfce7',             fg: '#15803d' },
    PAUSED:   { bg: '#fef3c7',             fg: '#a16207' },
    ARCHIVED: { bg: 'var(--color-border)', fg: 'var(--ink-500)' },
  }
  const c = colors[status]
  return (
    <span
      style={{
        fontSize:     11,
        fontWeight:   600,
        background:   c.bg,
        color:        c.fg,
        padding:      '2px 8px',
        borderRadius: 4,
        textTransform: 'uppercase',
        letterSpacing: '0.04em',
      }}
    >
      {status}
    </span>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section
      style={{
        background:   '#fff',
        border:       '1px solid var(--color-border)',
        borderRadius: 'var(--radius-lg)',
        boxShadow:    'var(--shadow-card)',
        overflow:     'hidden',
      }}
    >
      <header
        style={{
          padding:      '10px 16px',
          background:   'var(--linen-50)',
          borderBottom: '1px solid var(--color-border)',
          fontSize:     13,
          fontWeight:   600,
          color:        'var(--ink-900)',
        }}
      >
        {title}
      </header>
      <div style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 12 }}>
        {children}
      </div>
    </section>
  )
}

function FieldRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div
      style={{
        display:    'flex',
        gap:        12,
        alignItems: 'center',
        flexWrap:   'wrap',
      }}
    >
      <label
        style={{
          flex:       '0 0 180px',
          fontSize:   13,
          fontWeight: 500,
          color:      'var(--ink-700)',
        }}
      >
        {label}
      </label>
      <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', flex: 1 }}>
        {children}
      </div>
    </div>
  )
}

function Banner({
  tone: _tone, children,
}: { tone: 'warning'; children: React.ReactNode }) {
  const bg = '#fef3c7'
  const fg = '#a16207'
  return (
    <div
      style={{
        background:   bg,
        color:        fg,
        padding:      '10px 14px',
        borderRadius: 'var(--radius-md)',
        fontSize:     12.5,
        lineHeight:   1.5,
      }}
    >
      {children}
    </div>
  )
}

function TabButton({
  active, onClick, children,
}: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      style={{
        background:    'transparent',
        border:        'none',
        borderBottom:  active ? '2px solid var(--color-primary)' : '2px solid transparent',
        marginBottom:  -1,
        padding:       '10px 16px',
        fontSize:      14,
        fontWeight:    active ? 600 : 500,
        color:         active ? 'var(--color-primary-dk)' : 'var(--ink-700)',
        cursor:        'pointer',
        fontFamily:    'inherit',
      }}
    >
      {children}
    </button>
  )
}

const inputStyle: React.CSSProperties = {
  border:        '1px solid var(--color-border)',
  borderRadius:  'var(--radius-md)',
  padding:       '7px 10px',
  fontSize:      13,
  background:    '#fff',
  fontFamily:    'var(--font-sans)',
}

const selectStyle: React.CSSProperties = { ...inputStyle, paddingRight: 20 }

const primaryButtonStyle: React.CSSProperties = {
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

const successButtonStyle: React.CSSProperties = {
  ...primaryButtonStyle,
  background: '#15803d',
}

const subtleButtonStyle: React.CSSProperties = {
  background:    'transparent',
  color:         'var(--ink-700)',
  border:        '1px solid var(--color-border)',
  borderRadius:  'var(--radius-md)',
  padding:       '8px 14px',
  fontSize:      13,
  fontWeight:    500,
  cursor:        'pointer',
  display:       'flex',
  alignItems:    'center',
  gap:           6,
  fontFamily:    'inherit',
}

const dangerButtonStyle: React.CSSProperties = {
  ...subtleButtonStyle,
  color:        'var(--color-red)',
  borderColor:  'var(--color-red-lt, #fecaca)',
}

// ─── S16.6 — Test-send drawer ──────────────────────────────────────────────

function TestSendDrawer({
  campaignId, steps, templates, onClose,
}: {
  campaignId: string
  steps:      CampaignStep[]
  templates:  Array<{ key: string; name: string; channels: string[] }>
  onClose:    () => void
}) {
  const [stepIndex, setStepIndex] = useState(0)
  const [variantId, setVariantId] = useState<string | undefined>(undefined)
  const [toUser,    setToUser]    = useState(true)
  const [toPhone,   setToPhone]   = useState('')
  const [toEmail,   setToEmail]   = useState('')

  const testSend = useTestSend(campaignId)

  const step    = steps[stepIndex]
  const variants = step?.variants ?? []
  const channel = step?.channel

  // Reset variantId when the step changes
  useEffect(() => {
    setVariantId(variants[0]?.variant_id)
  }, [stepIndex])

  const handleSend = async () => {
    const payload: TestSendRequest = {
      step_index: stepIndex,
      variant_id: variants.length > 1 ? variantId : undefined,
      to_user:    toUser,
    }
    if (!toUser) {
      if (channel === 'email') payload.to_email = toEmail || undefined
      else                     payload.to_phone = toPhone || undefined
    }
    try {
      await testSend.mutateAsync(payload)
    } catch (err: any) {
      // Error is exposed via the response payload too, but a network
      // failure throws — surface it inline.
      window.alert(`Send failed: ${err?.response?.data?.detail ?? err.message}`)
    }
  }

  const result = testSend.data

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
          boxShadow:    '0 10px 40px rgba(15, 23, 42, 0.18)',
          padding:      24,
          overflowY:    'auto',
          display:      'flex',
          flexDirection: 'column',
          gap:          16,
          fontFamily:   'var(--font-sans)',
        }}
      >
        <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <div>
            <h2 style={{ fontSize: 18, fontWeight: 600, margin: 0 }}>Send test message</h2>
            <p style={{ fontSize: 12.5, color: 'var(--ink-500)', margin: '4px 0 0' }}>
              Renders the template + sends to a single recipient. Doesn't count toward analytics or daily caps.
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
            ✕
          </button>
        </header>

        <DrawerField label="Step">
          <select
            value={stepIndex}
            onChange={(e) => setStepIndex(Number(e.target.value))}
            style={drawerSelect}
          >
            {steps.map((s, i) => (
              <option key={i} value={i}>
                Step {i + 1} · {s.channel}
              </option>
            ))}
          </select>
        </DrawerField>

        {variants.length > 1 && (
          <DrawerField label="Variant">
            <select
              value={variantId ?? variants[0].variant_id}
              onChange={(e) => setVariantId(e.target.value)}
              style={drawerSelect}
            >
              {variants.map((v) => {
                const t = templates.find((x) => x.key === v.template_key)
                return (
                  <option key={v.variant_id} value={v.variant_id}>
                    {v.variant_id} · {t?.name ?? v.template_key}
                  </option>
                )
              })}
            </select>
          </DrawerField>
        )}

        <DrawerField label="Recipient">
          <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
            <input
              type="radio"
              checked={toUser}
              onChange={() => setToUser(true)}
            />
            Send to my own {channel === 'email' ? 'email' : 'phone'}
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
            <input
              type="radio"
              checked={!toUser}
              onChange={() => setToUser(false)}
            />
            Send to a specific {channel === 'email' ? 'email' : 'phone number'}
          </label>
          {!toUser && channel === 'email' && (
            <input
              type="email"
              placeholder="recipient@example.com"
              value={toEmail}
              onChange={(e) => setToEmail(e.target.value)}
              style={{ ...drawerInput, marginTop: 4 }}
            />
          )}
          {!toUser && channel !== 'email' && (
            <input
              type="tel"
              placeholder="+91XXXXXXXXXX"
              value={toPhone}
              onChange={(e) => setToPhone(e.target.value)}
              style={{ ...drawerInput, marginTop: 4 }}
            />
          )}
        </DrawerField>

        <button
          type="button"
          onClick={handleSend}
          disabled={testSend.isPending}
          style={{
            ...drawerPrimary,
            opacity: testSend.isPending ? 0.6 : 1,
          }}
        >
          {testSend.isPending ? 'Sending…' : 'Send test'}
        </button>

        {result && (
          <div
            style={{
              padding:      14,
              borderRadius: 'var(--radius-md)',
              background:   result.sent ? '#dcfce7' : '#fee2e2',
              border:       `1px solid ${result.sent ? '#86efac' : '#fca5a5'}`,
              fontSize:     13,
            }}
          >
            <div style={{ fontWeight: 600, color: result.sent ? '#15803d' : '#b91c1c' }}>
              {result.sent ? '✓ Sent' : '✗ Failed'}
            </div>
            {result.error && (
              <div style={{ marginTop: 4, fontSize: 12, color: '#b91c1c' }}>{result.error}</div>
            )}
            {result.provider_message_id && (
              <div style={{ marginTop: 4, fontSize: 11, color: 'var(--ink-500)', fontFamily: 'var(--font-mono)' }}>
                {result.provider_message_id}
              </div>
            )}
            {result.rendered_subject && (
              <div style={{ marginTop: 8, fontSize: 12 }}>
                <strong>Subject:</strong> {result.rendered_subject}
              </div>
            )}
            <div
              style={{
                marginTop:   8,
                padding:     10,
                background:  '#fff',
                borderRadius: 4,
                fontSize:    12,
                whiteSpace:  'pre-wrap',
                fontFamily:  'var(--font-sans)',
                border:      '1px solid var(--color-border)',
                color:       'var(--ink-900)',
              }}
            >
              {result.rendered_body}
            </div>
          </div>
        )}
      </aside>
    </div>
  )
}

function DrawerField({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <label style={{ fontSize: 12, fontWeight: 600, color: 'var(--ink-700)' }}>{label}</label>
      {children}
    </div>
  )
}

const drawerInput: React.CSSProperties = {
  border:       '1px solid var(--color-border)',
  borderRadius: 'var(--radius-md)',
  padding:      '7px 10px',
  fontSize:     13,
  background:   '#fff',
  fontFamily:   'var(--font-sans)',
}
const drawerSelect: React.CSSProperties = drawerInput
const drawerPrimary: React.CSSProperties = {
  background:   'var(--color-primary)',
  color:        '#fff',
  border:       'none',
  borderRadius: 'var(--radius-md)',
  padding:      '10px 16px',
  fontSize:     13,
  fontWeight:   500,
  cursor:       'pointer',
  alignSelf:    'flex-start',
  fontFamily:   'inherit',
}
