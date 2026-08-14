/**
 * HASTA — Console primitives ("Aperture")                              S33-UI
 *
 * The reusable pieces of the console language. These are additive: existing
 * pages keep working untouched, and can adopt these one at a time.
 *
 *   PageHead        title + live fact strip + actions
 *   Notice          the single-issue attention band
 *   ScoreCard       hero composite metric with delta, track and quick actions
 *   StatCard        compact KPI tile with icon, unit and delta
 *   AiNote          a labelled one-line reading of the numbers
 *   CompositionBar  one stacked bar + dot legend
 *   SectionHead     title + subtitle + right-hand control, above a table
 *
 * Usage:
 *   import { PageHead, StatCard, Notice } from '@/components/crest'
 */
import React from 'react'
import { ArrowRight, ArrowUpRight, ArrowDownRight, Minus, Sparkles } from 'lucide-react'
import styles from './Console.module.css'

// ── Shared ────────────────────────────────────────────────────────────────────
export type Direction = 'up' | 'down' | 'flat'

/** Direction glyph. `good` says whether *up* is the desirable direction. */
function DeltaIcon({ dir, size = 13 }: { dir: Direction; size?: number }) {
  if (dir === 'up')   return <ArrowUpRight   size={size} strokeWidth={2.25} />
  if (dir === 'down') return <ArrowDownRight size={size} strokeWidth={2.25} />
  return <Minus size={size} strokeWidth={2.25} />
}

/* ═══════════════════════════════════════════════════════════════════════════
   PageHead
   ═══════════════════════════════════════════════════════════════════════════ */

export interface Fact {
  /** The text of the fact, e.g. "42 booked today". */
  label: React.ReactNode
  /** Renders the fact in ink rather than muted — use for the headline number. */
  strong?: boolean
  /** Renders the fact in red — use only when it needs acting on. */
  alert?: boolean
  key?: string
}

interface PageHeadProps {
  title: string
  /** Live numbers for this page, rendered as one dot-separated line. */
  facts?: Fact[]
  /** Falls back to a plain sentence when there are no numbers worth stating. */
  description?: string
  actions?: React.ReactNode
  /** The accent full stop after the title. On by default. */
  stop?: boolean
}

