/**
 * HASTA — Sidebar ("Aperture" console edition)                         S33-UI
 *
 * Design changes:
 *   • Floating rounded panel (flex item, not `position: fixed`)
 *   • Active row is RAISED — white surface, hairline, soft shadow — against a
 *     quiet rail. The accent appears only on the active icon, so scanning the
 *     nav is a shape task rather than a colour task.
 *   • Live count chips on Appointments / Invoices / Inventory, fed from the
 *     dashboard analytics query — SAME query key as DashboardPage, so this
 *     shares the cache and issues no extra network requests
 *   • Rail footer carries a live clinic-flow widget (completed vs booked today)
 *   • Collapse control moved up beside the brand mark
 *
 * Preserved verbatim from the previous version:
 *   • Full nav structure and grouping
 *   • Role-based filtering with all Hasta UserRole values
 *   • Auth + logout mutation
 *   • UI store sidebar toggle wiring
 *
 * Nav grouping (unchanged — v3 settings consolidation):
 *   Overview · Front Desk · Clinical · Sales · Billing · Operations ·
 *   Marketing · Finance & Reports · Administration
 */
import { NavLink, useNavigate } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  LayoutDashboard, Calendar, Users, Stethoscope,
  Package, Receipt, CreditCard,
  Milestone, Wallet,
  ShoppingCart, BarChart2, BarChart3, Archive,
  Calculator, Activity, LogOut, Target,
  PanelLeftClose, PanelLeftOpen,
  PieChart, Send, Sparkles,
  FileText, Crown, Settings as SettingsIcon,
} from 'lucide-react'
import { useUiStore }   from '@/stores/uiStore'
import { useAuthStore } from '@/stores/authStore'
import api              from '@/lib/axios'
import type { UserRole } from '@/types'
import styles from './Sidebar.module.css'

// ── Nav structure ─────────────────────────────────────────────────────────────
type BadgeKey = 'appointments' | 'invoices' | 'inventory'

interface NavItem {
  label: string
  to:    string
  icon:  React.ReactNode
  roles: UserRole[]
  badge?: BadgeKey
}

interface NavSection {
  label: string
  items: NavItem[]
  /** Section accent, applied to item icons and the active row (S35, Option A).
   *  One hue per SECTION, not per item: 20+ items would force hues to repeat
   *  within a few rows, at which point colour stops encoding anything. Per
   *  section, the hue actually tells you where you are in the product. */
  hue:   string
}

const ALL_ROLES: UserRole[] = []
const ADMIN_ROLES: UserRole[] = ['BRANCH_MGR', 'SUPER_ADMIN']
const CLINICAL_ROLES: UserRole[] = ['DOCTOR', 'BRANCH_MGR', 'SUPER_ADMIN']
const REVENUE_ROLES: UserRole[] = ['FRONT_DESK', 'CASHIER', 'BRANCH_MGR', 'SUPER_ADMIN']
const CASHIER_ROLES: UserRole[] = ['CASHIER', 'BRANCH_MGR', 'SUPER_ADMIN']
const INVENTORY_ROLES: UserRole[] = ['INVENTORY_MGR', 'BRANCH_MGR', 'SUPER_ADMIN']

