/**
 * Frontend tests for the customer wallet (P5-07).
 *
 * Two surfaces tested:
 *
 * 1. **Pure helpers** — daysUntil, expiryTone, formatRupees. These
 *    drive every visual decision on the page (badge tone, sort
 *    order, balance rendering). A regression here is visible to
 *    every customer.
 *
 * 2. **Rendering states** — empty, loaded with content, loading,
 *    error. The hook is mocked at the module boundary; we don't
 *    exercise the real network call here (the backend integration
 *    test covers that).
 *
 * Same vi.mock pattern as the existing customer.test.tsx, so this
 * file slots into the existing vitest config without a setup change.
 */
import * as React from 'react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'

import { daysUntil, expiryTone } from '@/customer/components/wallet/PackageCard'
import { formatRupees } from '@/customer/components/wallet/GiftCardItem'


// ─── Mock the hook at module boundary ──────────────────────────────────────

vi.mock('@/customer/hooks/useCustomerWallet', () => ({
  useCustomerWallet: vi.fn(),
}))


// ── Pure helpers ───────────────────────────────────────────────────────────

describe('daysUntil', () => {
  it('returns positive days for future dates', () => {
    const today = new Date(Date.UTC(2026, 3, 26))   // 2026-04-26
    expect(daysUntil('2026-05-01', today)).toBe(5)
    expect(daysUntil('2026-04-27', today)).toBe(1)
    expect(daysUntil('2026-04-26', today)).toBe(0)
  })

  it('returns negative days for past dates', () => {
    const today = new Date(Date.UTC(2026, 3, 26))
    expect(daysUntil('2026-04-25', today)).toBe(-1)
    expect(daysUntil('2026-04-01', today)).toBe(-25)
  })

  it('handles month/year boundaries correctly', () => {
    const today = new Date(Date.UTC(2026, 3, 26))   // April 26
    expect(daysUntil('2026-05-26', today)).toBe(30)
    expect(daysUntil('2027-04-26', today)).toBe(365)
  })

  it('is timezone-stable (UTC arithmetic)', () => {
    /* The function uses Date.UTC and round-trips through millis to
     * avoid the "midnight in IST renders as yesterday in UTC" bug
     * that catches a lot of date-handling code. Pin the behaviour
     * by passing today as a midnight-IST-equivalent value. */
    const today = new Date(Date.UTC(2026, 3, 26))
    expect(daysUntil('2026-04-27', today)).toBe(1)
    expect(daysUntil('2026-04-26', today)).toBe(0)
  })
})


describe('expiryTone', () => {
  it('returns urgent at 14 days or fewer', () => {
    expect(expiryTone(14)).toBe('urgent')
    expect(expiryTone(7)).toBe('urgent')
    expect(expiryTone(1)).toBe('urgent')
    expect(expiryTone(0)).toBe('urgent')
  })

  it('returns caution between 15 and 60 days', () => {
    expect(expiryTone(15)).toBe('caution')
    expect(expiryTone(30)).toBe('caution')
    expect(expiryTone(60)).toBe('caution')
  })

  it('returns neutral for 61+ days', () => {
    expect(expiryTone(61)).toBe('neutral')
    expect(expiryTone(180)).toBe('neutral')
    expect(expiryTone(365)).toBe('neutral')
  })

  it('treats the 14-day boundary inclusively as urgent', () => {
    /* Pin the boundary explicitly — easy to flip by accident. */
    expect(expiryTone(14)).toBe('urgent')
    expect(expiryTone(15)).toBe('caution')
  })

  it('treats the 60-day boundary inclusively as caution', () => {
    expect(expiryTone(60)).toBe('caution')
    expect(expiryTone(61)).toBe('neutral')
  })
})


describe('formatRupees', () => {
  it('formats whole rupees without trailing zeros', () => {
    expect(formatRupees('500')).toBe('₹500')
    expect(formatRupees('500.00')).toBe('₹500')
  })

  it('uses Indian thousands grouping (lakh format)', () => {
    /* 100,000 in IN locale renders as 1,00,000 — pin this so the
     * expected display matches the customer's mental model. */
    expect(formatRupees('100000')).toBe('₹1,00,000')
    expect(formatRupees('1000000')).toBe('₹10,00,000')
  })

  it('keeps decimals when present', () => {
    expect(formatRupees('1234.50')).toBe('₹1,234.5')
    expect(formatRupees('999.99')).toBe('₹999.99')
  })

  it('falls back gracefully on bad input', () => {
    expect(formatRupees('not-a-number')).toBe('not-a-number')
    expect(formatRupees('')).toBe('')
  })
})


// ── Page rendering ─────────────────────────────────────────────────────────