export function PageHead({
  title, facts, description, actions, stop = true,
}: PageHeadProps) {
  return (
    <div className={styles.pageHead}>
      <div className={styles.pageHeadMain}>
        <h1 className={styles.pageTitle}>
          {title}
          {stop && <span className={styles.pageTitleStop} aria-hidden>.</span>}
        </h1>

        {facts && facts.length > 0 ? (
          <p className={styles.factStrip}>
            {facts.map((f, i) => (
              <React.Fragment key={f.key ?? i}>
                {i > 0 && <span className={styles.factSep} aria-hidden>·</span>}
                <span
                  className={
                    f.alert ? styles.factAlert : f.strong ? styles.factStrong : undefined
                  }
                >
                  {f.label}
                </span>
              </React.Fragment>
            ))}
          </p>
        ) : description ? (
          <p className={styles.factStrip}>{description}</p>
        ) : null}
      </div>

      {actions && <div className={styles.pageHeadActions}>{actions}</div>}
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════════════════
   Notice
   ═══════════════════════════════════════════════════════════════════════════ */

interface NoticeProps {
  /** The bolded opening clause — say what is true, not "Warning". */
  lead: React.ReactNode
  /** The rest of the sentence — say what to do about it. */
  children?: React.ReactNode
  tone?: 'warn' | 'danger' | 'info'
  onClick?: () => void
}

export function Notice({ lead, children, tone = 'warn', onClick }: NoticeProps) {
  const cls = [
    styles.notice,
    tone === 'danger' ? styles.noticeDanger : tone === 'info' ? styles.noticeInfo : '',
    onClick ? styles.noticeClickable : '',
  ].filter(Boolean).join(' ')

  const body = (
    <>
      <span className={styles.noticeDot} aria-hidden />
      <span className={styles.noticeBody}>
        <span className={styles.noticeLead}>{lead}</span>
        {children}
      </span>
      {onClick && <ArrowRight size={15} className={styles.noticeArrow} aria-hidden />}
    </>
  )

  if (onClick) {
    return <button type="button" className={cls} onClick={onClick}>{body}</button>
  }
  return <div className={cls} role="status">{body}</div>
}

/* ═══════════════════════════════════════════════════════════════════════════
   ScoreCard
   ═══════════════════════════════════════════════════════════════════════════ */

export interface ScoreAction {
  label: string
  onClick: () => void
}

interface ScoreCardProps {
  label: string
  value: number
  max?: number
  /** Signed change against the comparison period. */
  delta?: number
  /** Short note beside the delta, e.g. "vs yesterday". */
  deltaNote?: string
  /** Sentence under the track, e.g. "38 of 42 appointments kept". */
  footLeft?: React.ReactNode
  /** Right-aligned figure under the track, usually a percentage. */
  footRight?: React.ReactNode
  actions?: ScoreAction[]
  className?: string
}

export function ScoreCard({
  label, value, max = 100, delta, deltaNote,
  footLeft, footRight, actions, className,
}: ScoreCardProps) {
  const pct = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0
  const dir: Direction = delta == null || delta === 0 ? 'flat' : delta > 0 ? 'up' : 'down'
  const deltaCls =
    dir === 'up'   ? styles.scoreDeltaUp   :
    dir === 'down' ? styles.scoreDeltaDown :
                     styles.scoreDeltaFlat

  // The fill tracks the health band, not the brand — a bad score should not
  // be rendered in the same colour as a good one.
  const fill =
    pct >= 80 ? 'var(--color-primary)' :
    pct >= 60 ? 'var(--color-amber)'   :
                'var(--color-red)'

  return (
    <section className={[styles.scoreCard, className ?? ''].join(' ')}>
      <span className={styles.scoreLabel}>{label}</span>

      <div className={styles.scoreRow}>
        <div className={styles.scoreFigure}>
          <span className={styles.scoreValue}>{Math.round(value)}</span>
          <span className={styles.scoreMax}>/ {max}</span>
        </div>

        {delta != null && (
          <span className={`${styles.scoreDelta} ${deltaCls}`}>
            <DeltaIcon dir={dir} />
            {delta > 0 ? `+${delta}` : delta}
            {deltaNote && <span className={styles.scoreDeltaNote}>{deltaNote}</span>}
          </span>
        )}
      </div>

      <div
        className={styles.scoreTrack}
        role="progressbar"
        aria-valuenow={Math.round(value)}
        aria-valuemin={0}
        aria-valuemax={max}
        aria-label={label}
      >
        <div className={styles.scoreFill} style={{ width: `${pct}%`, background: fill }} />
      </div>

      {(footLeft || footRight) && (
        <div className={styles.scoreFoot}>
          <span>{footLeft}</span>
          {footRight && <span className={styles.scoreFootPct}>{footRight}</span>}
        </div>
      )}

      {actions && actions.length > 0 && (
        <div className={styles.scoreActions}>
          {actions.map(a => (
            <button key={a.label} type="button" className={styles.scoreAction} onClick={a.onClick}>
              {a.label}
            </button>
          ))}
        </div>
      )}
    </section>
  )
}

/* ═══════════════════════════════════════════════════════════════════════════
   StatCard
   ═══════════════════════════════════════════════════════════════════════════ */

interface StatCardProps {
  icon?: React.ReactNode
  label: string
  value: React.ReactNode
  /** Trailing unit, set smaller and muted beside the value ("ms", "today"). */
  unit?: string
  /** Short signed change string, e.g. "+12" or "−1.1 pts". */
  delta?: string
  /** Which way the delta points, and whether that reads as good. */
  deltaDir?: Direction
  /** Set false when *down* is the desirable direction (e.g. no-shows). */
  upIsGood?: boolean
  /** Muted context after the delta, e.g. "vs last week". */
  note?: string
  onClick?: () => void
  className?: string
}

export function StatCard({
  icon, label, value, unit, delta, deltaDir = 'flat',
  upIsGood = true, note, onClick, className,
}: StatCardProps) {
  const good = deltaDir === 'flat' ? null : (deltaDir === 'up') === upIsGood
  const deltaCls =
    good === null  ? styles.statDeltaFlat :
    good           ? styles.statDeltaUp   :
                     styles.statDeltaDown

  const content = (
    <>
      <div className={styles.statHead}>
        {icon && <span className={styles.statIcon}>{icon}</span>}
        <span className={styles.statLabel}>{label}</span>
      </div>

      <div className={styles.statValueRow}>
        <span className={styles.statValue}>{value}</span>
        {unit && <span className={styles.statUnit}>{unit}</span>}
      </div>

      {(delta || note) && (
        <div className={styles.statFoot}>
          {delta && (
            <span className={`${styles.statDelta} ${deltaCls}`}>
              <DeltaIcon dir={deltaDir} size={12} />
              {delta}
            </span>
          )}
          {note && <span className={styles.statNote}>{note}</span>}
        </div>
      )}
    </>
  )

  const cls = [styles.statCard, onClick ? styles.statClickable : '', className ?? '']
    .filter(Boolean).join(' ')

  if (onClick) {
    return <button type="button" className={cls} onClick={onClick}>{content}</button>
  }
  return <article className={cls}>{content}</article>
}

/* ═══════════════════════════════════════════════════════════════════════════
   AiNote
   ═══════════════════════════════════════════════════════════════════════════ */

interface AiNoteProps {
  children: React.ReactNode
  /** Override the label when the note isn't model-derived, e.g. "READING". */
  label?: string
}

export function AiNote({ children, label = 'Note' }: AiNoteProps) {
  return (
    <div className={styles.aiNote}>
      <span className={styles.aiNoteLabel}>
        <Sparkles size={11} strokeWidth={2.25} />
        {label}
      </span>
      <span className={styles.aiNoteBody}>{children}</span>
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════════════════
   CompositionBar
   ═══════════════════════════════════════════════════════════════════════════ */

export interface CompositionSegment {
  name: string
  value: number
  /** Display string for the legend; falls back to the raw value. */
  display?: string
  color?: string
  onClick?: () => void
}

/** The six-step categorical ramp, in order. Literal values — never built at
 *  runtime, so the Tailwind JIT scanner is not involved here at all. */
export const SERIES_COLORS = [
  'var(--series-1)',
  'var(--series-2)',
  'var(--series-3)',
  'var(--series-4)',
  'var(--series-5)',
  'var(--series-6)',
] as const

export function seriesColor(i: number): string {
  return SERIES_COLORS[i % SERIES_COLORS.length]
}

interface CompositionBarProps {
  segments: CompositionSegment[]
  /** Appended to the legend as a muted final entry, e.g. "18 others". */
  remainder?: { name: string; display?: string }
  className?: string
}

export function CompositionBar({ segments, remainder, className }: CompositionBarProps) {
  const total = segments.reduce((s, x) => s + Math.max(0, x.value), 0)
  if (total <= 0) return null

  return (
    <div className={[styles.composition, className ?? ''].join(' ')}>
      <div className={styles.compTrack}>
        {segments.map((s, i) => (
          <div
            key={s.name}
            className={styles.compSeg}
            style={{
              width: `${(Math.max(0, s.value) / total) * 100}%`,
              background: s.color ?? seriesColor(i),
              cursor: s.onClick ? 'pointer' : undefined,
            }}
            onClick={s.onClick}
            title={`${s.name} — ${s.display ?? s.value}`}
          />
        ))}
      </div>

      <div className={styles.compLegend}>
        {segments.map((s, i) => (
          <span key={s.name} className={styles.compLegendItem}>
            <span
              className={styles.compDot}
              style={{ background: s.color ?? seriesColor(i) }}
              aria-hidden
            />
            <span className={styles.compName}>{s.name}</span>
            <span className={styles.compValue}>{s.display ?? s.value}</span>
          </span>
        ))}
        {remainder && (
          <span className={styles.compLegendItem}>
            <span
              className={styles.compDot}
              style={{ background: 'var(--color-surface-3)' }}
              aria-hidden
            />
            <span className={styles.compName}>{remainder.name}</span>
            {remainder.display && <span className={styles.compValue}>{remainder.display}</span>}
          </span>
        )}
      </div>
    </div>
  )
}

/* ═══════════════════════════════════════════════════════════════════════════
   SectionHead
   ═══════════════════════════════════════════════════════════════════════════ */

interface SectionHeadProps {
  title: string
  subtitle?: React.ReactNode
  action?: React.ReactNode
}

export function SectionHead({ title, subtitle, action }: SectionHeadProps) {
  return (
    <header className={styles.sectionHead}>
      <div>
        <h2 className={styles.sectionTitle}>{title}</h2>
        {subtitle && <p className={styles.sectionSubtitle}>{subtitle}</p>}
      </div>
      {action && <div className={styles.sectionAction}>{action}</div>}
    </header>
  )
}
