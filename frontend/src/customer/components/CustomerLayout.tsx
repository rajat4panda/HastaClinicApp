/**
 * CustomerLayout — Crest enterprise edition.
 *
 * Shared shell for every customer page (except login and the standalone
 * booking wizard). Mirrors the staff AppLayout pattern:
 *   • Light sidebar (was warm cream) — enterprise standard
 *   • Crest blue active state (was gold + monsoon)
 *   • Slate-toned background — same --color-bg as staff app
 *   • Inter throughout, no Fraunces
 *   • Tighter type scale, hairline borders, refined shadows
 *
 * Mobile retains the same 5-tab bottom nav pattern (it's the right pattern
 * for mobile regardless of brand voice).
 *
 * Behavior preserved unchanged:
 *   • Logout flow + token rotation
 *   • Active route detection
 *   • Toast provider boundary
 *   • Mobile top bar with deepest matching nav item as breadcrumb
 */
import { useEffect, useState } from 'react'
import { Outlet, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { useCustomerAuthStore } from '@/customer/auth/customerAuthStore'
import customerApi from '@/customer/lib/customerApi'
import { ToastProvider } from '@/customer/components/ui'
import {
  Home,
  Sparkles,
  Calendar,
  Receipt,
  User,
  Wallet,
  LogOut,
} from 'lucide-react'
import type { ReactNode } from 'react'

// ── Nav structure ─────────────────────────────────────────────────────────────
interface NavItem {
  to:    string
  label: string
  icon:  React.ComponentType<{ size?: number; strokeWidth?: number }>
}

const NAV: NavItem[] = [
  { to: '/customer/home',         label: 'Home',         icon: Home },
  { to: '/customer/services',     label: 'Services',     icon: Sparkles },
  { to: '/customer/appointments', label: 'Appointments', icon: Calendar },
  { to: '/customer/invoices',     label: 'Billing',      icon: Receipt },
  { to: '/customer/wallet',       label: 'Wallet',       icon: Wallet },
  { to: '/customer/profile',      label: 'Profile',      icon: User },
]

// ── Helpers ───────────────────────────────────────────────────────────────────
function initials(name: string | null | undefined, phone: string | null | undefined): string {
  if (name) return name.split(' ').filter(Boolean).slice(0, 2).map(w => w[0]!.toUpperCase()).join('')
  if (phone) return phone.slice(-2)
  return 'H'
}

function useIsNavActive(to: string): boolean {
  const { pathname } = useLocation()
  if (to === '/customer/home') return pathname === '/customer/home'
  return pathname === to || pathname.startsWith(`${to}/`)
}

// ─────────────────────────────────────────────────────────────────────────────
//   Branch bootstrap
//
//   The customer-facing app keys every catalog query off `hasta_branch_id` in
//   localStorage. This bootstrap:
//
//     1. Always fetches /branches to learn what's actually active
//     2. If localStorage already has a value AND that UUID matches one of the
//        active branches → keep it (no flicker)
//     3. Otherwise → pick the first active branch and store it
//     4. If /branches returns empty → fall back to VITE_DEFAULT_BRANCH_ID
//     5. If everything fails → show a recoverable error
//
//   The validation step (2) is critical: without it, a stale UUID from a
//   prior deployment could silently break every catalogue query because the
//   backend filter `branch_id = X` would never match anything.
// ─────────────────────────────────────────────────────────────────────────────
function useBranchBootstrap(): { ready: boolean; error: string | null } {
  const [ready, setReady] = useState<boolean>(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false

    customerApi
      .get<{ id: string }[]>('/branches')
      .then(r => {
        if (cancelled) return

        const active = Array.isArray(r.data) ? r.data : []
        const stored = localStorage.getItem('hasta_branch_id')

        if (active.length > 0) {
          // Pick the stored branch only if it's still active; otherwise
          // overwrite with the first active branch.
          const storedIsValid = stored && active.some(b => b.id === stored)
          const chosen = storedIsValid ? stored! : active[0].id
          if (chosen !== stored) {
            localStorage.setItem('hasta_branch_id', chosen)
          }
          setReady(true)
          return
        }

        // No active branches in the response — try env fallback.
        const fb = (import.meta as any).env?.VITE_DEFAULT_BRANCH_ID || ''
        if (fb) {
          localStorage.setItem('hasta_branch_id', fb)
          setReady(true)
        } else {
          setError('No active branches available. Please contact support.')
        }
      })
      .catch(() => {
        if (cancelled) return
        // Network or server failure — only fall through to a stored value if
        // we have one; otherwise fall back to env default; otherwise error.
        const stored = localStorage.getItem('hasta_branch_id')
        const fb = (import.meta as any).env?.VITE_DEFAULT_BRANCH_ID || ''
        if (stored) {
          setReady(true)
        } else if (fb) {
          localStorage.setItem('hasta_branch_id', fb)
          setReady(true)
        } else {
          setError("Couldn't reach the server. Please refresh.")
        }
      })

    return () => { cancelled = true }
  }, [])

  return { ready, error }
}

