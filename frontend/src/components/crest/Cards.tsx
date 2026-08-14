/**
 * Crest-style UI primitives for Hasta
 *
 * These are NEW components that follow Crest's design conventions
 * (CSS Modules, design tokens). They live alongside Hasta's existing
 * shadcn primitives (which still work for legacy pages). Use these in
 * any new code or page rewrites.
 */
import React from 'react'
import styles from './Cards.module.css'

// ── KpiCard ──────────────────────────────────────────────────────────────────
interface KpiCardProps {
  icon?: React.ReactNode
  label: string
  value: React.ReactNode
  meta?: string
  metaTone?: 'default' | 'good' | 'warn' | 'bad'
  tone?: 'blue' | 'green' | 'amber' | 'red'
  onClick?: () => void
  className?: string
}

export function KpiCard({
  icon, label, value, meta, metaTone = 'default',
  tone = 'blue', onClick, className,
}: KpiCardProps) {
  const cls = [
    styles.kpiCard,
    styles[`kpi_${tone}`],
    onClick ? styles.kpiClickable : '',
    className ?? '',
  ].filter(Boolean).join(' ')

  const metaCls =
    metaTone === 'good' ? styles.kpiMetaGood :
    metaTone === 'warn' ? styles.kpiMetaWarn :
    metaTone === 'bad'  ? styles.kpiMetaBad  :
    styles.kpiMeta

  return (
    <article
      className={cls}
      onClick={onClick}
      role={onClick ? 'button' : undefined}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={onClick ? (e) => { if (e.key === 'Enter') onClick() } : undefined}
    >
      <div className={styles.kpiLabel}>
        {icon && <span className={styles.kpiLabelIcon}>{icon}</span>}
        {label}
      </div>
      <strong className={styles.kpiValue}>{value}</strong>
      {meta && <span className={metaCls}>{meta}</span>}
    </article>
  )
}

// ── Panel ────────────────────────────────────────────────────────────────────
interface PanelProps {
  eyebrow?: string
  title?: string
  subtitle?: string
  action?: React.ReactNode
  children: React.ReactNode
  className?: string
}

export function Panel({
  eyebrow, title, subtitle, action, children, className,
}: PanelProps) {
  return (
    <section className={[styles.panel, className ?? ''].join(' ')}>
      {(title || action) && (
        <header className={styles.panelHeader}>
          <div>
            {eyebrow && <span className={styles.panelEyebrow}>{eyebrow}</span>}
            {title && <h3 className={styles.panelTitle}>{title}</h3>}
            {subtitle && <p className={styles.panelSubtitle}>{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      <div className={styles.panelBody}>{children}</div>
    </section>
  )
}

// ── PageHeader ───────────────────────────────────────────────────────────────
interface PageHeaderProps {
  breadcrumb?: string
  title: string
  description?: string
  action?: React.ReactNode
}

export function PageHeader({
  breadcrumb, title, description, action,
}: PageHeaderProps) {
  return (
    <div className={styles.pageHeader}>
      <div>
        {breadcrumb && <p className={styles.pageBreadcrumb}>{breadcrumb}</p>}
        <h1 className={styles.pageTitle}>{title}</h1>
        {description && <p className={styles.pageDesc}>{description}</p>}
      </div>
      {action && <div>{action}</div>}
    </div>
  )
}

// ── ProgressBar ──────────────────────────────────────────────────────────────
interface ProgressBarProps {
  value: number
  max?: number
  showLabel?: boolean
  colour?: string
  className?: string
}

export function ProgressBar({
  value, max = 100, showLabel = true, colour, className,
}: ProgressBarProps) {
  const pct = Math.min(100, (value / max) * 100)
  const fill = colour ?? (
    pct >= 100 ? 'var(--color-red)' :
    pct >= 80  ? 'var(--color-amber)' :
                 'var(--color-primary)'
  )
  return (
    <div className={[styles.progressWrap, className ?? ''].join(' ')}>
      <div className={styles.progressTrack}>
        <div className={styles.progressFill} style={{ width: `${pct}%`, background: fill }} />
      </div>
      {showLabel && <span className={styles.progressLabel}>{pct.toFixed(0)}%</span>}
    </div>
  )
}

// ── EmptyState ───────────────────────────────────────────────────────────────
interface EmptyStateProps {
  icon?: React.ReactNode
  title: string
  description?: string
  action?: React.ReactNode
  variant?: 'default' | 'dashed'
}

export function EmptyState({
  icon, title, description, action, variant = 'default',
}: EmptyStateProps) {
  const cls = variant === 'dashed' ? styles.emptyDashed : styles.emptyState
  return (
    <div className={cls}>
      {icon && <div className={styles.emptyIcon}>{icon}</div>}
      <div>
        <h3 className={styles.emptyTitle}>{title}</h3>
        {description && <p className={styles.emptyDesc}>{description}</p>}
        {action && <div className={styles.emptyAction}>{action}</div>}
      </div>
    </div>
  )
}
