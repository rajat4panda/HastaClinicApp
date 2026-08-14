/**
 * Input — Crest enterprise edition.
 *
 * Visual changes:
 *   • 36px tall (was 44px) — staff form density
 *   • 8px radius (was 10px)
 *   • Hairline border, focus ring uses primary blue
 *   • Error state uses red palette + red focus ring
 *   • Label is 11px uppercase (was 12px sentence-case) — matches staff
 *
 * Behavioral surface area unchanged.
 *   <Input label="Mobile number" hint="We'll text confirmations" />
 *   <Input label="Email" error="Please enter a valid email" />
 *   <Input label="Search" leadingIcon={<Search size={14} />} />
 */
import * as React from 'react'

export interface InputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, 'size'> {
  label?: string
  hint?:  string
  error?: string
  leadingIcon?:  React.ReactNode
  trailingIcon?: React.ReactNode
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ label, hint, error, leadingIcon, trailingIcon, id, className, style, ...rest }, ref) => {
    const autoId   = React.useId()
    const inputId  = id ?? autoId
    const hintId   = hint  ? `${inputId}-hint` : undefined
    const errorId  = error ? `${inputId}-err`  : undefined
    const [focused, setFocused] = React.useState(false)
    const hasError = Boolean(error)

    const borderColor = hasError
      ? 'var(--color-red)'
      : focused
        ? 'var(--mon-600)'
        : 'var(--color-border)'

    const focusShadow = focused
      ? hasError
        ? 'var(--shadow-focus-danger)'
        : 'var(--shadow-focus)'
      : 'none'

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        {label && (
          <label
            htmlFor={inputId}
            style={{
              fontFamily:     'var(--font-sans)',
              fontSize:       11,
              fontWeight:     500,
              letterSpacing:  '0.06em',
              textTransform:  'uppercase',
              color:          'var(--ink-500)',
            }}
          >
            {label}
          </label>
        )}
        <div
          style={{
            position:   'relative',
            display:    'flex',
            alignItems: 'center',
            background: rest.disabled ? 'var(--linen-100)' : '#fff',
            border:     `1px solid ${borderColor}`,
            borderRadius: 'var(--radius-md)',
            transition: 'border-color var(--transition-fast), box-shadow var(--transition-fast)',
            boxShadow:  focusShadow,
          }}
        >
          {leadingIcon && (
            <span
              style={{
                paddingLeft: 12,
                display: 'flex',
                color: 'var(--ink-400)',
              }}
            >
              {leadingIcon}
            </span>
          )}
          <input
            ref={ref}
            id={inputId}
            className={className}
            aria-invalid={hasError || undefined}
            aria-describedby={[hintId, errorId].filter(Boolean).join(' ') || undefined}
            {...rest}
            onFocus={e => { setFocused(true);  rest.onFocus?.(e) }}
            onBlur={e  => { setFocused(false); rest.onBlur?.(e) }}
            style={{
              flex:         1,
              fontFamily:   'var(--font-sans)',
              fontSize:     14,
              color:        'var(--ink-900)',
              padding:      '8px 12px',
              border:       'none',
              outline:      'none',
              background:   'transparent',
              width:        '100%',
              minHeight:    34,
              minWidth:     0,
              boxSizing:    'border-box',
              ...style,
            }}
          />
          {trailingIcon && (
            <span style={{ paddingRight: 12, display: 'flex', color: 'var(--ink-400)' }}>
              {trailingIcon}
            </span>
          )}
        </div>
        {hint && !error && (
          <span
            id={hintId}
            style={{
              fontFamily: 'var(--font-sans)',
              fontSize:   11.5,
              color:      'var(--ink-500)',
              lineHeight: 1.45,
            }}
          >
            {hint}
          </span>
        )}
        {error && (
          <span
            id={errorId}
            role="alert"
            style={{
              fontFamily: 'var(--font-sans)',
              fontSize:   11.5,
              color:      'var(--color-red)',
              fontWeight: 500,
              display:    'inline-flex',
              alignItems: 'center',
              gap:        4,
              lineHeight: 1.45,
            }}
          >
            {error}
          </span>
        )}
      </div>
    )
  },
)
Input.displayName = 'Input'

export default Input
