// src/components/layout/Sidebar.tsx
// ─────────────────────────────────────────────────────────────────────────────
// Add the Reports nav item to your existing Sidebar.
// Find the NAV_ITEMS array (or wherever your sidebar links are defined)
// and insert the Reports entry shown below.
//
// Reports should sit after Inventory and before Zoho Sync.
// ─────────────────────────────────────────────────────────────────────────────

import {
  BarChart2,         // Reports icon — add to your existing lucide-react imports
} from 'lucide-react'

// ── Paste this object into your NAV_ITEMS array ───────────────────────────────
//
// {
//   label:      'Reports',
//   href:       '/reports',
//   icon:       BarChart2,
//   permission: 'report:view',   // RoleGuard will hide it for roles without this perm
// },
//
// ─────────────────────────────────────────────────────────────────────────────
// Full NAV_ITEMS array for reference (add Reports between Inventory and Zoho):

const NAV_ITEMS = [
  { label: 'Dashboard',    href: '/dashboard',    icon: null, permission: null },
  { label: 'Appointments', href: '/appointments', icon: null, permission: 'booking:read' },
  { label: 'Patients',     href: '/patients',     icon: null, permission: 'patient:read' },
  { label: 'Clinical',     href: '/clinical',     icon: null, permission: 'clinical:read' },
  { label: 'Packages',     href: '/packages',     icon: null, permission: 'booking:read' },
  { label: 'Invoices',     href: '/invoices',     icon: null, permission: 'invoice:create' },
  { label: 'Payments',     href: '/payments',     icon: null, permission: 'payment:capture' },
  { label: 'Inventory',    href: '/inventory',    icon: null, permission: 'inventory:read' },

  // ── ADD THIS ──────────────────────────────────────────────────────────────
  { label: 'Reports',      href: '/reports',      icon: BarChart2, permission: 'report:view' },
  // ─────────────────────────────────────────────────────────────────────────

  { label: 'Zoho Sync',    href: '/zoho',         icon: null, permission: 'report:view' },
]

// ─────────────────────────────────────────────────────────────────────────────
// The permission field is used by the sidebar rendering logic to hide items
// the current user's role doesn't have access to. If your Sidebar doesn't
// have this filtering yet, add this guard around each nav item render:
//
//   const userPerms = ROLE_PERMISSIONS[currentUser.role] ?? new Set()
//   const visible   = NAV_ITEMS.filter(
//     item => !item.permission || userPerms.has(item.permission)
//   )
//
// Roles that have report:view: front_desk, cashier, inventory_mgr, branch_mgr, super_admin
// Roles that do NOT: doctor (intentional — see TDD §3.3)
// ─────────────────────────────────────────────────────────────────────────────

export { NAV_ITEMS }
