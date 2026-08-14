/**
 * CampaignPerformanceDashboard — S16.5.
 *
 * Renders the /campaigns/{cid}/performance payload as:
 *   * top-line stats (enrolled, sends, conversions, revenue)
 *   * per-status breakdown (SENT / FAILED / SKIPPED) with proportions
 *   * per-channel breakdown of SENT
 *   * skip-reason table — the operational diagnostic
 *   * engagement (DELIVERED / READ / CLICKED / etc.)
 *   * variant breakdown (only shown if any step has variants)
 *   * fallback chain stats (only shown if any step uses sms_fallback)
 *
 * Auto-refreshes every 30s while the page is visible (via the hook).
 */
import type { CampaignPerformance } from '@/api/marketing'

interface Props {
  data: CampaignPerformance
}

export function CampaignPerformanceDashboard({ data }: Props) {
  const formatRupees = (n: number) =>
    new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR',
      maximumFractionDigits: 0 }).format(n)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {/* Top-line stats */}
      <div
        style={{
          display:               'grid',
          gridTemplateColumns:   'repeat(auto-fit, minmax(160px, 1fr))',
          gap:                   12,
        }}
      >
        <StatCard label="Enrolled"   value={data.enrolled_count.toLocaleString()} />
        <StatCard label="Sends"      value={data.sends_total.toLocaleString()} />
        <StatCard label="Conversions" value={data.conversions.toLocaleString()} />
        <StatCard label="Attributed revenue" value={formatRupees(data.attributed_revenue)} />
      </div>

      {/* Status breakdown */}
      <Card title="Send status">
        <BreakdownBars
          items={Object.entries(data.sends_by_status).map(([k, v]) => ({ label: k, value: v }))}
          total={data.sends_total}
          colors={STATUS_COLORS}
        />
      </Card>

      {/* Channel breakdown */}
      {Object.keys(data.sends_by_channel).length > 0 && (
        <Card title="Sent by channel">
          <BreakdownBars
            items={Object.entries(data.sends_by_channel).map(([k, v]) => ({ label: k, value: v }))}
            total={Object.values(data.sends_by_channel).reduce((a, b) => a + b, 0)}
            colors={CHANNEL_COLORS}
          />
        </Card>
      )}

      {/* Engagement */}
      {Object.keys(data.engagement).length > 0 && (
        <Card title="Engagement">
          <BreakdownBars
            items={Object.entries(data.engagement).map(([k, v]) => ({ label: k, value: v }))}
            total={Object.values(data.engagement).reduce((a, b) => a + b, 0)}
            colors={ENGAGEMENT_COLORS}
          />
        </Card>
      )}

      {/* Skip reasons */}
      {Object.keys(data.skip_reasons).length > 0 && (
        <Card title="Skipped sends — why">
          <SkipReasonTable reasons={data.skip_reasons} />
        </Card>
      )}

      {/* Variant breakdown */}
      {Object.keys(data.variant_breakdown).length > 0 && (
        <Card title="A/B variant breakdown">
          <VariantTable breakdown={data.variant_breakdown} />
        </Card>
      )}

      {/* Fallback stats */}
      {data.fallback_attempts > 0 && (
        <Card title="WhatsApp → SMS fallback">
          <div style={{ fontSize: 13, color: 'var(--ink-700)', lineHeight: 1.6 }}>
            <div>
              <strong>{data.fallback_attempts.toLocaleString()}</strong> WhatsApp failures
              triggered an SMS retry.
            </div>
            <div>
              <strong>{data.fallback_succeeded.toLocaleString()}</strong> of those reached
              the patient
              {data.fallback_attempts > 0 && (
                <span style={{ color: 'var(--ink-500)' }}>
                  {' '}({Math.round((data.fallback_succeeded / data.fallback_attempts) * 100)}%
                  recovery rate)
                </span>
              )}.
            </div>
          </div>
        </Card>
      )}
    </div>
  )
}

// ─── Primitives ────────────────────────────────────────────────────────────

function Card({ title, children }: { title: string; children: React.ReactNode }) {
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
      <div style={{ padding: 14 }}>{children}</div>
    </section>
  )
}

function StatCard({ label, value }: { label: string; value: string }) {
  return (
    <div
      style={{
        background:   '#fff',
        border:       '1px solid var(--color-border)',
        borderRadius: 'var(--radius-lg)',
        boxShadow:    'var(--shadow-card)',
        padding:      16,
      }}
    >
      <div
        style={{
          fontSize:      11,
          textTransform: 'uppercase',
          letterSpacing: '0.06em',
          color:         'var(--ink-500)',
          fontWeight:    500,
        }}
      >
        {label}
      </div>
      <div
        style={{
          fontSize:     24,
          fontWeight:   600,
          marginTop:    4,
          fontFamily:   'var(--font-sans)',
          letterSpacing: '-0.015em',
        }}
      >
        {value}
      </div>
    </div>
  )
}

