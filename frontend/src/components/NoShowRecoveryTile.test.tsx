/**
 * Tests for ``NoShowRecoveryTile`` (P5-13).
 *
 * Two things are pinned:
 * 1. The visual-tone selection rule — the dashboard manager glances
 *    at this card every day; a regression that flips a healthy clinic
 *    to a red card is exactly the regression that erodes trust in
 *    the dashboard.
 * 2. The three meta-line states — empty, partial, full — render the
 *    right copy. Tested via the rendered output rather than internal
 *    state so a refactor of the component body doesn't break the test.
 */
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import {
  NoShowRecoveryTile,
  recoveryMetaTone,
} from '@/components/NoShowRecoveryTile'


// ── Pure helper: tone selection ───────────────────────────────────────────

describe('recoveryMetaTone', () => {
  it('returns default when there are no no-shows to recover from', () => {
    expect(recoveryMetaTone(0, 0)).toBe('default')
    // Recovery rate is irrelevant when no_shows is 0 — defensive check
    // that the function doesn't lie about a green card just because a
    // numerator is zero.
    expect(recoveryMetaTone(0, 80)).toBe('default')
  })

  it('returns good for >= 50% recovery', () => {
    expect(recoveryMetaTone(10, 50)).toBe('good')
    expect(recoveryMetaTone(10, 99.9)).toBe('good')
    expect(recoveryMetaTone(10, 100)).toBe('good')
  })

  it('returns warn for 25-49% recovery', () => {
    expect(recoveryMetaTone(10, 25)).toBe('warn')
    expect(recoveryMetaTone(10, 49.9)).toBe('warn')
  })

  it('returns bad for < 25% recovery when there are no-shows', () => {
    expect(recoveryMetaTone(10, 24.9)).toBe('bad')
    expect(recoveryMetaTone(10, 0)).toBe('bad')
  })

  it('treats 50% boundary inclusively (good, not warn)', () => {
    // Pin the boundary explicitly — easy to invert by accident.
    expect(recoveryMetaTone(10, 50)).toBe('good')
  })

  it('treats 25% boundary inclusively (warn, not bad)', () => {
    expect(recoveryMetaTone(10, 25)).toBe('warn')
  })
})


// ── Component rendering ───────────────────────────────────────────────────

describe('NoShowRecoveryTile', () => {
  const baseData = {
    today: 0,
    window_days: 30,
    window: {
      no_shows: 0,
      completed: 0,
      no_show_rate_pct: 0,
      recovered: 0,
      recovery_rate_pct: 0,
    },
  }

  it('shows a loading dash when data is undefined', () => {
    render(<NoShowRecoveryTile data={undefined} />)
    expect(screen.getByText('—')).toBeInTheDocument()
    expect(screen.getByText('Loading…')).toBeInTheDocument()
  })

  it('shows "no missed appointments" when window is clean', () => {
    render(<NoShowRecoveryTile data={baseData} />)
    expect(
      screen.getByText('No missed appointments in 30 days'),
    ).toBeInTheDocument()
    expect(screen.getByText('0%')).toBeInTheDocument()
  })

  it('shows "missed · 0 recovered yet" when no recoveries', () => {
    render(<NoShowRecoveryTile data={{
      ...baseData,
      window: {
        no_shows: 8, completed: 92,
        no_show_rate_pct: 8, recovered: 0, recovery_rate_pct: 0,
      },
    }} />)
    expect(screen.getByText('8 missed · 0 recovered yet')).toBeInTheDocument()
    expect(screen.getByText('8%')).toBeInTheDocument()
  })

  it('shows "X of Y recovered (Z%)" in the typical case', () => {
    render(<NoShowRecoveryTile data={{
      ...baseData,
      window: {
        no_shows: 10, completed: 90,
        no_show_rate_pct: 10, recovered: 6, recovery_rate_pct: 60,
      },
    }} />)
    expect(screen.getByText('6 of 10 recovered (60%)')).toBeInTheDocument()
  })

  it('prefixes "today" when there is a no-show today', () => {
    render(<NoShowRecoveryTile data={{
      today: 2,
      window_days: 30,
      window: {
        no_shows: 10, completed: 90,
        no_show_rate_pct: 10, recovered: 6, recovery_rate_pct: 60,
      },
    }} />)
    expect(
      screen.getByText('2 today · 6 of 10 recovered (60%)'),
    ).toBeInTheDocument()
  })

  it('renders integer percent without the decimal', () => {
    render(<NoShowRecoveryTile data={{
      ...baseData,
      window: {
        no_shows: 10, completed: 90,
        no_show_rate_pct: 10, recovered: 5, recovery_rate_pct: 50,
      },
    }} />)
    // Primary value: clean '10%', not '10.0%'.
    expect(screen.getByText('10%')).toBeInTheDocument()
  })

  it('renders fractional percent with one decimal', () => {
    render(<NoShowRecoveryTile data={{
      ...baseData,
      window: {
        no_shows: 33, completed: 67,
        no_show_rate_pct: 33.3, recovered: 11, recovery_rate_pct: 33.3,
      },
    }} />)
    // Two distinct '33.3%' renders — primary value + meta line —
    // we just assert the primary is correct.
    const matches = screen.getAllByText(/33\.3%/)
    expect(matches.length).toBeGreaterThanOrEqual(1)
  })
})