const NAV_SECTIONS: NavSection[] = [
  {
    label: 'Overview',
    hue:   '#5b5bd6',
    items: [
      { label: 'Dashboard', to: '/dashboard', icon: <LayoutDashboard size={17} strokeWidth={1.75} />, roles: ALL_ROLES },
    ],
  },
  {
    label: 'Front Desk',
    hue:   '#1d74c4',
    items: [
      { label: 'Appointments', to: '/appointments', icon: <Calendar size={17} strokeWidth={1.75} />, roles: ALL_ROLES, badge: 'appointments' },
      { label: 'Queue Board',  to: '/queue',        icon: <Activity size={17} strokeWidth={1.75} />, roles: ALL_ROLES },
      { label: 'Patients',     to: '/patients',     icon: <Users    size={17} strokeWidth={1.75} />, roles: ALL_ROLES },
    ],
  },
  {
    label: 'Clinical',
    hue:   '#0f8f8a',
    items: [
      { label: 'Clinical Notes', to: '/clinical',       icon: <Stethoscope size={17} strokeWidth={1.75} />, roles: CLINICAL_ROLES },
      { label: 'Dental Courses', to: '/dental-courses', icon: <Milestone   size={17} strokeWidth={1.75} />,
        roles: ['DOCTOR', 'FRONT_DESK', 'BRANCH_MGR', 'SUPER_ADMIN'] },
    ],
  },
  {
    label: 'Sales',
    hue:   '#b26a00',
    items: [
      { label: 'Leads',       to: '/leads',       icon: <Target   size={17} strokeWidth={1.75} />, roles: ALL_ROLES },
      { label: 'Quotes',      to: '/quotes',      icon: <FileText size={17} strokeWidth={1.75} />, roles: ALL_ROLES },
      { label: 'Memberships', to: '/memberships', icon: <Crown    size={17} strokeWidth={1.75} />, roles: ALL_ROLES },
      { label: 'Packages',    to: '/packages',    icon: <Package  size={17} strokeWidth={1.75} />, roles: ALL_ROLES },
      { label: 'Wallet',      to: '/wallet',      icon: <Wallet   size={17} strokeWidth={1.75} />, roles: ALL_ROLES },
    ],
  },
  {
    label: 'Billing',
    hue:   '#7c4ddb',
    items: [
      { label: 'POS',            to: '/pos',            icon: <ShoppingCart size={17} strokeWidth={1.75} />, roles: REVENUE_ROLES },
      { label: 'Invoices',       to: '/invoices',       icon: <Receipt      size={17} strokeWidth={1.75} />, roles: ALL_ROLES, badge: 'invoices' },
      { label: 'Payments',       to: '/payments',       icon: <CreditCard   size={17} strokeWidth={1.75} />, roles: CASHIER_ROLES },
      { label: 'Reconciliation', to: '/reconciliation', icon: <BarChart2    size={17} strokeWidth={1.75} />, roles: CASHIER_ROLES },
    ],
  },
  {
    label: 'Operations',
    hue:   '#0e8a55',
    items: [
      { label: 'Inventory',  to: '/inventory', icon: <Archive size={17} strokeWidth={1.75} />, roles: INVENTORY_ROLES, badge: 'inventory' },
    ],
  },
  {
    label: 'Marketing',
    hue:   '#b83280',
    items: [
      { label: 'Marketing',       to: '/marketing',      icon: <Send     size={17} strokeWidth={1.75} />, roles: ADMIN_ROLES }, // S16.5
      { label: 'Ad Attribution',  to: '/ad-attribution', icon: <PieChart size={17} strokeWidth={1.75} />, roles: ADMIN_ROLES },
      { label: 'Recommendations', to: '/recommendations-performance', icon: <Sparkles size={17} strokeWidth={1.75} />, roles: ADMIN_ROLES }, // S15
    ],
  },
  {
    label: 'Finance & Reports',
    hue:   '#c2571f',
    items: [
      { label: 'Reports',    to: '/reports',    icon: <BarChart3  size={17} strokeWidth={1.75} />, roles: ADMIN_ROLES },
      { label: 'Accounting', to: '/accounting', icon: <Calculator size={17} strokeWidth={1.75} />, roles: ADMIN_ROLES },
    ],
  },
  {
    label: 'Administration',
    hue:   '#6b6b75',
    items: [
      // Single entry point — opens the Settings hub with its own left-rail
      // sub-navigation (Branches, Staff, Rooms, Services, Incentives,
      // Communications, Zoho Books, Ad Accounts, Automation).
      { label: 'Settings', to: '/settings', icon: <SettingsIcon size={17} strokeWidth={1.75} />, roles: ADMIN_ROLES },
    ],
  },
]