function BreakdownBars({
  items, total, colors,
}: {
  items:  Array<{ label: string; value: number }>
  total:  number
  colors: Record<string, string>
}) {
  if (total === 0) return <span style={{ fontSize: 12, color: 'var(--ink-500)' }}>—</span>
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {items.map(({ label, value }) => {
        const pct = total === 0 ? 0 : (value / total) * 100
        return (
          <div key={label}>
            <div
              style={{
                display:        'flex',
                justifyContent: 'space-between',
                fontSize:       12,
                marginBottom:   3,
              }}
            >
              <span style={{ color: 'var(--ink-700)', fontWeight: 500 }}>
                {label}
              </span>
              <span style={{ color: 'var(--ink-500)' }}>
                {value.toLocaleString()} ({pct.toFixed(1)}%)
              </span>
            </div>
            <div
              style={{
                height:       6,
                background:   'var(--color-border)',
                borderRadius: 3,
                overflow:     'hidden',
              }}
            >
              <div
                style={{
                  width:      `${pct}%`,
                  height:     '100%',
                  background: colors[label] ?? 'var(--color-primary)',
                  transition: 'width 200ms ease',
                }}
              />
            </div>
          </div>
        )
      })}
    </div>
  )
}

function SkipReasonTable({ reasons }: { reasons: Record<string, number> }) {
  const ordered = Object.entries(reasons).sort((a, b) => b[1] - a[1])
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {ordered.map(([reason, count]) => (
        <div
          key={reason}
          style={{
            display:        'flex',
            justifyContent: 'space-between',
            fontSize:       12.5,
            padding:        '6px 0',
            borderBottom:   '1px solid var(--color-border)',
          }}
        >
          <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--ink-700)' }}>
            {reason}
          </span>
          <span style={{ color: 'var(--ink-900)', fontWeight: 500 }}>
            {count.toLocaleString()}
          </span>
        </div>
      ))}
    </div>
  )
}

function VariantTable({
  breakdown,
}: {
  breakdown: Record<string, { sends: number }>
}) {
  // Group by step
  const byStep: Record<string, Array<{ variant: string; sends: number }>> = {}
  for (const [key, val] of Object.entries(breakdown)) {
    const [step, variant] = key.split(':')
    if (!byStep[step]) byStep[step] = []
    byStep[step].push({ variant, sends: val.sends })
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {Object.entries(byStep).map(([step, variants]) => {
        const total = variants.reduce((sum, v) => sum + v.sends, 0)
        return (
          <div key={step}>
            <div
              style={{
                fontSize:     12,
                fontWeight:   600,
                color:        'var(--ink-700)',
                marginBottom: 6,
              }}
            >
              Step {Number(step) + 1}
            </div>
            {variants.map((v) => {
              const pct = total === 0 ? 0 : (v.sends / total) * 100
              return (
                <div key={v.variant} style={{ marginBottom: 6 }}>
                  <div
                    style={{
                      display:         'flex',
                      justifyContent:  'space-between',
                      fontSize:        12,
                      marginBottom:    3,
                    }}
                  >
                    <span
                      style={{
                        fontFamily:   'var(--font-mono)',
                        background:   'var(--color-primary-lt)',
                        color:        'var(--color-primary-dk)',
                        padding:      '1px 6px',
                        borderRadius: 4,
                      }}
                    >
                      {v.variant}
                    </span>
                    <span style={{ color: 'var(--ink-500)' }}>
                      {v.sends.toLocaleString()} ({pct.toFixed(1)}%)
                    </span>
                  </div>
                  <div
                    style={{
                      height:       4,
                      background:   'var(--color-border)',
                      borderRadius: 2,
                      overflow:     'hidden',
                    }}
                  >
                    <div
                      style={{
                        width:      `${pct}%`,
                        height:     '100%',
                        background: 'var(--color-primary)',
                      }}
                    />
                  </div>
                </div>
              )
            })}
          </div>
        )
      })}
    </div>
  )
}

const STATUS_COLORS: Record<string, string> = {
  SENT:    'var(--color-green, #16a34a)',
  FAILED:  'var(--color-red, #dc2626)',
  SKIPPED: 'var(--ink-500, #6b7280)',
}

const CHANNEL_COLORS: Record<string, string> = {
  whatsapp: '#25d366',
  email:    '#0066cc',
  sms:      '#f59e0b',
}

const ENGAGEMENT_COLORS: Record<string, string> = {
  DELIVERED:    'var(--color-primary)',
  READ:         '#10b981',
  CLICKED:      '#0fa67e',
  REPLIED:      '#8b5cf6',
  BOUNCED:      '#dc2626',
  FAILED:       '#dc2626',
  UNSUBSCRIBED: '#f59e0b',
}