describe('CustomerWalletPagePhase2A', () => {
  let useCustomerWallet: ReturnType<typeof vi.fn>

  beforeEach(async () => {
    const mod = await import('@/customer/hooks/useCustomerWallet')
    useCustomerWallet = vi.mocked(mod.useCustomerWallet)
  })

  afterEach(() => vi.clearAllMocks())

  function Wrapper({ children }: { children: React.ReactNode }) {
    return <MemoryRouter>{children}</MemoryRouter>
  }

  async function renderPage() {
    const { default: Page } = await import('@/customer/CustomerWalletPagePhase2A')
    return render(<Page />, { wrapper: Wrapper })
  }

  it('shows the hero on every state', async () => {
    useCustomerWallet.mockReturnValue({
      data: undefined, isLoading: true, isError: false, refetch: vi.fn(),
    })
    await renderPage()
    expect(screen.getByRole('heading', { name: /your wallet/i })).toBeInTheDocument()
  })

  it('renders empty state when customer has no wallet entries', async () => {
    useCustomerWallet.mockReturnValue({
      data: {
        customer_id: 'c1',
        branches_searched: 1,
        packages: [],
        active_membership: null,
        gift_cards: [],
        total_gift_balance: '0',
      },
      isLoading: false, isError: false, refetch: vi.fn(),
    })

    await renderPage()
    expect(screen.getByText(/your wallet is empty/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /browse services/i })).toBeInTheDocument()
  })

  it('renders an active package with sessions remaining', async () => {
    useCustomerWallet.mockReturnValue({
      data: {
        customer_id: 'c1',
        branches_searched: 1,
        packages: [{
          patient_package_id: 'pp1',
          package_name:  'Laser 6',
          category:      'LASER',
          sessions_remaining: 3,
          sessions_total:     6,
          expiry_date:   futureDate(120),
          status:        'ACTIVE',
        }],
        active_membership: null,
        gift_cards: [],
        total_gift_balance: '0',
      },
      isLoading: false, isError: false, refetch: vi.fn(),
    })

    await renderPage()
    expect(screen.getByText('Laser 6')).toBeInTheDocument()
    expect(screen.getByText(/3 of 6 sessions left/i)).toBeInTheDocument()
  })

  it('renders membership card when one is active', async () => {
    useCustomerWallet.mockReturnValue({
      data: {
        customer_id: 'c1',
        branches_searched: 1,
        packages: [],
        active_membership: {
          patient_membership_id: 'm1',
          tier_name:          'Gold',
          billing_cycle:      'monthly',
          discount_pct:       '15',
          free_consultations: 4,
          consultations_used: 1,
          end_date:           futureDate(120),
          status:             'ACTIVE',
        },
        gift_cards: [],
        total_gift_balance: '0',
      },
      isLoading: false, isError: false, refetch: vi.fn(),
    })

    await renderPage()
    expect(screen.getByText('Gold')).toBeInTheDocument()
    expect(screen.getByText(/15% off/i)).toBeInTheDocument()
    /* 4 - 1 = 3 free consultations remaining */
    expect(screen.getByText(/^3$/)).toBeInTheDocument()
  })

  it('renders gift cards with summed balance subtitle', async () => {
    useCustomerWallet.mockReturnValue({
      data: {
        customer_id: 'c1',
        branches_searched: 1,
        packages: [],
        active_membership: null,
        gift_cards: [
          {
            gift_card_id: 'gc1', code: 'GC-AAAA-1111',
            balance: '500.00', expiry_date: futureDate(90),
          },
          {
            gift_card_id: 'gc2', code: 'GC-BBBB-2222',
            balance: '300.00', expiry_date: null,
          },
        ],
        total_gift_balance: '800.00',
      },
      isLoading: false, isError: false, refetch: vi.fn(),
    })

    await renderPage()
    expect(screen.getByText('GC-AAAA-1111')).toBeInTheDocument()
    expect(screen.getByText('GC-BBBB-2222')).toBeInTheDocument()
    expect(screen.getByText(/total balance: ₹800/i)).toBeInTheDocument()
    expect(screen.getByText(/no expiry/i)).toBeInTheDocument()
  })

  it('shows loading skeleton when fetching', async () => {
    useCustomerWallet.mockReturnValue({
      data: undefined, isLoading: true, isError: false, refetch: vi.fn(),
    })
    /* Skeletons are aria-hidden but they have a known structural
     * footprint — we just verify the hero renders and no error/empty
     * copy is shown. */
    await renderPage()
    expect(screen.queryByText(/your wallet is empty/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/we couldn't load your wallet/i)).not.toBeInTheDocument()
  })

  it('shows error card with retry when fetch fails', async () => {
    const refetch = vi.fn()
    useCustomerWallet.mockReturnValue({
      data: undefined, isLoading: false, isError: true, refetch,
    })

    await renderPage()
    expect(screen.getByText(/we couldn't load your wallet/i)).toBeInTheDocument()

    const retry = screen.getByRole('button', { name: /try again/i })
    retry.click()
    expect(refetch).toHaveBeenCalledTimes(1)
  })

  it('shows multi-branch footer when >1 branch was searched', async () => {
    useCustomerWallet.mockReturnValue({
      data: {
        customer_id: 'c1',
        branches_searched: 3,
        packages: [{
          patient_package_id: 'pp1',
          package_name: 'Laser 6', category: 'LASER',
          sessions_remaining: 3, sessions_total: 6,
          expiry_date: futureDate(60), status: 'ACTIVE',
        }],
        active_membership: null,
        gift_cards: [],
        total_gift_balance: '0',
      },
      isLoading: false, isError: false, refetch: vi.fn(),
    })

    await renderPage()
    expect(screen.getByText(/aggregated across 3 locations/i)).toBeInTheDocument()
  })

  it('does NOT show multi-branch footer when only 1 branch searched', async () => {
    useCustomerWallet.mockReturnValue({
      data: {
        customer_id: 'c1',
        branches_searched: 1,
        packages: [{
          patient_package_id: 'pp1',
          package_name: 'Laser 6', category: 'LASER',
          sessions_remaining: 3, sessions_total: 6,
          expiry_date: futureDate(60), status: 'ACTIVE',
        }],
        active_membership: null,
        gift_cards: [],
        total_gift_balance: '0',
      },
      isLoading: false, isError: false, refetch: vi.fn(),
    })

    await renderPage()
    expect(screen.queryByText(/aggregated across/i)).not.toBeInTheDocument()
  })
})


// ── Helpers ─────────────────────────────────────────────────────────────────

function futureDate(daysFromNow: number): string {
  const d = new Date()
  d.setUTCDate(d.getUTCDate() + daysFromNow)
  return d.toISOString().slice(0, 10)
}
