/**
 * CustomerCallbackSheet — P2-09, Crest enterprise edition.
 *
 * Bottom sheet containing the callback request form. Opened by the floating
 * button on CustomerHomePhase2A.
 *
 * Mechanics preserved byte-for-byte:
 *   - States: idle / submitting / success / error
 *   - API: POST /api/v1/public/callback-request (no auth)
 *   - Body: { name, phone, preferred_time?, source: "customer_app" }
 *   - Validation: name min 2 chars, phone min 7 digits
 *
 * Visual layer rebuilt:
 *   - Inter 600 thank-you headline (was Fraunces italic 26px)
 *   - Time chips repointed to Crest blue active state
 *   - Error banner uses red palette (was warm sem-attention)
 *   - Check icon bubble uses Crest blue tint
 */
import { useState } from 'react'
import { Check, Phone } from 'lucide-react'
import { Sheet }  from '@/customer/components/ui/Sheet'
import { Input }  from '@/customer/components/ui/Input'
import { Button } from '@/customer/components/ui/Button'

// ── Types ─────────────────────────────────────────────────────────────────────

type PreferredTime = 'Morning' | 'Afternoon' | 'Evening'
type FormState     = 'idle' | 'submitting' | 'success' | 'error'

interface Props {
  open:         boolean
  onOpenChange: (open: boolean) => void
}

// ── Constants ─────────────────────────────────────────────────────────────────

const TIME_OPTIONS: PreferredTime[] = ['Morning', 'Afternoon', 'Evening']