const ROLE_LABELS: Record<UserRole, string> = {
  FRONT_DESK:    'Front Desk',
  DOCTOR:        'Doctor',
  CASHIER:       'Cashier',
  INVENTORY_MGR: 'Inventory',
  BRANCH_MGR:    'Branch Manager',
  SUPER_ADMIN:   'Super Admin',
}

// Shape of the shared dashboard analytics payload (subset we read here).
interface RailSummary {
  appointments: { total: number; completed: number; pending: number; no_shows: number }
  invoices:     { pending_count: number }
  low_stock_alerts: number
}

/** Wordmark glyph — an aperture iris, four blades around an open centre. */
function LogoGlyph() {
  return (
    <svg className={styles.logoGlyph} viewBox="0 0 24 24" fill="none" aria-hidden focusable="false">
      <path
        d="M12 2 L22 12 L12 22 L2 12 Z"
        stroke="currentColor"
        strokeWidth="2.4"
        strokeLinejoin="round"
      />
      <circle cx="12" cy="12" r="3.1" fill="currentColor" />
    </svg>
  )
}

// ── Component ─────────────────────────────────────────────────────────────────
interface SidebarProps {
  /** True when the viewport is phone-sized; the rail becomes an overlay drawer. */
  mobile?: boolean
}

export function Sidebar({ mobile = false }: SidebarProps) {
  const { sidebarOpen, toggleSidebar, setSidebar } = useUiStore()
  const { user, clearAuth }                        = useAuthStore()
  const navigate                                   = useNavigate()
  const role                                       = user?.role as UserRole | undefined

  const logoutMutation = useMutation({
    mutationFn: () => api.post('/auth/logout'),
    onSettled:  () => { clearAuth(); navigate('/login', { replace: true }) },
  })

  // Shares the DashboardPage cache entry — identical key, so no extra fetch
  // when the dashboard is mounted, and one cheap poll when it isn't. Failures
  // are silent: a role without analytics access simply gets no chips.
  const summary = useQuery<RailSummary>({
    queryKey: ['analytics-kpis'],
    queryFn:  () => api.get('/analytics/dashboard').then(r => r.data),
    refetchInterval: 60_000,
    retry: false,
    staleTime: 30_000,
  })

  const counts: Record<BadgeKey, { value: number; alert: boolean }> = {
    appointments: { value: summary.data?.appointments.pending ?? 0, alert: false },
    invoices:     { value: summary.data?.invoices.pending_count ?? 0, alert: false },
    inventory:    { value: summary.data?.low_stock_alerts ?? 0, alert: true },
  }

  const filteredSections = NAV_SECTIONS.map(section => ({
    ...section,
    items: section.items.filter(item =>
      item.roles.length === 0 || (role && item.roles.includes(role))
    ),
  })).filter(section => section.items.length > 0)

  const initials = user?.full_name
    ? user.full_name.split(' ').map(n => n[0]).join('').slice(0, 2).toUpperCase()
    : 'H'

  // On mobile, `sidebarOpen` drives the drawer; on desktop it drives collapse.
  const collapsed = !mobile && !sidebarOpen

  // Today's flow — completed against booked. Drives the rail footer widget.
  const appts     = summary.data?.appointments
  const flowTotal = appts?.total ?? 0
  const flowDone  = appts?.completed ?? 0
  const flowPct   = flowTotal > 0 ? Math.round((flowDone / flowTotal) * 100) : 0

  const className = [
    styles.sidebar,
    collapsed ? styles.sidebarCollapsed : '',
    mobile ? styles.sidebarMobile : '',
    mobile && sidebarOpen ? styles.sidebarMobileOpen : '',
  ].filter(Boolean).join(' ')

  return (
    <aside className={className} aria-label="Main navigation">

      {/* ── Brand + collapse ─────────────────────────────────────────────── */}
      <div className={styles.brandBlock}>
        <div className={styles.logoRow}>
          <div className={styles.logoMark}><LogoGlyph /></div>
          {!collapsed && (
            <div className={styles.logoText}>
              <div className={styles.logoName}>Hasta</div>
              <div className={styles.logoSub}>Clinic operations</div>
            </div>
          )}
        </div>
        {!collapsed && (
          <button
            onClick={() => (mobile ? setSidebar(false) : toggleSidebar())}
            className={styles.railToggle}
            aria-label={mobile ? 'Close navigation' : 'Collapse sidebar'}
            aria-expanded={sidebarOpen}
            title={mobile ? 'Close navigation' : 'Collapse sidebar'}
          >
            <PanelLeftClose size={16} strokeWidth={1.75} />
          </button>
        )}
      </div>

      {/* ── Nav ──────────────────────────────────────────────────────────── */}
      <nav className={styles.nav} aria-label="Primary navigation">
        {filteredSections.map(section => (
          <div
            key={section.label}
            className={styles.navSection}
            style={{ ['--nav-hue' as string]: section.hue }}
          >
            {!collapsed && (
              <div className={styles.navSectionLabel}>{section.label}</div>
            )}
            {section.items.map(item => {
              const count = item.badge ? counts[item.badge] : undefined
              const show  = !!count && count.value > 0
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  title={collapsed ? item.label : undefined}
                  onClick={() => { if (mobile) setSidebar(false) }}
                  className={({ isActive }) =>
                    [styles.navItem, isActive ? styles.navItemActive : ''].join(' ')
                  }
                >
                  <span className={styles.navIcon}>{item.icon}</span>
                  {!collapsed && <span className={styles.navLabel}>{item.label}</span>}
                  {!collapsed && show && (
                    <span
                      className={`${styles.navBadge} ${count!.alert ? styles.navBadgeAlert : ''}`}
                    >
                      {count!.value > 99 ? '99+' : count!.value}
                    </span>
                  )}
                  {collapsed && show && count!.alert && <span className={styles.navDot} />}
                </NavLink>
              )
            })}
          </div>
        ))}
      </nav>

      {/* ── Live clinic flow ─────────────────────────────────────────────── */}
      {collapsed ? (
        <div className={styles.liveCollapsed} title={`${flowDone} of ${flowTotal} seen today`}>
          <span className={`${styles.liveDot} ${flowTotal === 0 ? styles.liveDotIdle : ''}`} />
        </div>
      ) : (
        <div className={styles.liveCard}>
          <div className={styles.liveHead}>
            <span className={styles.liveLabel}>Today’s flow</span>
            <span className={`${styles.liveDot} ${flowTotal === 0 ? styles.liveDotIdle : ''}`} />
          </div>
          <div className={styles.liveValueRow}>
            <span className={styles.liveValue}>
              {flowTotal > 0 ? `${flowDone} of ${flowTotal} seen` : 'No bookings yet'}
            </span>
            {flowTotal > 0 && <span className={styles.liveMeta}>{flowPct}%</span>}
          </div>
          <div className={styles.liveTrack}>
            <div className={styles.liveFill} style={{ width: `${flowPct}%` }} />
          </div>
        </div>
      )}

      {/* ── User row ─────────────────────────────────────────────────────── */}
      <div className={styles.userRow}>
        <div className={styles.avatar} aria-hidden>{initials}</div>
        {!collapsed && (
          <div className={styles.userInfo}>
            <span className={styles.userName}>{user?.full_name ?? 'Workspace user'}</span>
            <span className={styles.userRole}>
              {role ? ROLE_LABELS[role] : 'User'}
            </span>
          </div>
        )}
        <button
          className={styles.logoutBtn}
          onClick={() => logoutMutation.mutate()}
          disabled={logoutMutation.isPending}
          title="Sign out"
          aria-label="Sign out"
        >
          <LogOut size={15} strokeWidth={1.75} />
        </button>
      </div>

      {/* Expand control — only rendered in the collapsed rail */}
      {collapsed && (
        <button
          onClick={toggleSidebar}
          className={styles.railToggle}
          style={{ width: '100%', marginTop: 6 }}
          aria-label="Expand sidebar"
          aria-expanded={false}
          title="Expand sidebar"
        >
          <PanelLeftOpen size={16} strokeWidth={1.75} />
        </button>
      )}
    </aside>
  )
}