function BranchBootstrapGate({ ready, error }: { ready: boolean; error: string | null }) {
  if (ready) return null
  return (
    <div
      style={{
        minHeight:      '60vh',
        display:        'flex',
        alignItems:     'center',
        justifyContent: 'center',
        padding:        '40px 20px',
      }}
    >
      <div style={{ textAlign: 'center', maxWidth: 360 }}>
        {error ? (
          <>
            <div
              style={{
                fontSize:      14,
                fontWeight:    600,
                color:         'var(--ink-900)',
                marginBottom:  6,
              }}
            >
              Something went wrong
            </div>
            <div
              style={{
                fontSize:   13,
                lineHeight: 1.5,
                color:      'var(--ink-500)',
              }}
            >
              {error}
            </div>
          </>
        ) : (
          <div
            aria-busy
            style={{
              width:        18,
              height:       18,
              margin:       '0 auto',
              borderRadius: '50%',
              border:       '2px solid var(--color-border)',
              borderTopColor: 'var(--mon-700)',
              animation:    'hasta-bootstrap-spin 0.7s linear infinite',
            }}
          />
        )}
      </div>
      <style>{`
        @keyframes hasta-bootstrap-spin {
          to { transform: rotate(360deg); }
        }
      `}</style>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
//   Layout
// ─────────────────────────────────────────────────────────────────────────────

export default function CustomerLayout() {
  const { ready, error } = useBranchBootstrap()
  return (
    <div
      className="min-h-screen"
      style={{
        background: 'var(--color-bg)',
        fontFamily: 'var(--font-sans)',
        color: 'var(--ink-900)',
      }}
    >
      <ToastProvider>
        {/* Desktop sidebar */}
        <DesktopSidebar />

        {/* Main content column */}
        <div className="lg:ml-[var(--sidebar-width)]">
          <MobileTopBar />
          <main className="pb-28 lg:pb-10">
            {ready
              ? <Outlet />
              : <BranchBootstrapGate ready={ready} error={error} />}
          </main>
        </div>

        {/* Mobile bottom nav */}
        <MobileBottomNav />
      </ToastProvider>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
//   Desktop sidebar
// ─────────────────────────────────────────────────────────────────────────────

function DesktopSidebar() {
  const { customer, clearAuth } = useCustomerAuthStore()
  const navigate = useNavigate()

  const handleLogout = async () => {
    try {
      const refresh = localStorage.getItem('hasta_customer_refresh')
      if (refresh) await customerApi.post('/auth/logout', { refresh_token: refresh })
    } finally {
      clearAuth()
      navigate('/customer/login', { replace: true })
    }
  }

  return (
    <aside
      className="hidden lg:flex fixed top-0 left-0 bottom-0 flex-col"
      style={{
        width: 'var(--sidebar-width)',
        background: '#fff',
        borderRight: '1px solid var(--color-border)',
      }}
    >
      {/* Brand mark — H tile + wordmark */}
      <div
        className="flex items-center gap-2.5 px-5"
        style={{
          height: 'var(--topbar-height)',
          borderBottom: '1px solid var(--color-border)',
        }}
      >
        <div
          className="w-8 h-8 rounded-[8px] flex items-center justify-center shrink-0"
          style={{
            background: 'var(--mon-700)',
            color: '#fff',
            fontSize: '14px',
            fontWeight: 600,
            letterSpacing: '-0.01em',
          }}
        >
          H
        </div>
        <div className="leading-none min-w-0">
          <p
            className="truncate"
            style={{
              fontSize: '14px',
              fontWeight: 600,
              color: 'var(--ink-900)',
              letterSpacing: '-0.005em',
            }}
          >
            HASTA
          </p>
          <p
            className="mt-1 truncate"
            style={{
              fontSize: '10px',
              color: 'var(--ink-400)',
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              fontWeight: 500,
            }}
          >
            Patient Portal
          </p>
        </div>
      </div>

      {/* Section label */}
      <div
        className="px-5 mb-1.5 mt-6"
        style={{
          fontSize: '10px',
          fontWeight: 500,
          letterSpacing: '0.14em',
          color: 'var(--ink-400)',
          textTransform: 'uppercase',
        }}
      >
        Menu
      </div>

      {/* Nav */}
      <nav className="px-3 flex-1 space-y-0.5">
        {NAV.map(item => <SidebarItem key={item.to} item={item} />)}
      </nav>

      {/* Account footer */}
      <div
        className="px-3 pb-4 pt-3"
        style={{ borderTop: '1px solid var(--color-border)' }}
      >
        <div className="flex items-center gap-3 px-2.5 py-2">
          <div
            className="w-8 h-8 rounded-full flex items-center justify-center shrink-0"
            style={{
              background: 'var(--mon-700)',
              color: '#fff',
              fontSize: '11px',
              fontWeight: 600,
              letterSpacing: '0.02em',
            }}
          >
            {initials(customer?.full_name, customer?.phone)}
          </div>
          <div className="min-w-0 flex-1">
            <p
              className="truncate"
              style={{
                fontSize: '13px',
                fontWeight: 500,
                color: 'var(--ink-900)',
                letterSpacing: '-0.005em',
              }}
            >
              {customer?.full_name || 'Guest'}
            </p>
            <p
              className="truncate mt-0.5"
              style={{
                fontSize: '11px',
                color: 'var(--ink-400)',
                fontFamily: 'var(--font-mono)',
              }}
            >
              +91 {customer?.phone}
            </p>
          </div>
          <button
            onClick={handleLogout}
            title="Sign out"
            className="p-1.5 rounded-md transition-colors"
            style={{ color: 'var(--ink-400)' }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = 'var(--linen-200)'
              e.currentTarget.style.color      = 'var(--ink-700)'
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = 'transparent'
              e.currentTarget.style.color      = 'var(--ink-400)'
            }}
          >
            <LogOut size={15} strokeWidth={1.75} />
          </button>
        </div>
      </div>
    </aside>
  )
}

function SidebarItem({ item }: { item: NavItem }) {
  const { to, label, icon: Icon } = item
  const isActive = useIsNavActive(to)
  return (
    <NavLink
      to={to}
      className="flex items-center gap-2.5 px-3 py-2 rounded-[8px] transition-colors"
      style={{
        fontSize: '13px',
        fontWeight: isActive ? 500 : 400,
        letterSpacing: '-0.005em',
        color:      isActive ? 'var(--mon-700)' : 'var(--ink-600)',
        background: isActive ? 'var(--mon-50)'  : 'transparent',
      }}
      onMouseEnter={(e) => {
        if (!isActive) {
          e.currentTarget.style.background = 'var(--linen-100)'
          e.currentTarget.style.color      = 'var(--ink-900)'
        }
      }}
      onMouseLeave={(e) => {
        if (!isActive) {
          e.currentTarget.style.background = 'transparent'
          e.currentTarget.style.color      = 'var(--ink-600)'
        }
      }}
    >
      <Icon
        size={16}
        strokeWidth={1.75}
      />
      {label}
    </NavLink>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
//   Mobile top bar
// ─────────────────────────────────────────────────────────────────────────────

function MobileTopBar() {
  const { customer } = useCustomerAuthStore()
  const { pathname } = useLocation()
  const navigate = useNavigate()

  const current = NAV.find(n =>
    n.to === '/customer/home'
      ? pathname === '/customer/home'
      : pathname === n.to || pathname.startsWith(`${n.to}/`),
  )
  const title = current?.label ?? 'HASTA'

  return (
    <header
      className="lg:hidden sticky top-0 z-30"
      style={{
        background: 'rgba(255, 255, 255, 0.92)',
        borderBottom: '1px solid var(--color-border)',
        backdropFilter: 'saturate(150%) blur(12px)',
        WebkitBackdropFilter: 'saturate(150%) blur(12px)',
      }}
    >
      <div
        className="flex items-center justify-between px-4"
        style={{ height: 'var(--topbar-height)' }}
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <div
            className="w-8 h-8 rounded-[8px] flex items-center justify-center shrink-0"
            style={{
              background: 'var(--mon-700)',
              color: '#fff',
              fontSize: '14px',
              fontWeight: 600,
              letterSpacing: '-0.01em',
            }}
          >
            H
          </div>
          <div className="leading-none min-w-0">
            <p
              className="truncate"
              style={{
                fontSize: '15px',
                fontWeight: 600,
                color: 'var(--ink-900)',
                letterSpacing: '-0.01em',
              }}
            >
              {title}
            </p>
            <p
              className="mt-0.5 truncate"
              style={{
                fontSize: '9.5px',
                color: 'var(--ink-400)',
                letterSpacing: '0.16em',
                textTransform: 'uppercase',
                fontWeight: 500,
              }}
            >
              Patient Portal
            </p>
          </div>
        </div>
        <button
          onClick={() => navigate('/customer/profile')}
          className="w-8 h-8 rounded-full flex items-center justify-center shrink-0"
          style={{
            background: 'var(--mon-700)',
            color: '#fff',
            fontSize: '11px',
            fontWeight: 600,
            letterSpacing: '0.02em',
          }}
          aria-label="Profile"
        >
          {initials(customer?.full_name, customer?.phone)}
        </button>
      </div>
    </header>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
//   Mobile bottom nav
// ─────────────────────────────────────────────────────────────────────────────

function MobileBottomNav() {
  return (
    <nav
      className="lg:hidden fixed bottom-0 left-0 right-0 z-30 c-safe-bottom"
      style={{
        background: 'rgba(255, 255, 255, 0.94)',
        borderTop: '1px solid var(--color-border)',
        backdropFilter: 'saturate(150%) blur(14px)',
        WebkitBackdropFilter: 'saturate(150%) blur(14px)',
      }}
    >
      <ul className="flex items-stretch justify-around px-1 pt-1.5 pb-1">
        {NAV.map(item => (
          <li key={item.to} className="flex-1">
            <BottomNavItem item={item} />
          </li>
        ))}
      </ul>
    </nav>
  )
}

function BottomNavItem({ item }: { item: NavItem }) {
  const { to, label, icon: Icon } = item
  const isActive = useIsNavActive(to)
  return (
    <NavLink
      to={to}
      className="flex flex-col items-center justify-center gap-1 py-1.5 rounded-md transition-colors"
      style={{
        color: isActive ? 'var(--mon-700)' : 'var(--ink-400)',
      }}
    >
      <Icon
        size={19}
        strokeWidth={isActive ? 2 : 1.6}
      />
      <span
        style={{
          fontSize: '10px',
          fontWeight: isActive ? 600 : 500,
          letterSpacing: '0.02em',
        }}
      >
        {label}
      </span>
    </NavLink>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
//   Page header helper — consumed by individual pages
// ─────────────────────────────────────────────────────────────────────────────

export function Page({
  title,
  subtitle,
  action,
  children,
}: {
  title:    string
  subtitle?: string
  action?:   ReactNode
  children:  ReactNode
}) {
  return (
    <div
      className="mx-auto px-5 lg:px-8 pt-6 lg:pt-8"
      style={{ maxWidth: 'var(--content-max-width)' }}
    >
      <div className="flex items-start justify-between gap-4 mb-6 lg:mb-8">
        <div className="min-w-0">
          <h1
            className="leading-tight"
            style={{
              fontSize: '26px',
              fontWeight: 600,
              color: 'var(--ink-900)',
              letterSpacing: '-0.02em',
            }}
          >
            {title}
          </h1>
          {subtitle && (
            <p
              className="mt-1.5"
              style={{
                fontSize: '13px',
                color: 'var(--ink-500)',
                lineHeight: 1.5,
              }}
            >
              {subtitle}
            </p>
          )}
        </div>
        {action && <div className="shrink-0">{action}</div>}
      </div>
      {children}
    </div>
  )
}
