/**
 * HASTA — Auth Layout · Editorial Wellness
 *
 * The chrome around the staff Login page. Warm linen field with a
 * subtle radial light source, editorial brand mark, and a content
 * card that drops cleanly into the centre.
 *
 * The brand mark is set against a Monsoon disc with a Gold inner
 * ring — a quiet nod to the editorial identity used in the sidebar
 * wordmark and elsewhere.
 */
import { Outlet } from 'react-router-dom'

export function AuthLayout() {
  return (
    <div
      className="min-h-screen flex items-center justify-center p-4 relative overflow-hidden"
      style={{
        background: 'var(--linen-100)',
        fontFamily: 'var(--font-sans)',
      }}
    >
      {/* Soft radial light from top — gives depth without ornamentation */}
      <div
        aria-hidden
        className="absolute inset-0 pointer-events-none"
        style={{
          background:
            'radial-gradient(ellipse 800px 600px at 50% -10%, rgba(46,79,61,0.06), transparent 60%)',
        }}
      />

      {/* Subtle Gold accent at bottom corner */}
      <div
        aria-hidden
        className="absolute pointer-events-none"
        style={{
          right: '-200px',
          bottom: '-200px',
          width: 480,
          height: 480,
          borderRadius: '50%',
          background:
            'radial-gradient(circle, rgba(168,130,63,0.08), transparent 65%)',
        }}
      />

      {/* Content stack */}
      <div className="w-full max-w-[420px] relative">
        {/* Brand */}
        <div className="text-center mb-7">
          <BrandMark />
          <h1
            className="mt-4"
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '28px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.02em',
              lineHeight: 1.1,
            }}
          >
            HASTA
          </h1>
          <p
            className="mt-1"
            style={{
              fontSize: '11.5px',
              fontWeight: 500,
              letterSpacing: '0.18em',
              textTransform: 'uppercase',
              color: 'var(--gold-700)',
              fontFamily: 'var(--font-mono)',
            }}
          >
            Aesthetic Clinic Platform
          </p>
        </div>

        {/* Content card */}
        <div
          className="rounded-2xl"
          style={{
            background: 'white',
            border: '1px solid var(--linen-300)',
            boxShadow:
              '0 1px 0 rgba(255,255,255,0.6) inset, 0 12px 32px -12px rgba(11,24,17,0.18), 0 4px 12px -6px rgba(11,24,17,0.10)',
          }}
        >
          <div className="p-6 sm:p-7">
            <Outlet />
          </div>
        </div>

        {/* Footer */}
        <p
          className="text-center mt-6"
          style={{
            fontSize: '11px',
            color: 'var(--ink-400)',
            letterSpacing: '-0.005em',
          }}
        >
          © {new Date().getFullYear()} HASTA Clinics · Confidential
        </p>
      </div>
    </div>
  )
}

// ─── Editorial brand mark ──────────────────────────────────────────────────────
//
// 56×56 monsoon disc, gold inner ring, white centre stroke. Quiet, not
// loud — this is signing in to a clinic, not launching a rocket.

function BrandMark() {
  return (
    <div
      className="inline-flex items-center justify-center relative"
      style={{
        width: 60,
        height: 60,
        borderRadius: '50%',
        background:
          'radial-gradient(circle at 30% 25%, var(--mon-700), var(--mon-900))',
        boxShadow:
          '0 1px 0 rgba(255,255,255,0.10) inset, 0 6px 16px -6px rgba(11,24,17,0.40)',
      }}
    >
      {/* Gold inner ring */}
      <div
        aria-hidden
        className="absolute"
        style={{
          inset: 6,
          borderRadius: '50%',
          border: '1px solid rgba(168,130,63,0.55)',
        }}
      />
      {/* Brand glyph — a stylised stem-and-leaf in white */}
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden>
        <path
          d="M12 4v16M12 4c0 0 4 2.5 4 6.5s-4 5.5-4 5.5"
          stroke="var(--linen-50)"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M12 12c0 0-3-1.5-3-4"
          stroke="var(--gold-300)"
          strokeWidth="1.4"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </div>
  )
}
