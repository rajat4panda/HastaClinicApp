/**
 * ROUTER_PATCH.ts — Step 5 frontend route additions
 *
 * In your existing src/router/routes.tsx, make these two changes:
 *
 * 1. UNCOMMENT (or add) the lazy imports:
 *
 *    const PatientsPage      = lazy(() => import('@/pages/PatientsPage'))
 *    const PatientDetailPage = lazy(() => import('@/pages/PatientDetailPage'))
 *
 * 2. UNCOMMENT the routes inside the protected children array:
 *
 *    { path: '/patients',     element: <PatientsPage /> },
 *    { path: '/patients/:id', element: <PatientDetailPage /> },
 *
 * 3. Add nav links to your AppLayout sidebar (NavItem examples):
 *
 *    <NavItem to="/patients" icon={Users} label="Patients" roles={ALL_CLINICAL_ROLES} />
 *
 * That's it — no other changes needed.
 */
