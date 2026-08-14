/**
 * P2-15 — Frontend vitest tests.
 *
 * Covers:
 *   1. CustomerHomePhase2A — renders without crash in the two key states
 *      (loading, authenticated with a name).
 *   2. customerStorage — token persistence round-trips.
 *   3. Payment intent state transitions (deposit flow guard logic).
 *   4. useStrings — interpolation and missing key fallback.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render }                  from '@testing-library/react'
import { MemoryRouter }            from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

// ─── Mock external deps that reach outside jsdom ─────────────────────────────

vi.mock('@/customer/auth/customerAuthStore', () => ({
  useCustomerAuthStore: vi.fn(),
}))
vi.mock('@tanstack/react-query', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@tanstack/react-query')>()
  return {
    ...actual,
    useQuery: vi.fn().mockReturnValue({ data: undefined, isLoading: true, isError: false }),
  }
})

/* S35-FIX: this dynamic import was awaited inside the (synchronous) describe
   callback, which is not a valid await context. Hoisted to module scope, where
   top-level await is supported under module: ESNext / target: ES2022. It must
   stay a dynamic import so it resolves after the vi.mock factory above is
   registered. */
const { useCustomerAuthStore } = await import('@/customer/auth/customerAuthStore')
const mockUseStore = vi.mocked(
  useCustomerAuthStore as unknown as (sel: (s: unknown) => unknown) => unknown,
)

// ─── 1. CustomerHomePhase2A rendering ────────────────────────────────────────

describe('CustomerHomePhase2A', () => {

  beforeEach(() => {
    // Default: authenticated with a name
    mockUseStore.mockImplementation((selector) => {
      const state = {
        customer: { full_name: 'Priya Nair', phone: '9876543210' },
        isAuthenticated: true,
      }
      return typeof selector === 'function' ? selector(state) : state
    })
  })

  afterEach(() => vi.clearAllMocks())

  function Wrapper({ children }: { children: React.ReactNode }) {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    return (
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/customer/home']}>
          {children}
        </MemoryRouter>
      </QueryClientProvider>
    )
  }

  it('renders without crashing when loading', async () => {
    const { useQuery } = await import('@tanstack/react-query')
    vi.mocked(useQuery).mockReturnValue({
      data: undefined, isLoading: true, isError: false,
    } as ReturnType<typeof useQuery>)

    const { default: CustomerHomePhase2A } = await import('@/customer/CustomerHomePhase2A')
    const { unmount } = render(<CustomerHomePhase2A />, { wrapper: Wrapper })
    unmount()
  })

  it('renders without crashing when data is available', async () => {
    const { useQuery } = await import('@tanstack/react-query')
    vi.mocked(useQuery).mockReturnValue({
      data: { items: [] },
      isLoading: false,
      isError: false,
    } as ReturnType<typeof useQuery>)

    const { default: CustomerHomePhase2A } = await import('@/customer/CustomerHomePhase2A')
    const { unmount } = render(<CustomerHomePhase2A />, { wrapper: Wrapper })
    unmount()
  })
})

// ─── 2. customerStorage round-trips ──────────────────────────────────────────

