/**
 * SettingsIndexPage — landing hub at `/settings`.
 *
 * Visual language matches the other polished pages (ServicesPage,
 * BranchesPage, etc.): page-fade wrapper on linen-50, 1400px max-width,
 * 32px display-font title, KPI strip with tinted circular icons, and a
 * grouped card grid that uses the same surface/shadow treatment as
 * service / KPI cards elsewhere in the app.
 *
 * Counts in the KPI strip are role-aware — what each user sees in the
 * grid below is exactly what's counted.
 */
import { Link } from 'react-router-dom'
import {
  Settings as SettingsIcon, Layers, Cable, ShieldCheck,
  ArrowRight,
} from 'lucide-react'
import { useAuthStore } from '@/stores/authStore'
import type { UserRole } from '@/types'
import { SETTINGS_SUB_NAV } from './SettingsLayout'

// Per-group icon tone — matches the four tones used by Kpi components
// across the app (mon/gold/kumkum/linen).
type Tone = 'mon' | 'gold' | 'kumkum' | 'linen'
const GROUP_TONE: Record<string, Tone> = {
  Organization: 'mon',
  Catalog:      'gold',
  Integrations: 'kumkum',
  Automation:   'linen',
}

const TONE_PALETTE: Record<Tone, { bg: string; fg: string }> = {
  mon:    { bg: 'var(--mon-100)',    fg: 'var(--mon-700)'    },
  gold:   { bg: 'var(--gold-100)',   fg: 'var(--gold-700)'   },
  kumkum: { bg: 'var(--kumkum-50)',  fg: 'var(--kumkum-700)' },
  linen:  { bg: 'var(--linen-200)',  fg: 'var(--ink-700)'    },
}

