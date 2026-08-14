/**
 * HASTA — Application routes — with full frontend RBAC.
 *
 * Every route that has a backend role restriction is also wrapped
 * with RoleGuard so unauthorised users see a redirect rather than
 * a 403 API error buried inside a broken page.
 *
 * Role matrix (mirrors backend require_roles() calls):
 *   ALL              — any authenticated user
 *   CLINICAL         — DOCTOR | BRANCH_MGR | SUPER_ADMIN
 *   REVENUE          — FRONT_DESK | CASHIER | BRANCH_MGR | SUPER_ADMIN
 *   CASHIER_UP       — CASHIER | BRANCH_MGR | SUPER_ADMIN
 *   OPS              — BRANCH_MGR | SUPER_ADMIN
 *   INVENTORY_UP     — INVENTORY_MGR | BRANCH_MGR | SUPER_ADMIN
 *   ADMIN            — BRANCH_MGR | SUPER_ADMIN
 *
 * v3 change — Settings consolidation:
 *   Branches, Staff, Rooms, Services, Incentives, Communications, Zoho Books,
 *   Ad Accounts, and Automation now live under `/settings/*`. The old paths
 *   (e.g. `/branches`, `/staff`) still resolve via <Navigate> redirects so
 *   bookmarks and any external deep-links keep working.
 */
import { lazy, Suspense } from 'react'
import { Navigate } from 'react-router-dom'
import type { RouteObject } from 'react-router-dom'
import type { UserRole }   from '@/types'

import { AppLayout }      from '@/layouts/AppLayout'
import { AuthLayout }     from '@/layouts/AuthLayout'
import { ProtectedRoute } from './ProtectedRoute'
import { RoleGuard }      from './RoleGuard'
import { LoginPage }      from '@/pages/LoginPage'

// ── Customer portal ───────────────────────────────────────────────────────────
import CustomerLoginPage         from '@/customer/auth/CustomerLoginPage'
import CustomerGuard             from '@/customer/auth/CustomerGuard'
import CustomerLayout            from '@/customer/components/CustomerLayout'
import CustomerHome              from '@/customer/CustomerHome'
import CustomerHomePhase2A      from '@/customer/CustomerHomePhase2A'
import CustomerVisitDayPhase2A  from '@/customer/CustomerVisitDayPhase2A'
import CustomerAftercarePagePhase2A from '@/customer/CustomerAftercarePagePhase2A'
import CustomerServicesPage      from '@/customer/CustomerServicesPage'
import CustomerServicesPagePhase2A from '@/customer/CustomerServicesPagePhase2A'
import CustomerServiceDetailPage from '@/customer/CustomerServiceDetailPage'
import CustomerServiceDetailPagePhase2A from '@/customer/CustomerServiceDetailPagePhase2A'
import CustomerProfilePage       from '@/customer/CustomerProfilePage'
import CustomerProfilePagePhase2A from '@/customer/CustomerProfilePagePhase2A'
import CustomerBookingPage       from '@/customer/CustomerBookingPage'
import CustomerBookingPagePhase2A from '@/customer/CustomerBookingPagePhase2A'
import CustomerAppointmentsPage  from '@/customer/CustomerAppointmentsPage'
import CustomerAppointmentsPagePhase2A from '@/customer/CustomerAppointmentsPagePhase2A'
import CustomerInvoicesPage      from '@/customer/CustomerInvoicesPage'
import CustomerInvoicesPagePhase2A from '@/customer/CustomerInvoicesPagePhase2A'
import CustomerWalletPagePhase2A  from '@/customer/CustomerWalletPagePhase2A'  // P5-07 (route was never registered)

// ── Role sets ─────────────────────────────────────────────────────────────────
const CLINICAL:     UserRole[] = ['DOCTOR', 'BRANCH_MGR', 'SUPER_ADMIN']
const CLINICAL_FD:  UserRole[] = ['DOCTOR', 'FRONT_DESK', 'BRANCH_MGR', 'SUPER_ADMIN']
const REVENUE:      UserRole[] = ['FRONT_DESK', 'CASHIER', 'BRANCH_MGR', 'SUPER_ADMIN']
const CASHIER_UP:   UserRole[] = ['CASHIER', 'BRANCH_MGR', 'SUPER_ADMIN']
const OPS:          UserRole[] = ['BRANCH_MGR', 'SUPER_ADMIN']
const INVENTORY_UP: UserRole[] = ['INVENTORY_MGR', 'BRANCH_MGR', 'SUPER_ADMIN']
const ADMIN:        UserRole[] = ['BRANCH_MGR', 'SUPER_ADMIN']
const SUPER_ADMIN_ONLY: UserRole[] = ['SUPER_ADMIN']

