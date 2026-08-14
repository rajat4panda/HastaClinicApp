/**
 * HASTA — TopBar ("Aperture" console edition)                          S33-UI
 *
 * Changes:
 *   • The breadcrumb is anchored by a clickable home tile that returns to the
 *     dashboard — the trail now starts somewhere you can actually go, instead
 *     of being decorative text.
 *   • A menu button appears below 900px to open the sidebar drawer.
 *   • Route → section/title map extended so the newer routes (leads, quotes,
 *     memberships, marketing, settings/*, recommendations) stop falling
 *     through to "Workspace / Overview".
 *
 * Preserved: BranchSwitcher wiring, SearchCommand, dark-mode toggle, user chip.
 */
import { useLocation, useNavigate } from 'react-router-dom'
import { Bell, Sun, Moon, House, PanelLeftOpen } from 'lucide-react'
import { useAuthStore } from '@/stores/authStore'
import { useUiStore } from '@/stores/uiStore'
import { BranchSwitcher } from '@/components/layout/BranchSwitcher'
import SearchCommand from '@/components/layout/SearchCommand'
import type { UserRole } from '@/types'
import styles from './TopBar.module.css'

// ── Page meta from URL ────────────────────────────────────────────────────────
function getPageMeta(pathname: string): { section: string; title: string } {
  // Strip leading slash, drop UUID-looking path segments
  const parts = pathname.split('/').filter(Boolean).filter(p => !/^[0-9a-f-]{36}$/i.test(p))
  const root = parts[0] ?? 'dashboard'

  const FRONT_DESK  = ['dashboard', 'appointments', 'queue', 'patients']
  const CLINICAL    = ['clinical', 'dental-courses']
  const SALES       = ['leads', 'quotes', 'memberships', 'packages', 'wallet']
  const BILLING     = ['pos', 'invoices', 'payments', 'reconciliation']
  const OPERATIONS  = ['inventory']
  const MARKETING   = ['marketing', 'ad-attribution', 'recommendations-performance']
  const FINANCE     = ['reports', 'accounting']

  let section = 'Workspace'
  if (FRONT_DESK.includes(root))       section = 'Front Desk'
  else if (CLINICAL.includes(root))    section = 'Clinical'
  else if (SALES.includes(root))       section = 'Sales'
  else if (BILLING.includes(root))     section = 'Billing'
  else if (OPERATIONS.includes(root))  section = 'Operations'
  else if (MARKETING.includes(root))   section = 'Marketing'
  else if (FINANCE.includes(root))     section = 'Finance & Reports'
  else if (root === 'settings')        section = 'Administration'

  const TITLE: Record<string, string> = {
    dashboard:        'Dashboard',
    appointments:     'Appointments',
    queue:            'Queue Board',
    patients:         parts.length > 1 ? 'Patient detail' : 'Patients',
    clinical:         'Clinical Notes',
    'dental-courses': 'Dental Courses',
    leads:            parts.length > 1 ? 'Lead detail' : 'Leads',
    quotes:           parts.length > 1 ? 'Quote detail' : 'Quotes',
    memberships:      'Memberships',
    packages:         'Packages',
    wallet:           'Wallet',
    pos:              'Point of Sale',
    invoices:         'Invoices',
    payments:         'Payments',
    reconciliation:   'Reconciliation',
    inventory:        'Inventory',
    marketing:        'Marketing',
    'ad-attribution': 'Ad Attribution',
    'recommendations-performance': 'Recommendations',
    reports:          'Reports',
    accounting:       'Accounting',
  }

  // Settings hub — name the specific sub-page when there is one.
  const SETTINGS_TITLE: Record<string, string> = {
    branches:         'Branches',
    staff:            'Staff',
    rooms:            'Rooms & Equipment',
    services:         'Services',
    incentives:       'Incentives',
    communications:   'Communications',
    zoho:             'Zoho Books',
    'ad-accounts':    'Ad Accounts',
    automation:       'Automation Rules',
    'lead-allocation':'Lead Allocation',
  }
  if (root === 'settings') {
    return { section, title: SETTINGS_TITLE[parts[1] ?? ''] ?? 'Settings' }
  }

  return { section, title: TITLE[root] ?? 'Overview' }
}

const ROLE_LABELS: Record<UserRole, string> = {
  FRONT_DESK:    'Front Desk',
  DOCTOR:        'Doctor',
  CASHIER:       'Cashier',
  INVENTORY_MGR: 'Inventory',
  BRANCH_MGR:    'Branch Manager',
  SUPER_ADMIN:   'Super Admin',
}

// ── Component ─────────────────────────────────────────────────────────────────
interface Props {
  dark: boolean
  toggleDark: () => void
}

export function TopBar({ dark, toggleDark }: Props) {
  const { user }  = useAuthStore()
  const setSidebar = useUiStore(s => s.setSidebar)
  const role      = user?.role as UserRole | undefined
  const location  = useLocation()
  const navigate  = useNavigate()
  const { section, title } = getPageMeta(location.pathname)
  const initial   = user?.full_name?.charAt(0).toUpperCase() ?? '?'

  return (
    <header className={styles.topbar}>
      {/* ── Left: drawer trigger + breadcrumb ────────────────────────────── */}
      <div className={styles.left}>
        <button
          className={styles.menuButton}
          onClick={() => setSidebar(true)}
          aria-label="Open navigation"
        >
          <PanelLeftOpen size={16} strokeWidth={1.75} />
        </button>

        <nav className={styles.breadcrumb} aria-label="Breadcrumb">
          <button
            className={styles.breadcrumbHome}
            onClick={() => navigate('/dashboard')}
            title="Go to dashboard"
            aria-label="Go to dashboard"
          >
            <House size={14} strokeWidth={1.75} />
          </button>
          <span className={styles.breadcrumbSection}>{section}</span>
          <span className={styles.breadcrumbSep} aria-hidden>/</span>
          <span className={styles.breadcrumbTitle} aria-current="page">{title}</span>
        </nav>
      </div>

      {/* ── Right: actions ──────────────────────────────────────────────── */}
      <div className={styles.actions}>
        {/* Search box (⌘K) — anchored command dropdown */}
        <SearchCommand />

        {/* BranchSwitcher (super-admin only) */}
        <BranchSwitcher />

        {/* Notifications */}
        <button
          className={styles.iconButton}
          title="Notifications"
          aria-label="Notifications"
        >
          <Bell size={16} strokeWidth={1.75} />
        </button>

        {/* Dark mode toggle */}
        <button
          className={styles.iconButton}
          onClick={toggleDark}
          title={dark ? 'Switch to light mode' : 'Switch to dark mode'}
          aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}
          aria-pressed={dark}
        >
          {dark
            ? <Sun  size={16} strokeWidth={1.75} />
            : <Moon size={16} strokeWidth={1.75} />}
        </button>

        {/* Hairline divider */}
        {user && <div className={styles.divider} />}

        {/* User chip */}
        {user && (
          <div className={styles.userChip}>
            <div className={styles.userInfo}>
              <span className={styles.userName}>{user.full_name}</span>
              <span className={styles.userRole}>
                {role ? ROLE_LABELS[role] : 'User'}
              </span>
            </div>
            <div className={styles.avatar}>{initial}</div>
          </div>
        )}
      </div>
    </header>
  )
}
