// src/router/routes.tsx
// Add these lines to your existing routes.tsx file.
// ─────────────────────────────────────────────────────────────────────────────
// 1. Add the lazy import at the top of the file with the other lazy imports:

import { lazy } from 'react'

// existing lazy imports already in the file:
// const DashboardPage      = lazy(() => import('@/pages/DashboardPage'))
// const AppointmentsPage   = lazy(() => import('@/pages/AppointmentsPage'))
// ... etc

// ADD THIS LINE:
const ReportsPage = lazy(() => import('@/pages/ReportsPage'))

// ─────────────────────────────────────────────────────────────────────────────
// 2. Inside your route tree, under the AppLayout route, add:
//
//   {
//     path: 'reports',
//     element: (
//       <RoleGuard requiredPermission="report:view">
//         <Suspense fallback={<LoadingSpinner />}>
//           <ReportsPage />
//         </Suspense>
//       </RoleGuard>
//     ),
//   },
//
// Full context (trimmed to show insertion point):

import { createBrowserRouter, Outlet } from 'react-router-dom'
import { Suspense } from 'react'
import AppLayout       from '@/layouts/AppLayout'
import ProtectedRoute  from '@/router/ProtectedRoute'
import RoleGuard       from '@/router/RoleGuard'
import LoadingSpinner  from '@/components/ui/LoadingSpinner'

// other lazy page imports ...

export const router = createBrowserRouter([
  {
    path:    '/',
    element: <ProtectedRoute><AppLayout /></ProtectedRoute>,
    children: [
      { index: true, element: <Suspense fallback={<LoadingSpinner />}><ReportsPage /></Suspense> },

      // ── existing routes (already in your file) ──
      { path: 'dashboard',    element: <Suspense fallback={<LoadingSpinner />}><ReportsPage /></Suspense> },
      { path: 'appointments', element: <Suspense fallback={<LoadingSpinner />}><ReportsPage /></Suspense> },
      // ... your other existing routes ...

      // ── ADD: Reports ────────────────────────────────────────────────────
      {
        path: 'reports',
        element: (
          <RoleGuard requiredPermission="report:view">
            <Suspense fallback={<LoadingSpinner />}>
              <ReportsPage />
            </Suspense>
          </RoleGuard>
        ),
      },
    ],
  },
  {
    path:    '/login',
    element: <Suspense fallback={<LoadingSpinner />}><ReportsPage /></Suspense>, // replace with LoginPage
  },
])
