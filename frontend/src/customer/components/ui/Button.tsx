/**
 * Button — Crest enterprise edition.
 *
 * Visual changes from Phase 2A:
 *   • Heights compressed to 32 / 36 / 44 (was 32 / 44 / 52)
 *   • Inter only (no Fraunces / Frame anywhere)
 *   • Crest blue primary (--mon-700), hover --mon-800
 *   • Pill-shape kept for primary/secondary/destructive (staff convention)
 *   • Tertiary, ghost, icon repointed to enterprise tokens
 *
 * Behavioral surface area unchanged — existing call sites still work:
 *   <Button variant="primary" onClick={handle}>Reserve</Button>
 *   <Button variant="secondary" size="sm">View details</Button>
 *   <Button variant="primary" loading>Processing</Button>
 *   <Button variant="primary" leadingIcon={<Plus />}>Add</Button>
 */
import * as React from 'react'

type Variant = 'primary' | 'secondary' | 'tertiary' | 'ghost' | 'destructive' | 'icon'
type Size = 'sm' | 'md' | 'lg'

export interface ButtonProps extends Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, 'disabled'> {
  variant?: Variant
  size?: Size
  loading?: boolean
  disabled?: boolean
  leadingIcon?: React.ReactNode
  trailingIcon?: React.ReactNode
  fullWidth?: boolean
}

const sizeStyles: Record<Size, React.CSSProperties> = {
  sm: { padding: '6px 14px',  fontSize: 12.5, lineHeight: 1, minHeight: 32 },
  md: { padding: '8px 18px',  fontSize: 13.5, lineHeight: 1, minHeight: 36 },
  lg: { padding: '12px 22px', fontSize: 14,   lineHeight: 1, minHeight: 44 },
}

const baseTransition =
  'background var(--transition-fast), color var(--transition-fast), ' +
  'border-color var(--transition-fast), box-shadow var(--transition-fast), ' +
  'transform var(--transition-fast)'

interface VariantConfig {
  base:    React.CSSProperties
  hover?:  React.CSSProperties
  active?: React.CSSProperties
}

const variants: Record<Variant, VariantConfig> = {
  primary: {
    base:  { background: 'var(--mon-700)',  color: '#fff',           border: 'none',  boxShadow: 'var(--shadow-xs)' },
    hover: { background: 'var(--mon-800)' },
    active:{ background: 'var(--mon-900)' },
  },
  secondary: {
    base:  { background: '#fff',            color: 'var(--ink-800)', border: '1px solid var(--color-border)' },
    hover: { background: 'var(--linen-100)', borderColor: 'var(--color-border-2)' },
  },
  tertiary: {
    base:  { background: 'transparent',     color: 'var(--mon-700)', border: '1px solid var(--mon-200)' },
    hover: { background: 'var(--mon-50)' },
  },
  ghost: {
    base:  { background: 'transparent',     color: 'var(--ink-600)', border: 'none', padding: '8px 12px' },
    hover: { background: 'var(--linen-100)', color: 'var(--ink-900)' },
  },
  destructive: {
    base:  { background: 'var(--color-red)', color: '#fff',          border: 'none', boxShadow: 'var(--shadow-xs)' },
    hover: { background: '#a83333' },
  },
  icon: {
    base:  {
      background: '#fff',
      color: 'var(--ink-600)',
      border: '1px solid var(--color-border)',
      width: 36,
      height: 36,
      padding: 0,
      borderRadius: 'var(--radius-md)',
    },
    hover: { background: 'var(--linen-100)', color: 'var(--ink-900)' },
  },
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      variant = 'primary',
      size = 'md',
      loading = false,
      disabled = false,
      leadingIcon,
      trailingIcon,
      fullWidth = false,
      children,
      style,
      className,
      type = 'button',
      onMouseEnter,
      onMouseLeave,
      onMouseDown,
      onMouseUp,
      ...rest
    },
    ref,
  ) => {
    const isDisabled = disabled || loading
    const [hovered, setHovered] = React.useState(false)
    const [pressed, setPressed] = React.useState(false)
    const cfg = variants[variant]

    const radius =
      variant === 'icon'
        ? 'var(--radius-md)'
        : variant === 'ghost'
          ? 'var(--radius-md)'
          : 'var(--radius-full)'   // pill for primary/secondary/tertiary/destructive

    const baseStyle: React.CSSProperties = {
      display: 'inline-flex',
      alignItems: 'center',
      justifyContent: 'center',
      gap: 6,
      fontFamily: 'var(--font-sans)',
      fontWeight: 500,
      letterSpacing: '-0.005em',
      borderRadius: radius,
      cursor: isDisabled ? 'not-allowed' : 'pointer',
      opacity: isDisabled && !loading ? 0.5 : 1,
      transition: baseTransition,
      whiteSpace: 'nowrap',
      width: fullWidth ? '100%' : undefined,
      outline: 'none',
      ...sizeStyles[size],
      ...cfg.base,
      ...(hovered && !isDisabled ? cfg.hover ?? {} : {}),
      ...(pressed && !isDisabled ? cfg.active ?? {} : {}),
      ...style,
    }

    return (
      <button
        {...rest}
        ref={ref}
        type={type}
        disabled={isDisabled}
        aria-busy={loading || undefined}
        className={className}
        style={baseStyle}
        onMouseEnter={(e) => { setHovered(true); onMouseEnter?.(e) }}
        onMouseLeave={(e) => { setHovered(false); setPressed(false); onMouseLeave?.(e) }}
        onMouseDown={(e)  => { setPressed(true);  onMouseDown?.(e) }}
        onMouseUp={(e)    => { setPressed(false); onMouseUp?.(e) }}
      >
        {loading ? (
          <span
            aria-hidden
            style={{
              display: 'inline-block',
              width: 13,
              height: 13,
              border: '1.5px solid currentColor',
              borderTopColor: 'transparent',
              borderRadius: '50%',
              animation: 'spin 700ms linear infinite',
            }}
          />
        ) : (
          <>
            {leadingIcon}
            {children}
            {trailingIcon}
          </>
        )}
      </button>
    )
  },
)
Button.displayName = 'Button'

export default Button