export default function SettingsIndexPage() {
  const { user } = useAuthStore()
  const role = user?.role as UserRole | undefined

  // Filter the sub-nav by current user's role — the index mirrors what
  // the rail shows so the counts and grid stay in sync.
  const visibleGroups = SETTINGS_SUB_NAV
    .map(group => ({
      ...group,
      items: group.items.filter(item => role && item.roles.includes(role)),
    }))
    .filter(group => group.items.length > 0)

  // KPI counts — derived from what the user can actually reach
  const totalAreas       = visibleGroups.reduce((n, g) => n + g.items.length, 0)
  const totalGroups      = visibleGroups.length
  const integrationsArea = visibleGroups.find(g => g.label === 'Integrations')
  const integrationCount = integrationsArea?.items.length ?? 0
  const adminOnlyCount   = visibleGroups
    .flatMap(g => g.items)
    .filter(item => item.roles.length === 1 && item.roles[0] === 'SUPER_ADMIN')
    .length

  return (
    <div className="page-fade min-h-full" style={{ background: 'var(--linen-50)' }}>
      <div className="max-w-[1400px] mx-auto px-6 lg:px-8 py-6 lg:py-8 space-y-6">

        {/* ── Header ────────────────────────────────────────────────────── */}
        <header className="flex items-start justify-between gap-4 flex-wrap">
          <div className="min-w-0">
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
              Settings
            </h1>
            <p
              className="mt-1.5"
              style={{ fontSize: '13.5px', color: 'var(--ink-500)', letterSpacing: '-0.005em' }}
            >
              Configure your clinic — organization, catalog, integrations, and automation.
            </p>
          </div>
        </header>

        {/* ── KPI strip ─────────────────────────────────────────────────── */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Kpi label="Configuration areas" value={String(totalAreas)}       icon={<SettingsIcon size={12} />} tone="mon" />
          <Kpi label="Groups"               value={String(totalGroups)}      icon={<Layers       size={12} />} tone="gold" />
          <Kpi label="Integrations"         value={String(integrationCount)} icon={<Cable        size={12} />} tone="kumkum" />
          <Kpi label="Admin only"           value={String(adminOnlyCount)}   icon={<ShieldCheck  size={12} />} tone="linen" />
        </div>

        {/* ── Grouped card grid ─────────────────────────────────────────── */}
        <div className="space-y-6">
          {visibleGroups.map(group => {
            const tone = GROUP_TONE[group.label] ?? 'mon'
            return (
              <section key={group.label} className="space-y-3">
                <h2
                  style={{
                    fontSize: '10px',
                    fontWeight: 600,
                    letterSpacing: '0.14em',
                    textTransform: 'uppercase',
                    color: 'var(--ink-400)',
                  }}
                >
                  {group.label}
                </h2>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                  {group.items.map(item => (
                    <SettingsCard
                      key={item.to}
                      to={item.to}
                      label={item.label}
                      desc={item.desc}
                      icon={item.icon}
                      tone={tone}
                    />
                  ))}
                </div>
              </section>
            )
          })}

          {visibleGroups.length === 0 && (
            <p
              className="py-12 text-center"
              style={{ fontSize: '13px', color: 'var(--ink-500)' }}
            >
              You don’t have access to any settings areas. Ask your administrator.
            </p>
          )}
        </div>

      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Kpi tile — mirrors the component used by ServicesPage / InvoicesPage etc.
// ═══════════════════════════════════════════════════════════════════════════

function Kpi({
  label, value, icon, tone,
}: {
  label: string
  value: string
  icon: React.ReactNode
  tone: Tone
}) {
  const palette = TONE_PALETTE[tone]
  return (
    <section
      className="rounded-2xl p-4 flex items-center gap-3"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <span
        className="shrink-0 w-9 h-9 rounded-full flex items-center justify-center"
        style={{ background: palette.bg, color: palette.fg }}
      >
        {icon}
      </span>
      <div className="min-w-0 flex-1">
        <p
          style={{
            fontSize: '10px',
            fontWeight: 600,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: 'var(--ink-400)',
          }}
        >
          {label}
        </p>
        <p
          className="mt-0.5 truncate"
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '17px',
            fontWeight: 400,
            color: 'var(--ink-900)',
            letterSpacing: '-0.015em',
            lineHeight: 1.15,
          }}
        >
          {value}
        </p>
      </div>
    </section>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Card — one configuration area
// ═══════════════════════════════════════════════════════════════════════════

function SettingsCard({
  to, label, desc, icon, tone,
}: {
  to: string
  label: string
  desc?: string
  icon: React.ReactNode
  tone: Tone
}) {
  const palette = TONE_PALETTE[tone]
  return (
    <Link
      to={to}
      className="group block rounded-2xl p-5 transition-shadow duration-200"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
        textDecoration: 'none',
      }}
      onMouseEnter={(e) => { e.currentTarget.style.boxShadow = 'var(--shadow-md)' }}
      onMouseLeave={(e) => { e.currentTarget.style.boxShadow = 'var(--shadow-sm)' }}
    >
      <div className="flex items-start gap-3">
        <span
          className="shrink-0 w-10 h-10 rounded-full flex items-center justify-center"
          style={{ background: palette.bg, color: palette.fg }}
        >
          {icon}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <h3
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '15px',
                fontWeight: 500,
                color: 'var(--ink-900)',
                letterSpacing: '-0.01em',
                lineHeight: 1.2,
              }}
            >
              {label}
            </h3>
            <ArrowRight
              size={14}
              className="shrink-0 opacity-0 -translate-x-1 group-hover:opacity-100 group-hover:translate-x-0 transition-all duration-200"
              style={{ color: 'var(--mon-700)' }}
            />
          </div>
          {desc && (
            <p
              className="mt-1"
              style={{
                fontSize: '12.5px',
                color: 'var(--ink-500)',
                letterSpacing: '-0.005em',
                lineHeight: 1.45,
              }}
            >
              {desc}
            </p>
          )}
        </div>
      </div>
    </Link>
  )
}
