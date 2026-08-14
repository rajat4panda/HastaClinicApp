/**
 * OtpInput — Crest enterprise edition.
 *
 * Layout uses CSS grid (was flex) so 6 cells always fit width.
 * Mono font (was Fraunces serif), tighter sizing, blue focus ring.
 *
 * Behavioral surface area unchanged.
 *   <OtpInput value={otp} onChange={setOtp} onComplete={handleVerify} />
 */
import * as React from 'react'

export interface OtpInputProps {
  length?: number
  value: string
  onChange: (value: string) => void
  onComplete?: (value: string) => void
  autoFocus?: boolean
  disabled?: boolean
  error?: boolean
}

export const OtpInput: React.FC<OtpInputProps> = ({
  length = 6,
  value,
  onChange,
  onComplete,
  autoFocus = true,
  disabled = false,
  error = false,
}) => {
  const inputs = React.useRef<(HTMLInputElement | null)[]>([])
  const digits = React.useMemo(() => {
    const padded = value.padEnd(length, ' ')
    return padded.slice(0, length).split('')
  }, [value, length])

  React.useEffect(() => {
    if (autoFocus && inputs.current[0]) {
      inputs.current[0].focus()
    }
  }, [autoFocus])

  const update = (next: string) => {
    onChange(next)
    if (next.length === length && !next.includes(' ') && onComplete) {
      onComplete(next)
    }
  }

  const handleChange = (index: number, char: string) => {
    if (!/^\d?$/.test(char)) return
    const arr = digits.slice()
    arr[index] = char || ' '
    const next = arr.join('').trimEnd()
    update(next)
    if (char && index < length - 1) {
      inputs.current[index + 1]?.focus()
    }
  }

  const handleKeyDown = (index: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Backspace' && !digits[index].trim() && index > 0) {
      inputs.current[index - 1]?.focus()
    } else if (e.key === 'ArrowLeft' && index > 0) {
      inputs.current[index - 1]?.focus()
    } else if (e.key === 'ArrowRight' && index < length - 1) {
      inputs.current[index + 1]?.focus()
    }
  }

  const handlePaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    e.preventDefault()
    const pasted = e.clipboardData.getData('text').replace(/\D/g, '').slice(0, length)
    if (!pasted) return
    update(pasted)
    const nextIdx = Math.min(pasted.length, length - 1)
    inputs.current[nextIdx]?.focus()
  }

  return (
    <div
      style={{
        display:             'grid',
        gridTemplateColumns: `repeat(${length}, minmax(0, 1fr))`,
        gap:                 8,
      }}
      role="group"
      aria-label="Verification code"
    >
      {Array.from({ length }).map((_, i) => {
        const digit  = digits[i]?.trim() ?? ''
        const filled = Boolean(digit)
        return (
          <input
            key={i}
            ref={el => { inputs.current[i] = el }}
            type="text"
            inputMode="numeric"
            autoComplete={i === 0 ? 'one-time-code' : undefined}
            maxLength={1}
            value={digit}
            disabled={disabled}
            aria-invalid={error || undefined}
            aria-label={`Digit ${i + 1} of ${length}`}
            onChange={e => handleChange(i, e.target.value)}
            onKeyDown={e => handleKeyDown(i, e)}
            onPaste={handlePaste}
            onFocus={e => e.target.select()}
            style={{
              width:        '100%',
              height:       46,
              minWidth:     0,
              textAlign:    'center',
              fontFamily:   'var(--font-mono)',
              fontSize:     17,
              fontWeight:   600,
              color:        'var(--ink-900)',
              background:   filled ? 'var(--mon-50)' : '#fff',
              border:       `1px solid ${
                error
                  ? 'var(--color-red)'
                  : filled
                    ? 'var(--mon-600)'
                    : 'var(--color-border)'
              }`,
              borderRadius: 'var(--radius-md)',
              outline:      'none',
              padding:      0,
              transition:   'border-color var(--transition-fast), background var(--transition-fast), box-shadow var(--transition-fast)',
            }}
            onFocusCapture={(e) => {
              e.currentTarget.style.boxShadow = error
                ? 'var(--shadow-focus-danger)'
                : 'var(--shadow-focus)'
              e.target.select()
            }}
            onBlurCapture={(e) => {
              e.currentTarget.style.boxShadow = 'none'
            }}
          />
        )
      })}
    </div>
  )
}

export default OtpInput
