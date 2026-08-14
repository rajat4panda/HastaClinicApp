/**
 * NotFoundPage — 404.
 *
 * Replaces the previous catch-all behaviour, which rendered <LoginPage />
 * for ANY unmatched URL. That meant an *authenticated* user who mistyped a
 * path (or followed a stale link) was silently bounced to the login screen,
 * looking like a session expiry. Now:
 *
 *   - Authenticated users see a proper 404 with a route back to the
 *     dashboard (no shell — the catch-all sits outside <AppLayout>, so we
 *     keep this self-contained and centred).
 *   - Unauthenticated users are redirected to /login, preserving the old
 *     "land on login" behaviour for genuinely logged-out visitors.
 */
import { Link, Navigate } from 'react-router-dom'

import { useAuthStore } from '@/stores/authStore'

export default function NotFoundPage() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated)

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  return (
    <div
      style={{
        minHeight:      '100vh',
        display:        'flex',
        flexDirection:  'column',
        alignItems:     'center',
        justifyContent: 'center',
        gap:            16,
        padding:        24,
        background:     'var(--linen-50, #faf7f2)',
        textAlign:      'center',
      }}
    >
      <div
        style={{
          fontFamily: 'var(--font-display)',
          fontStyle:  'italic',
          fontSize:   64,
          lineHeight: 1,
          color:      'var(--ink-300, #b8afa3)',
        }}
      >
        404
      </div>
      <div
        style={{
          fontFamily: 'var(--font-display)',
          fontSize:   22,
          color:      'var(--ink-900, #2b2620)',
        }}
      >
        We couldn&rsquo;t find that page
      </div>
      <p style={{ maxWidth: 380, color: 'var(--ink-500, #6b6358)', fontSize: 14 }}>
        The link may be out of date, or the page may have moved. Let&rsquo;s get
        you back on track.
      </p>
      <Link
        to="/dashboard"
        style={{
          marginTop:       8,
          padding:         '10px 20px',
          borderRadius:    10,
          background:      'var(--gold-600, #b08948)',
          color:           '#fff',
          fontSize:        14,
          fontWeight:      600,
          textDecoration:  'none',
        }}
      >
        Back to dashboard
      </Link>
    </div>
  )
}
