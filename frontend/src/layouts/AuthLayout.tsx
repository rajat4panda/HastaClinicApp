/**
 * HASTA — Auth Layout · Editorial Wellness
 *
 * The chrome around the staff Login page. Warm linen field with a
 * subtle radial light source, the HASTA WELLNESS lockup, and a content
 * card that drops cleanly into the centre.
 *
 * S35-BRAND: the hand-drawn disc + stem glyph is retired in favour of the
 * real logo. The wordmark is part of the artwork now, so the separate
 * "HASTA" <h1> is gone too — it would read twice. The descriptor line is
 * kept, demoted to a caption beneath the mark.
 */
import { Outlet } from 'react-router-dom'
import { Logo } from '@/components/branding'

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
          <div className="flex justify-center">
            <Logo variant="full" size="lg" />
          </div>
          <p
            className="mt-3"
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