// ── Lazy pages ────────────────────────────────────────────────────────────────
const DashboardPage      = lazy(() => import('@/pages/DashboardPage'))
const PatientsPage       = lazy(() => import('@/pages/PatientsPage'))
const PatientDetailPage  = lazy(() => import('@/pages/PatientDetailPage'))
const LeadsPage          = lazy(() => import('@/pages/LeadsPage'))
const LeadDetailPage     = lazy(() => import('@/pages/LeadDetailPage'))
const AppointmentsPage   = lazy(() => import('@/pages/AppointmentsPage'))
const QueueBoardPage     = lazy(() => import('@/pages/QueueBoardPage'))
const ClinicalPage       = lazy(() => import('@/pages/ClinicalPage'))
const DentalCoursesPage  = lazy(() => import('@/pages/DentalCoursesPage'))
const StaffPage          = lazy(() => import('@/pages/StaffPage'))
const RoomsPage          = lazy(() => import('@/pages/RoomsPage'))
const PackagesPage       = lazy(() => import('@/pages/PackagesPage'))
const WalletPage         = lazy(() => import('@/pages/WalletPage'))
const POSPage            = lazy(() => import('@/pages/POSPage'))
const InvoicesPage       = lazy(() => import('@/pages/InvoicesPage'))
const PaymentsPage       = lazy(() => import('@/pages/PaymentsPage'))
const ReconciliationPage = lazy(() => import('@/pages/ReconciliationPage'))
const InventoryPage      = lazy(() => import('@/pages/InventoryPage'))
const CommsPage          = lazy(() => import('@/pages/CommsPage'))
const AutomationPage     = lazy(() => import('@/pages/AutomationPage'))
const AllocationRulesPage = lazy(() => import('@/pages/settings/AllocationRulesPage'))   // S17-A
const ServicesPage       = lazy(() => import('@/pages/ServicesPage'))
const AccountingPage     = lazy(() => import('@/pages/AccountingPage'))
const ZohoPage           = lazy(() => import('@/pages/ZohoPage'))
const ReportsPage        = lazy(() => import('@/pages/ReportsPage'))
const AdAttributionPage  = lazy(() => import('@/pages/AdAttributionPage'))
const AdAccountsPage     = lazy(() => import('@/pages/AdAccountsPage'))
const QuotesPage         = lazy(() => import('@/pages/QuotesPage'))
const QuoteDetailPage    = lazy(() => import('@/pages/QuoteDetailPage'))
const QuoteAcceptPage    = lazy(() => import('@/customer/QuoteAcceptPage'))
const MembershipsPage    = lazy(() => import('@/pages/MembershipsPage'))
const IncentivesPage     = lazy(() => import('@/pages/IncentivesPage'))
const RecPerfPage        = lazy(() => import('@/pages/RecommendationsPerformancePage'))
const MarketingPage      = lazy(() => import('@/pages/MarketingPage'))
const MarketingCampaignDetailPage   = lazy(() => import('@/pages/MarketingCampaignDetailPage'))
const MarketingSegmentDetailPage    = lazy(() => import('@/pages/MarketingSegmentDetailPage'))
const MarketingStaticListDetailPage = lazy(() => import('@/pages/MarketingStaticListDetailPage'))
const BranchesPage       = lazy(() => import('@/pages/BranchesPage'))
const NotFoundPage       = lazy(() => import('@/pages/NotFoundPage'))

// ── Settings hub ──────────────────────────────────────────────────────────────
const SettingsLayout     = lazy(() => import('@/pages/settings/SettingsLayout'))
const SettingsIndexPage  = lazy(() => import('@/pages/settings/SettingsIndexPage'))

// ── Helpers ───────────────────────────────────────────────────────────────────
const Spinner = () => (
  <div className="flex h-full items-center justify-center">
    <div className="h-6 w-6 rounded-full border-2 border-teal-600 border-t-transparent animate-spin" />
  </div>
)

