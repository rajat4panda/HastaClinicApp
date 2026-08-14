/**
 * MarketingPage — S16.5 frontend.
 *
 * Three tabs: Campaigns / Segments / Lists.
 * Campaigns is the default landing tab since that's the verb most
 * marketing managers come here to do ("launch a campaign").
 */
import {
  ChevronRight, FileText, List as ListIcon, Mail,
  Megaphone, MessageCircle, Phone, Plus, Users,
} from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'

import {
  useCampaigns, useCloneCampaign, useCreateCampaign, useCreateSegment, useCreateStaticList,
  useMarketingTemplates, useSegments, useStaticLists,
  type CampaignChannel, type CampaignResponse,
  type SegmentResponse, type StaticListResponse,
} from '@/api/marketing'
import { useCurrentUser } from '@/hooks/useCurrentUser'

type Tab = 'campaigns' | 'segments' | 'lists'

export default function MarketingPage() {
  const { user } = useCurrentUser()
  const branchId = user?.branch_id ?? ''
  const [tab, setTab] = useState<Tab>('campaigns')

  if (!branchId) {
    return (
      <div style={{ padding: 24, fontSize: 13, color: 'var(--ink-500)' }}>
        No branch selected. Pick a branch from the header to continue.
      </div>
    )
  }

  return (
    <div style={{ padding: 24, fontFamily: 'var(--font-sans)' }}>
      <Header />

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
        <TabButton active={tab === 'campaigns'} onClick={() => setTab('campaigns')}>
          Campaigns
        </TabButton>
        <TabButton active={tab === 'segments'} onClick={() => setTab('segments')}>
          Segments
        </TabButton>
        <TabButton active={tab === 'lists'} onClick={() => setTab('lists')}>
          Static lists
        </TabButton>
      </div>

      {tab === 'campaigns' && <CampaignsTab branchId={branchId} />}
      {tab === 'segments'  && <SegmentsTab branchId={branchId} />}
      {tab === 'lists'     && <ListsTab branchId={branchId} />}
    </div>
  )
}

function Header() {
  return (
    <header style={{ marginBottom: 22 }}>
      <h1
        style={{
          fontSize:      26,
          fontWeight:    600,
          letterSpacing: '-0.02em',
          color:         'var(--ink-900)',
          margin:        0,
        }}
      >
        Marketing
      </h1>
      <p style={{ fontSize: 13.5, color: 'var(--ink-500)', margin: '4px 0 0' }}>
        Multi-channel campaigns, patient segments, and one-off broadcast lists.
      </p>
    </header>
  )
}