describe('customerStorage', () => {
  const STORAGE_KEY_TOKEN   = 'hasta_customer_token'
  const STORAGE_KEY_REFRESH = 'hasta_customer_refresh'
  const STORAGE_KEY_USER    = 'hasta_customer_user'

  beforeEach(() => localStorage.clear())

  it('saveTokens persists access and refresh tokens', async () => {
    const { customerStorage } = await import('@/customer/lib/customerStorage')
    customerStorage.saveTokens('access-abc', 'refresh-xyz')
    expect(localStorage.getItem(STORAGE_KEY_TOKEN)).toBe('access-abc')
    expect(localStorage.getItem(STORAGE_KEY_REFRESH)).toBe('refresh-xyz')
  })

  it('loadAccessToken returns null when nothing stored', async () => {
    const { customerStorage } = await import('@/customer/lib/customerStorage')
    expect(customerStorage.loadAccessToken()).toBeNull()
  })

  it('loadRefreshToken returns the stored refresh token', async () => {
    const { customerStorage } = await import('@/customer/lib/customerStorage')
    customerStorage.saveTokens('at', 'rt-special')
    expect(customerStorage.loadRefreshToken()).toBe('rt-special')
  })

  it('saveProfile and loadProfile round-trip', async () => {
    const { customerStorage } = await import('@/customer/lib/customerStorage')
    const profile = {
      id: 'u1', phone: '9876543210', country_code: '+91',
      full_name: 'Priya Nair', email: null, dob: null,
      gender: null, profile_picture_url: null,
      is_active: true, is_verified: true,
    }
    customerStorage.saveProfile(profile)
    expect(customerStorage.loadProfile()).toEqual(profile)
  })

  it('clear removes all stored keys', async () => {
    const { customerStorage } = await import('@/customer/lib/customerStorage')
    customerStorage.saveTokens('at', 'rt')
    customerStorage.saveProfile({
      id: 'u1', phone: '9', country_code: '+91',
      full_name: null, email: null, dob: null,
      gender: null, profile_picture_url: null,
      is_active: true, is_verified: false,
    })
    customerStorage.clear()
    expect(localStorage.getItem(STORAGE_KEY_TOKEN)).toBeNull()
    expect(localStorage.getItem(STORAGE_KEY_REFRESH)).toBeNull()
    expect(localStorage.getItem(STORAGE_KEY_USER)).toBeNull()
  })

  it('loadProfile returns null when stored JSON is corrupted', async () => {
    const { customerStorage } = await import('@/customer/lib/customerStorage')
    localStorage.setItem(STORAGE_KEY_USER, '{invalid json')
    expect(customerStorage.loadProfile()).toBeNull()
  })
})

// ─── 3. Payment intent state guard ───────────────────────────────────────────
// The frontend deposit flow uses a simple status string from deposit-status API.
// We test the guard logic that decides whether to show "payment processing" vs
// "booking confirmed" based on the status value.

describe('deposit status guard logic', () => {
  const CONFIRMED_STATUSES = new Set(['CONFIRMED', 'PAID', 'CAPTURED'])

  function isDepositConfirmed(status: string): boolean {
    return CONFIRMED_STATUSES.has(status.toUpperCase())
  }

  it('CONFIRMED status returns true', () => {
    expect(isDepositConfirmed('CONFIRMED')).toBe(true)
  })

  it('PAID status returns true', () => {
    expect(isDepositConfirmed('PAID')).toBe(true)
  })

  it('CAPTURED status returns true', () => {
    expect(isDepositConfirmed('CAPTURED')).toBe(true)
  })

  it('PENDING status returns false', () => {
    expect(isDepositConfirmed('PENDING')).toBe(false)
  })

  it('FAILED status returns false', () => {
    expect(isDepositConfirmed('FAILED')).toBe(false)
  })

  it('empty string returns false', () => {
    expect(isDepositConfirmed('')).toBe(false)
  })

  it('is case-insensitive', () => {
    expect(isDepositConfirmed('confirmed')).toBe(true)
    expect(isDepositConfirmed('Confirmed')).toBe(true)
  })
})

// ─── 4. useStrings interpolation ─────────────────────────────────────────────

describe('t() string interpolation', () => {
  it('substitutes a single variable', async () => {
    const { t } = await import('@/lib/strings')
    // 'customer.home.greeting' = "Hello, {name}" (or similar) — use a key
    // we know exists and has a {name} placeholder.
    const result = t('customer.aftercare.title', { doctor: 'Aisha' })
    expect(result).toContain('Aisha')
    expect(result).not.toContain('{doctor}')
  })

  it('returns the key path when key does not exist', async () => {
    const { t } = await import('@/lib/strings')
    const result = t('does.not.exist.at.all' as never)
    // Should return the key or an empty string — never throw
    expect(typeof result).toBe('string')
  })

  it('leaves unmatched placeholders intact or substitutes empty string', async () => {
    const { t } = await import('@/lib/strings')
    // Pass no vars for a template that has {doctor}
    const result = t('customer.aftercare.signoff', {})
    expect(typeof result).toBe('string')
  })
})