function Page({
  component: Component,
  roles,
}: {
  component: React.LazyExoticComponent<any>
  roles?: UserRole[]
}) {
  const inner = (
    <Suspense fallback={<Spinner />}>
      <Component />
    </Suspense>
  )
  if (!roles) return inner
  return <RoleGuard allowedRoles={roles}>{inner}</RoleGuard>
}

// ── Route tree ────────────────────────────────────────────────────────────────
export const routes: RouteObject[] = [
  {
    element: <AuthLayout />,
    children: [
      { path: '/login', element: <LoginPage /> },
    ],
  },
  {
    element: (
      <ProtectedRoute>
        <AppLayout />
      </ProtectedRoute>
    ),
    children: [
      { index: true,        element: <Page component={DashboardPage} /> },
      { path: '/dashboard', element: <Page component={DashboardPage} /> },
      { path: '/appointments', element: <Page component={AppointmentsPage} /> },
      { path: '/queue',        element: <Page component={QueueBoardPage} /> },
      { path: '/patients',     element: <Page component={PatientsPage} /> },
      { path: '/patients/:id', element: <Page component={PatientDetailPage} /> },
      { path: '/leads',        element: <Page component={LeadsPage} /> },
      { path: '/leads/:id',    element: <Page component={LeadDetailPage} /> },
      { path: '/packages',     element: <Page component={PackagesPage} /> },
      { path: '/wallet',       element: <Page component={WalletPage} /> },
      { path: '/invoices',     element: <Page component={InvoicesPage} /> },
      { path: '/quotes',       element: <Page component={QuotesPage} /> },
      { path: '/quotes/:id',   element: <Page component={QuoteDetailPage} /> },
      { path: '/memberships',  element: <Page component={MembershipsPage} /> },

      { path: '/clinical',       element: <Page component={ClinicalPage}      roles={CLINICAL} /> },
      { path: '/dental-courses', element: <Page component={DentalCoursesPage} roles={CLINICAL_FD} /> },
      { path: '/pos',            element: <Page component={POSPage}            roles={REVENUE} /> },
      { path: '/payments',       element: <Page component={PaymentsPage}       roles={CASHIER_UP} /> },
      { path: '/reconciliation', element: <Page component={ReconciliationPage} roles={CASHIER_UP} /> },
      { path: '/inventory',      element: <Page component={InventoryPage}      roles={INVENTORY_UP} /> },
      { path: '/recommendations-performance', element: <Page component={RecPerfPage} roles={ADMIN} /> },
      { path: '/marketing',                  element: <Page component={MarketingPage} roles={ADMIN} /> },
      { path: '/marketing/campaigns/:id',    element: <Page component={MarketingCampaignDetailPage} roles={ADMIN} /> },
      { path: '/marketing/segments/:id',     element: <Page component={MarketingSegmentDetailPage} roles={ADMIN} /> },
      { path: '/marketing/lists/:id',        element: <Page component={MarketingStaticListDetailPage} roles={ADMIN} /> },
      { path: '/accounting',     element: <Page component={AccountingPage}     roles={ADMIN} /> },
      { path: '/reports',        element: <Page component={ReportsPage}        roles={ADMIN} /> },
      { path: '/ad-attribution', element: <Page component={AdAttributionPage}  roles={ADMIN} /> },

      // ── Settings hub ─────────────────────────────────────────────────────
      // The parent route renders SettingsLayout (left rail) and the child
      // routes render in its <Outlet />. Each child keeps its original
      // RoleGuard so individual screens still enforce their own permissions
      // even if someone reaches the URL directly.
      {
        path: '/settings',
        element: <Page component={SettingsLayout} roles={ADMIN} />,
        children: [
          { index: true,                element: <Page component={SettingsIndexPage} /> },
          { path: 'branches',           element: <Page component={BranchesPage}     roles={SUPER_ADMIN_ONLY} /> },
          { path: 'staff',              element: <Page component={StaffPage}        roles={OPS} /> },
          { path: 'rooms',              element: <Page component={RoomsPage}        roles={OPS} /> },
          { path: 'services',           element: <Page component={ServicesPage}     roles={ADMIN} /> },
          { path: 'incentives',         element: <Page component={IncentivesPage}   roles={ADMIN} /> },
          { path: 'communications',     element: <Page component={CommsPage}        roles={ADMIN} /> },
          { path: 'zoho',               element: <Page component={ZohoPage}         roles={ADMIN} /> },
          { path: 'ad-accounts',        element: <Page component={AdAccountsPage}   roles={SUPER_ADMIN_ONLY} /> },
          { path: 'automation',         element: <Page component={AutomationPage}   roles={ADMIN} /> },
          { path: 'lead-allocation',    element: <Page component={AllocationRulesPage} roles={ADMIN} /> },  // S17-A
        ],
      },

      // ── Legacy redirects ─────────────────────────────────────────────────
      // Anyone hitting an old URL (bookmark, email link, external doc) is
      // sent to the new Settings location. `replace` so the old path doesn't
      // pollute browser history.
      { path: '/branches',         element: <Navigate to="/settings/branches"       replace /> },
      { path: '/staff',            element: <Navigate to="/settings/staff"          replace /> },
      { path: '/rooms',            element: <Navigate to="/settings/rooms"          replace /> },
      { path: '/services-catalog', element: <Navigate to="/settings/services"       replace /> },
      { path: '/incentives',       element: <Navigate to="/settings/incentives"     replace /> },
      { path: '/comms',            element: <Navigate to="/settings/communications" replace /> },
      { path: '/zoho',             element: <Navigate to="/settings/zoho"           replace /> },
      { path: '/ad-accounts',      element: <Navigate to="/settings/ad-accounts"    replace /> },
      { path: '/automation',       element: <Navigate to="/settings/automation"     replace /> },
    ],
  },

  // ── Customer portal ──────────────────────────────────────────────────────────
  // Login is standalone (no shell).
  { path: '/customer/login', element: <CustomerLoginPage /> },

  // Public quote accept page — no auth, no shell. The customer arrives
  // via the WhatsApp link with a token in the URL path.
  { path: '/quote/accept/:token', element: <QuoteAcceptPage /> },

  // Booking wizard is standalone too — it owns the full viewport so the
  // wizard feels immersive rather than sharing attention with nav.
  {
    element: <CustomerGuard />,
    children: [
      { path: '/customer/book',        element: <CustomerBookingPagePhase2A /> },
      { path: '/customer/book-v2',     element: <CustomerBookingPagePhase2A /> },
      { path: '/customer/book-legacy', element: <CustomerBookingPage /> },
    ],
  },

  // Everything else uses the shared CustomerLayout (sidebar + bottom nav).
  {
    element: <CustomerGuard />,
    children: [
      {
        element: <CustomerLayout />,
        children: [
          { path: '/customer/home',                element: <CustomerHomePhase2A /> },
          { path: '/customer/home-v2',             element: <CustomerHomePhase2A /> },
          { path: '/customer/home-legacy',         element: <CustomerHome /> },
          { path: '/customer/visit-day-v2',        element: <CustomerVisitDayPhase2A /> },
          { path: '/customer/aftercare/:appointmentId', element: <CustomerAftercarePagePhase2A /> },
          { path: '/customer/services',            element: <CustomerServicesPagePhase2A /> },
          { path: '/customer/services-legacy',     element: <CustomerServicesPage /> },
          { path: '/customer/services/:serviceId', element: <CustomerServiceDetailPagePhase2A /> },
          { path: '/customer/services-legacy/:serviceId', element: <CustomerServiceDetailPage /> },
          { path: '/customer/profile',             element: <CustomerProfilePagePhase2A /> },
          { path: '/customer/profile-legacy',      element: <CustomerProfilePage /> },
          { path: '/customer/appointments',        element: <CustomerAppointmentsPagePhase2A /> },
          { path: '/customer/appointments-legacy', element: <CustomerAppointmentsPage /> },
          { path: '/customer/invoices',            element: <CustomerInvoicesPagePhase2A /> },
          { path: '/customer/invoices-legacy',     element: <CustomerInvoicesPage /> },
          { path: '/customer/wallet',              element: <CustomerWalletPagePhase2A /> },
        ],
      },
    ],
  },

  { path: '*', element: <Page component={NotFoundPage} /> },
]