function TabButton({
  active, onClick, children,
}: {
  active:   boolean
  onClick:  () => void
  children: React.ReactNode
}) {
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

// ─── Campaigns tab ─────────────────────────────────────────────────────────

function CampaignsTab({ branchId }: { branchId: string }) {
  const { data, isLoading } = useCampaigns(branchId)
  const navigate = useNavigate()
  const create = useCreateCampaign(branchId)
  const clone  = useCloneCampaign()
  const { data: templates = [] } = useMarketingTemplates()

  const handleNew = async () => {
    if (templates.length === 0) {
      window.alert('No marketing templates available — cannot create a campaign.')
      return
    }
    const c = await create.mutateAsync({
      name:           'Untitled campaign',
      audience_kind:  'TRIGGER_ONLY',
      trigger_kind:   'EVENT',
      trigger_config: { event_name: 'lead.score_bucket_crossed' },
      steps: [{
        step_index:  0,
        delay_hours: 0,
        channel:     'whatsapp',
        variants:    [{ variant_id: '_', template_key: templates[0].key }],
      }],
    } as Partial<CampaignResponse>)
    navigate(`/marketing/campaigns/${c.id}`)
  }

  if (isLoading) return <Loading />

  return (
    <div>
      <Toolbar>
        <button type="button" onClick={handleNew} style={primaryButtonStyle}>
          <Plus size={14} /> New campaign
        </button>
      </Toolbar>

      {(data ?? []).length === 0 ? (
        <EmptyState
          icon={<Megaphone size={32} strokeWidth={1.5} />}
          title="No campaigns yet"
          body="Campaigns send multi-step messages to patients across WhatsApp, email, and SMS. Start with a draft."
        />
      ) : (
        <ListGrid>
          {(data ?? []).map((c) => (
            <CampaignCard
              key={c.id}
              campaign={c}
              onClick={() => navigate(`/marketing/campaigns/${c.id}`)}
              onClone={async () => {
                const cloned = await clone.mutateAsync(c.id)
                navigate(`/marketing/campaigns/${cloned.id}`)
              }}
            />
          ))}
        </ListGrid>
      )}
    </div>
  )
}

function CampaignCard({
  campaign, onClick, onClone,
}: { campaign: CampaignResponse; onClick: () => void; onClone: () => Promise<void> }) {
  const channels = new Set<CampaignChannel>()
  campaign.steps.forEach((s) => channels.add(s.channel))
  const hasVariants = campaign.steps.some((s) => s.variants.length > 1)

  const handleClone: React.MouseEventHandler = async (e) => {
    e.stopPropagation()
    try {
      await onClone()
    } catch (err: any) {
      window.alert(`Clone failed: ${err?.response?.data?.detail ?? err.message}`)
    }
  }

  return (
    <div
      onClick={onClick}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') onClick() }}
      style={{
        ...cardStyle,
        textAlign:     'left',
        cursor:        'pointer',
        display:       'flex',
        flexDirection: 'column',
        gap:           6,
        width:         '100%',
        fontFamily:    'inherit',
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
        <div style={{ fontWeight: 600, fontSize: 14, color: 'var(--ink-900)' }}>
          {campaign.name}
        </div>
        <StatusBadge status={campaign.status} />
      </div>
      <div style={{ fontSize: 12.5, color: 'var(--ink-500)' }}>
        {campaign.steps.length} step{campaign.steps.length === 1 ? '' : 's'} ·{' '}
        {Array.from(channels).map((c) => <ChannelChip key={c} channel={c} />)}
        {hasVariants && (
          <span
            style={{
              marginLeft:   8,
              fontSize:     11,
              background:   'var(--color-primary-lt)',
              color:        'var(--color-primary-dk)',
              padding:      '1px 6px',
              borderRadius: 4,
            }}
          >
            A/B
          </span>
        )}
      </div>
      <div
        style={{
          display:        'flex',
          justifyContent: 'space-between',
          alignItems:     'center',
          fontSize:       11,
          color:          'var(--ink-500)',
          marginTop:      4,
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center' }}>
          View details <ChevronRight size={12} style={{ marginLeft: 4 }} />
        </span>
        <button
          type="button"
          onClick={handleClone}
          style={{
            background:    'transparent',
            border:        '1px solid var(--color-border)',
            borderRadius:  3,
            padding:       '3px 8px',
            fontSize:      11,
            cursor:        'pointer',
            color:         'var(--ink-700)',
            fontFamily:    'inherit',
          }}
        >
          Clone
        </button>
      </div>
    </div>
  )
}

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

function ChannelChip({ channel }: { channel: CampaignChannel }) {
  const Icon = channel === 'whatsapp' ? MessageCircle : channel === 'email' ? Mail : Phone
  return (
    <span
      title={channel}
      style={{
        display:        'inline-flex',
        alignItems:     'center',
        gap:            3,
        marginRight:    6,
        color:          'var(--ink-700)',
        fontSize:       11.5,
      }}
    >
      <Icon size={12} strokeWidth={1.75} />
    </span>
  )
}

// ─── Segments tab ──────────────────────────────────────────────────────────

function SegmentsTab({ branchId }: { branchId: string }) {
  const { data, isLoading } = useSegments(branchId)
  const create = useCreateSegment(branchId)

  const handleNew = async () => {
    const name = window.prompt('Segment name:')
    if (!name) return
    try {
      await create.mutateAsync({ name, rules: [{ field: 'lead_score', op: 'gte', value: 80 }] })
    } catch (err: any) {
      window.alert(`Could not create segment: ${err?.response?.data?.detail ?? err.message}`)
    }
  }

  if (isLoading) return <Loading />

  return (
    <div>
      <Toolbar>
        <button type="button" onClick={handleNew} style={primaryButtonStyle}>
          <Plus size={14} /> New segment
        </button>
      </Toolbar>
      {(data ?? []).length === 0 ? (
        <EmptyState
          icon={<Users size={32} strokeWidth={1.5} />}
          title="No segments yet"
          body="Segments are saved patient queries — define rules like 'lead score ≥ 80' and reuse across campaigns."
        />
      ) : (
        <ListGrid>
          {(data ?? []).map((s) => <SegmentCard key={s.id} segment={s} />)}
        </ListGrid>
      )}
    </div>
  )
}

function SegmentCard({ segment }: { segment: SegmentResponse }) {
  const navigate = useNavigate()
  return (
    <div
      onClick={() => navigate(`/marketing/segments/${segment.id}`)}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') navigate(`/marketing/segments/${segment.id}`) }}
      style={{ ...cardStyle, cursor: 'pointer' }}
    >
      <div style={{ fontWeight: 600, fontSize: 14, color: 'var(--ink-900)' }}>
        {segment.name}
      </div>
      <div style={{ fontSize: 12.5, color: 'var(--ink-500)', marginTop: 4 }}>
        {segment.rules.length} rule{segment.rules.length === 1 ? '' : 's'}
        {segment.description && ` · ${segment.description}`}
      </div>
    </div>
  )
}

// ─── Static lists tab ──────────────────────────────────────────────────────

function ListsTab({ branchId }: { branchId: string }) {
  const { data, isLoading } = useStaticLists(branchId)
  const create = useCreateStaticList(branchId)

  const handleNew = async () => {
    const name = window.prompt('List name:')
    if (!name) return
    await create.mutateAsync({ name })
  }

  if (isLoading) return <Loading />

  return (
    <div>
      <Toolbar>
        <button type="button" onClick={handleNew} style={primaryButtonStyle}>
          <Plus size={14} /> New list
        </button>
      </Toolbar>
      {(data ?? []).length === 0 ? (
        <EmptyState
          icon={<FileText size={32} strokeWidth={1.5} />}
          title="No static lists yet"
          body="Static lists are hand-picked patient sets — useful for one-off broadcasts or VIP campaigns."
        />
      ) : (
        <ListGrid>
          {(data ?? []).map((l) => <StaticListCard key={l.id} list={l} />)}
        </ListGrid>
      )}
    </div>
  )
}

function StaticListCard({ list }: { list: StaticListResponse }) {
  const navigate = useNavigate()
  return (
    <div
      onClick={() => navigate(`/marketing/lists/${list.id}`)}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') navigate(`/marketing/lists/${list.id}`) }}
      style={{ ...cardStyle, cursor: 'pointer' }}
    >
      <div style={{ fontWeight: 600, fontSize: 14, color: 'var(--ink-900)' }}>
        {list.name}
      </div>
      <div style={{ fontSize: 12.5, color: 'var(--ink-500)', marginTop: 4 }}>
        <ListIcon size={11} style={{ display: 'inline', marginRight: 4 }} />
        {list.member_count.toLocaleString()} member{list.member_count === 1 ? '' : 's'}
      </div>
    </div>
  )
}

// ─── Shared primitives ─────────────────────────────────────────────────────

function Toolbar({ children }: { children: React.ReactNode }) {
  return (
    <div
      style={{
        display:    'flex',
        gap:        8,
        marginBottom: 16,
        alignItems: 'center',
      }}
    >
      {children}
    </div>
  )
}

function ListGrid({ children }: { children: React.ReactNode }) {
  return (
    <div
      style={{
        display:             'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
        gap:                 12,
      }}
    >
      {children}
    </div>
  )
}

function EmptyState({
  icon, title, body,
}: { icon: React.ReactNode; title: string; body: string }) {
  return (
    <div
      style={{
        background:   '#fff',
        border:       '1px dashed var(--color-border)',
        borderRadius: 'var(--radius-lg)',
        padding:      48,
        textAlign:    'center',
        color:        'var(--ink-500)',
      }}
    >
      <div style={{ marginBottom: 12 }}>{icon}</div>
      <div style={{ fontWeight: 600, fontSize: 15, color: 'var(--ink-900)' }}>
        {title}
      </div>
      <div style={{ fontSize: 13, marginTop: 6, maxWidth: 360, margin: '6px auto 0' }}>
        {body}
      </div>
    </div>
  )
}

function Loading() {
  return (
    <div style={{ padding: 24, color: 'var(--ink-500)', fontSize: 13 }}>
      Loading…
    </div>
  )
}

const cardStyle: React.CSSProperties = {
  background:   '#fff',
  border:       '1px solid var(--color-border)',
  borderRadius: 'var(--radius-lg)',
  boxShadow:    'var(--shadow-card)',
  padding:      16,
}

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
