/**
 * Patch instructions: register the customer wallet route (P5-07).
 *
 * One import + one route entry in
 * ``frontend/src/router/routes.tsx``.
 */

// 1. Add the import alongside the other Phase 2A customer pages
//    (group it next to CustomerInvoicesPagePhase2A for a clean diff):
//
//      import CustomerWalletPagePhase2A from '@/customer/CustomerWalletPagePhase2A'
//
//    No legacy variant — wallet is a new screen with no pre-Phase 2A
//    predecessor.

// 2. Add the route inside the same children array that holds
//    ``/customer/invoices``, ``/customer/appointments``, etc. — under
//    the CustomerGuard + CustomerLayout wrappers:
//
//      { path: '/customer/wallet', element: <CustomerWalletPagePhase2A /> },

// 3. (Optional, recommended) Make the P5-06 upsell URL land on the
//    wallet page. The renew URL we generate today is:
//
//      ${PUBLIC_BASE_URL}/customer/packages/renew?patient_package_id=X&offer=Y
//
//    For now, alias it to /customer/wallet — the wallet highlights
//    the targeted package via the ?patient_package_id query param
//    that CustomerWalletPagePhase2A already reads. Add this route in
//    the same children array:
//
//      { path: '/customer/packages/renew', element: <CustomerWalletPagePhase2A /> },
//
//    When the dedicated renewal flow ships (P5-06b), replace this
//    alias with the real renewal page.

// 4. Bottom-nav: NOT modified.
//
//    The existing 5-item bottom nav (Home, Services, Visits, Billing,
//    Profile) stays as-is. Adding a 6th item exceeds mobile UX
//    guidelines for bottom navs. Wallet is reachable via:
//      - Direct deep links from emails/WhatsApp (P5-06 upsell URL)
//      - The future Home-screen summary tile (small follow-up; not
//        in this PR)
//      - Direct URL navigation
//
//    If product later decides bottom-nav placement matters more, the
//    cleanest demotion is to swap "Billing" for "Wallet" since the
//    wallet page can carry a "View invoices" link in its own header.
//    That's a UX call, not an engineering one.
