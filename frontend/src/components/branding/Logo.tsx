/**
 * HASTA — Brand Logo                                                S35-BRAND
 *
 * The single source of truth for the HASTA WELLNESS mark across the staff
 * console, the customer portal, and every auth / error surface. Nothing else
 * should import the raw PNGs directly — route new placements through here so
 * an artwork swap stays a one-file change.
 *
 * Variants
 *   full  — circular mark + "HASTA WELLNESS" wordmark (400×139 master, 2.878:1)
 *   mark  — circular mark alone, square (139×139)
 *
 * Tone
 *   auto     — follows the active colour scheme (default). Uses <picture> with
 *              a prefers-color-scheme source so the swap happens in the browser
 *              with no JS, no flash, and no dependency on a theme store.
 *   ink      — always the brand slate (#5B7983). For light surfaces.
 *   reversed — always the off-white cut. For dark surfaces, coloured headers,
 *              and photographic backdrops.
 *
 * Sizing note: heights are literal Tailwind classes held in a const map, never
 * built by string concatenation — the JIT scanner only sees literals, and a
 * runtime-assembled `h-${n}` produces a class that was never compiled.
 */
import fullInk from '@/assets/hasta-logo.png'
import fullRev from '@/assets/hasta-logo-light.png'
import markInk from '@/assets/hasta-logo-mark.png'
import markRev from '@/assets/hasta-logo-mark-light.png'

export type LogoVariant = 'full' | 'mark'
export type LogoTone = 'auto' | 'ink' | 'reversed'
export type LogoSize = 'xs' | 'sm' | 'md' | 'lg' | 'xl'

/** Rendered height per size token. Literal classes — see header note. */
const HEIGHT: Record<LogoSize, string> = {
  xs: 'h-6',   // 24px — dense chrome, collapsed rail
  sm: 'h-8',   // 32px — top bars, portal header
  md: 'h-10',  // 40px — default
  lg: 'h-14',  // 56px — auth cards
  xl: 'h-20',  // 80px — splash / marketing
}

/** Intrinsic dimensions of the master artwork, used to reserve layout space. */
const INTRINSIC: Record<LogoVariant, { w: number; h: number }> = {
  full: { w: 400, h: 139 },
  mark: { w: 139, h: 139 },
}

const SOURCES: Record<LogoVariant, { ink: string; reversed: string }> = {
  full: { ink: fullInk, reversed: fullRev },
  mark: { ink: markInk, reversed: markRev },
}

export interface LogoProps {
  variant?: LogoVariant
  size?: LogoSize
  tone?: LogoTone
  /** Extra classes on the <img>. Height comes from `size` unless overridden. */
  className?: string
  /**
   * Accessible name. Defaults to the brand name. Pass `''` when the logo sits
   * next to a visible text wordmark, so screen readers don't announce it twice.
   */
  alt?: string
  /** Load eagerly. True by default: the logo is above the fold on every surface. */
  eager?: boolean
}

export function Logo({
  variant = 'full',
  size = 'md',
  tone = 'auto',
  className = '',
  alt = 'HASTA Wellness',
  eager = true,
}: LogoProps) {
  const src = SOURCES[variant]
  const dims = INTRINSIC[variant]

  // `w-auto` keeps the aspect ratio locked to whatever height the size token
  // sets; width/height attributes reserve space so the header doesn't reflow.
  const imgClass = `${HEIGHT[size]} w-auto select-none ${className}`.trim()
  const common = {
    className: imgClass,
    width: dims.w,
    height: dims.h,
    alt,
    draggable: false,
    loading: (eager ? 'eager' : 'lazy') as 'eager' | 'lazy',
    decoding: 'async' as const,
  }

  if (tone === 'ink') return <img src={src.ink} {...common} />
  if (tone === 'reversed') return <img src={src.reversed} {...common} />

  return (
    <picture>
      <source srcSet={src.reversed} media="(prefers-color-scheme: dark)" />
      <img src={src.ink} {...common} />
    </picture>
  )
}

/**
 * Lockup — the logo paired with a context label ("Clinic Operations",
 * "Patient Portal"). Keeps the label's optical relationship to the mark
 * consistent instead of every surface inventing its own spacing.
 */
export interface LogoLockupProps extends Omit<LogoProps, 'alt'> {
  label?: string
  /** Stack the label under the logo rather than beside it. */
  stacked?: boolean
}

export function LogoLockup({
  label,
  stacked = false,
  variant = 'full',
  size = 'md',
  tone = 'auto',
  className = '',
  eager = true,
}: LogoLockupProps) {
  const wrapper = stacked
    ? 'flex flex-col items-center gap-2'
    : 'flex items-center gap-3'

  return (
    <div className={`${wrapper} ${className}`.trim()}>
      <Logo variant={variant} size={size} tone={tone} eager={eager} />
      {label && (
        <span
          style={{
            fontSize: '10.5px',
            fontWeight: 500,
            letterSpacing: '0.16em',
            textTransform: 'uppercase',
            color: 'var(--color-ink-4, var(--ink-400))',
            whiteSpace: 'nowrap',
          }}
        >
          {label}
        </span>
      )}
    </div>
  )
}

export default Logo
