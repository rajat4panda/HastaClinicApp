/**
 * SettingsLayout — shell for the Administration → Settings hub.
 *
 * Sits INSIDE AppLayout (so the main app sidebar stays visible). Provides a
 * left rail with grouped configuration links; the active child route renders
 * via <Outlet />. Existing config pages (BranchesPage, StaffPage, etc.) are
 * unmodified — they render here exactly as they did standalone.
 *
 * Visibility of individual links is role-gated client-side here so the rail
 * doesn't show items the user can't reach. The routes themselves are still
 * RoleGuard-wrapped server-side for defence-in-depth.
 */
import { NavLink, Outlet } from 'react-router-dom'
import {
  Building2, UserCog, DoorOpen, Layers, Award,
  MessageSquare, RefreshCw, Megaphone, Zap, GitBranch, Settings as SettingsIcon,
} from 'lucide-react'
import { useAuthStore } from '@/stores/authStore'
import type { UserRole } from '@/types'
import styles from './SettingsLayout.module.css'

interface SubNavItem {
  label: string
  to:    string
  icon:  React.ReactNode
  roles: UserRole[]
  desc?: string
}

interface SubNavGroup {
  label: string
  items: SubNavItem[]
}

const ADMIN_ROLES:       UserRole[] = ['BRANCH_MGR', 'SUPER_ADMIN']
const OPS_ROLES:         UserRole[] = ['BRANCH_MGR', 'SUPER_ADMIN']
const SUPER_ADMIN_ONLY:  UserRole[] = ['SUPER_ADMIN']

const SUB_NAV: SubNavGroup[] = [
  {
    label: 'Organization',
    items: [
      { label: 'Branches', to: '/settings/branches', icon: <Building2 size={16} strokeWidth={1.75} />, roles: SUPER_ADMIN_ONLY, desc: 'Physical clinic locations' },
      { label: 'Staff',    to: '/settings/staff',    icon: <UserCog   size={16} strokeWidth={1.75} />, roles: OPS_ROLES,        desc: 'Users, roles & permissions' },
      { label: 'Rooms',    to: '/settings/rooms',    icon: <DoorOpen  size={16} strokeWidth={1.75} />, roles: OPS_ROLES,        desc: 'Consultation chairs & operatories' },
    ],
  },
  {
    label: 'Catalog',
    items: [
      { label: 'Services',   to: '/settings/services',   icon: <Layers size={16} strokeWidth={1.75} />, roles: ADMIN_ROLES, desc: 'Master price list & procedures' },
      { label: 'Incentives', to: '/settings/incentives', icon: <Award  size={16} strokeWidth={1.75} />, roles: ADMIN_ROLES, desc: 'Staff commission rules' },
    ],
  },
  {
    label: 'Integrations',
    items: [
      { label: 'Communications', to: '/settings/communications', icon: <MessageSquare size={16} strokeWidth={1.75} />, roles: ADMIN_ROLES,      desc: 'SMS, WhatsApp & email providers' },
      { label: 'Zoho Books',     to: '/settings/zoho',           icon: <RefreshCw     size={16} strokeWidth={1.75} />, roles: ADMIN_ROLES,      desc: 'Accounting sync' },
      { label: 'Ad Accounts',    to: '/settings/ad-accounts',    icon: <Megaphone     size={16} strokeWidth={1.75} />, roles: SUPER_ADMIN_ONLY, desc: 'Google & Meta ad platforms' },
    ],
  },
  {
    label: 'Automation',
    items: [
      { label: 'Automation Rules', to: '/settings/automation', icon: <Zap size={16} strokeWidth={1.75} />, roles: ADMIN_ROLES, desc: 'Triggers and workflow rules' },
      { label: 'Lead Allocation',  to: '/settings/lead-allocation', icon: <GitBranch size={16} strokeWidth={1.75} />, roles: ADMIN_ROLES, desc: 'Auto-route incoming leads to staff' },
    ],
  },
]

export { SUB_NAV as SETTINGS_SUB_NAV }

export default function SettingsLayout() {
  const { user } = useAuthStore()
  const role = user?.role as UserRole | undefined

  const visible = SUB_NAV
    .map(group => ({
      ...group,
      items: group.items.filter(item => role && item.roles.includes(role)),
    }))
    .filter(group => group.items.length > 0)

  return (
    <div className={styles.shell}>
      {/* ── Left rail ──────────────────────────────────────────────────── */}
      <aside className={styles.rail} aria-label="Settings navigation">
        <div className={styles.railHeader}>
          <SettingsIcon size={18} strokeWidth={1.75} className={styles.railIcon} />
          <div>
            <div className={styles.railTitle}>Settings</div>
            <div className={styles.railSubtitle}>Administration</div>
          </div>
        </div>

        <nav className={styles.railNav} aria-label="Settings sections">
          {visible.map(group => (
            <div key={group.label} className={styles.railGroup}>
              <div className={styles.railGroupLabel}>{group.label}</div>
              {group.items.map(item => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={({ isActive }) =>
                    [styles.railItem, isActive ? styles.railItemActive : ''].join(' ')
                  }
                >
                  <span className={styles.railItemIcon}>{item.icon}</span>
                  <span className={styles.railItemLabel}>{item.label}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
      </aside>

      {/* ── Active sub-page renders here ───────────────────────────────── */}
      <main className={styles.content}>
        <Outlet />
      </main>
    </div>
  )
}