const TIME_LABELS: Record<PreferredTime, string> = {
  Morning:   'Morning  ·  9 am – 12 pm',
  Afternoon: 'Afternoon  ·  12 – 5 pm',
  Evening:   'Evening  ·  5 – 7 pm',
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function validatePhone(v: string): string | null {
  const digits = v.replace(/\D/g, '')
  if (!v.trim()) return 'Phone number is required'
  if (digits.length < 7) return 'Enter a valid phone number'
  return null
}

function validateName(v: string): string | null {
  if (!v.trim()) return 'Name is required'
  if (v.trim().length < 2) return 'Name must be at least 2 characters'
  return null
}

// ── TimeChip ──────────────────────────────────────────────────────────────────

function TimeChip({
  label, selected, onClick,
}: {
  label:    string
  selected: boolean
  onClick:  () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={selected}
      style={{
        flex:           1,
        padding:        '9px 0',
        borderRadius:   'var(--radius-md)',
        border:         `1px solid ${selected ? 'var(--mon-700)' : 'var(--color-border)'}`,
        background:     selected ? 'var(--color-primary-lt)' : '#fff',
        color:          selected ? 'var(--color-primary-ink)' : 'var(--ink-700)',
        fontFamily:     'var(--font-sans)',
        fontSize:       12.5,
        fontWeight:     selected ? 600 : 400,
        letterSpacing:  '-0.005em',
        cursor:         'pointer',
        transition:     'background var(--transition-fast), border-color var(--transition-fast), color var(--transition-fast)',
      }}
    >
      {label.split('  ·  ')[0]}
    </button>
  )
}

// ── Thank-you screen ──────────────────────────────────────────────────────────

function ThankYou({ onClose }: { onClose: () => void }) {
  return (
    <div
      style={{
        display:        'flex',
        flexDirection:  'column',
        alignItems:     'center',
        textAlign:      'center',
        padding:        '12px 0 8px',
        animation:      'callback-fadein 0.25s ease',
        fontFamily:     'var(--font-sans)',
      }}
    >
      <div
        style={{
          width:          56,
          height:         56,
          borderRadius:   '50%',
          background:     'var(--color-primary-lt)',
          color:          'var(--color-primary-dk)',
          display:        'flex',
          alignItems:     'center',
          justifyContent: 'center',
          marginBottom:   18,
        }}
        aria-hidden
      >
        <Check size={24} strokeWidth={2.2} />
      </div>

      <h2
        style={{
          fontFamily:    'var(--font-sans)',
          fontSize:      22,
          fontWeight:    600,
          color:         'var(--ink-900)',
          letterSpacing: '-0.02em',
          margin:        0,
          marginBottom:  10,
          lineHeight:    1.2,
        }}
      >
        We'll be in touch.
      </h2>

      <p
        style={{
          fontSize:     13.5,
          color:        'var(--ink-500)',
          lineHeight:   1.6,
          margin:       0,
          marginBottom: 26,
          maxWidth:     280,
        }}
      >
        Your request has been received. Our team will call you back within
        2 hours during clinic hours.
      </p>

      <Button variant="secondary" size="md" fullWidth onClick={onClose}>
        Done
      </Button>
    </div>
  )
}

// ── Main component ────────────────────────────────────────────────────────────

export function CustomerCallbackSheet({ open, onOpenChange }: Props) {
  const [name,          setName]          = useState('')
  const [phone,         setPhone]         = useState('')
  const [preferredTime, setPreferredTime] = useState<PreferredTime | null>(null)
  const [nameError,     setNameError]     = useState<string | null>(null)
  const [phoneError,    setPhoneError]    = useState<string | null>(null)
  const [formState,     setFormState]     = useState<FormState>('idle')
  const [apiError,      setApiError]      = useState<string | null>(null)

  function resetForm() {
    setName('');  setPhone('');  setPreferredTime(null)
    setNameError(null);  setPhoneError(null)
    setFormState('idle');  setApiError(null)
  }

  function handleClose(open: boolean) {
    if (!open) {
      setTimeout(resetForm, 350)
    }
    onOpenChange(open)
  }

  async function handleSubmit() {
    const ne = validateName(name)
    const pe = validatePhone(phone)
    setNameError(ne);  setPhoneError(pe)
    if (ne || pe) return

    setFormState('submitting')
    setApiError(null)

    try {
      const res = await fetch('/api/v1/public/callback-request', {
        method:  'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name:           name.trim(),
          phone:          phone.trim(),
          preferred_time: preferredTime ?? undefined,
          source:         'customer_app',
        }),
      })

      if (!res.ok) {
        const data = await res.json().catch(() => ({}))
        throw new Error(data?.detail ?? `Request failed (${res.status})`)
      }

      setFormState('success')
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Something went wrong. Please try again.'
      setApiError(msg)
      setFormState('error')
    }
  }

  const isSubmitting = formState === 'submitting'
  const isSuccess    = formState === 'success'

  return (
    <>
      <Sheet
        open={open}
        onOpenChange={handleClose}
        title={isSuccess ? undefined : 'Request a callback'}
        description={
          isSuccess ? undefined
            : 'Leave your number and we\'ll call you back during clinic hours.'
        }
      >
        {isSuccess ? (
          <ThankYou onClose={() => handleClose(false)} />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 18, fontFamily: 'var(--font-sans)' }}>

            <Input
              label="Your name"
              placeholder="e.g. Priya Nair"
              value={name}
              onChange={e => { setName(e.target.value); setNameError(null) }}
              error={nameError ?? undefined}
              disabled={isSubmitting}
              autoComplete="name"
            />

            <Input
              label="Mobile number"
              placeholder="e.g. 98765 43210"
              type="tel"
              inputMode="tel"
              value={phone}
              onChange={e => { setPhone(e.target.value); setPhoneError(null) }}
              error={phoneError ?? undefined}
              hint="We'll only call — never spam."
              disabled={isSubmitting}
              autoComplete="tel"
              leadingIcon={<Phone size={14} strokeWidth={1.75} />}
            />

            {/* Preferred time */}
            <div>
              <div
                style={{
                  fontSize:      11,
                  fontWeight:    500,
                  color:         'var(--ink-500)',
                  letterSpacing: '0.06em',
                  textTransform: 'uppercase',
                  marginBottom:  8,
                }}
              >
                Best time to call{' '}
                <span style={{ fontWeight: 400, textTransform: 'none', letterSpacing: 0, color: 'var(--ink-400)' }}>
                  (optional)
                </span>
              </div>
              <div style={{ display: 'flex', gap: 8 }}>
                {TIME_OPTIONS.map(opt => (
                  <TimeChip
                    key={opt}
                    label={TIME_LABELS[opt]}
                    selected={preferredTime === opt}
                    onClick={() =>
                      setPreferredTime(prev => (prev === opt ? null : opt))
                    }
                  />
                ))}
              </div>
            </div>

            {/* API error */}
            {apiError && (
              <div
                role="alert"
                style={{
                  padding:      '10px 14px',
                  borderRadius: 'var(--radius-md)',
                  background:   'var(--color-red-lt)',
                  color:        'var(--color-red)',
                  border:       '1px solid rgba(190, 58, 58, 0.18)',
                  fontSize:     12.5,
                  lineHeight:   1.5,
                }}
              >
                {apiError}
              </div>
            )}

            {/* Submit */}
            <Button
              variant="primary"
              size="lg"
              fullWidth
              loading={isSubmitting}
              disabled={isSubmitting}
              onClick={handleSubmit}
              style={{ marginTop: 4 }}
            >
              {isSubmitting ? 'Sending…' : 'Send request'}
            </Button>

          </div>
        )}
      </Sheet>

      <style>{`
        @keyframes callback-fadein {
          from { opacity: 0; transform: translateY(8px); }
          to   { opacity: 1; transform: translateY(0); }
        }
      `}</style>
    </>
  )
}
