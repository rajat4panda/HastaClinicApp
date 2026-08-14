/**
 * CustomerLoginPage — Crest enterprise edition.
 *
 * Flat, focused login screen. Single column on every viewport.
 * Removed the marketing hero panel — that was editorial brand pattern,
 * not enterprise. The page now reads as a professional clinic portal.
 *
 * OTP flow logic is unchanged — only the visual layer was rebuilt.
 *   POST /api/v1/customer/auth/send-otp
 *   POST /api/v1/customer/auth/verify-otp
 */
import { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import axios from 'axios'
import { useCustomerAuthStore } from '@/customer/auth/customerAuthStore'
import type { CustomerAuthResponse, SendOTPRequest, VerifyOTPRequest } from '@/customer/types'
import { ArrowRight, ArrowLeft, ShieldCheck } from 'lucide-react'

type Step = 'phone' | 'otp'

export default function CustomerLoginPage() {
  const navigate = useNavigate()
  const setAuth  = useCustomerAuthStore(s => s.setAuth)

  const [step, setStep]         = useState<Step>('phone')
  const [phone, setPhone]       = useState('')
  const [otp, setOtp]           = useState(['', '', '', '', '', ''])
  const [loading, setLoading]   = useState(false)
  const [error, setError]       = useState<string | null>(null)
  const [cooldown, setCooldown] = useState(0)

  const otpRefs = useRef<(HTMLInputElement | null)[]>([])

  useEffect(() => {
    if (cooldown <= 0) return
    const t = setTimeout(() => setCooldown(c => c - 1), 1000)
    return () => clearTimeout(t)
  }, [cooldown])

  // ── Send OTP ──────────────────────────────────────────────────────────
  const handleSendOTP = async () => {
    const digits = phone.replace(/\D/g, '')
    if (digits.length !== 10) {
      setError('Please enter a valid 10-digit mobile number.')
      return
    }
    setError(null); setLoading(true)
    try {
      const payload: SendOTPRequest = { phone: digits }
      await axios.post('/api/v1/customer/auth/send-otp', payload)
      setStep('otp')
      setCooldown(60)
      setTimeout(() => otpRefs.current[0]?.focus(), 100)
    } catch (err: any) {
      setError(err.response?.data?.detail ?? 'Failed to send OTP. Please try again.')
    } finally { setLoading(false) }
  }

  // ── OTP input handlers ───────────────────────────────────────────────
  const handleOtpChange = (i: number, v: string) => {
    if (!/^\d*$/.test(v)) return
    const next = [...otp]
    next[i] = v.slice(-1)
    setOtp(next)
    if (v && i < 5) otpRefs.current[i + 1]?.focus()
  }
  const handleOtpKeyDown = (i: number, e: React.KeyboardEvent) => {
    if (e.key === 'Backspace' && !otp[i] && i > 0) otpRefs.current[i - 1]?.focus()
  }
  const handleOtpPaste = (e: React.ClipboardEvent) => {
    const p = e.clipboardData.getData('text').replace(/\D/g, '').slice(0, 6)
    if (p.length === 6) { setOtp(p.split('')); otpRefs.current[5]?.focus() }
  }

  // ── Verify OTP ───────────────────────────────────────────────────────
  const handleVerifyOTP = async () => {
    const s = otp.join('')
    if (s.length !== 6) { setError('Please enter the 6-digit code.'); return }
    setError(null); setLoading(true)
    try {
      const payload: VerifyOTPRequest = { phone: phone.replace(/\D/g, ''), otp: s }
      const { data } = await axios.post<CustomerAuthResponse>(
        '/api/v1/customer/auth/verify-otp', payload,
      )
      setAuth(data.customer, data.tokens.access_token, data.tokens.refresh_token)
      navigate('/customer/home', { replace: true })
    } catch (err: any) {
      setError(err.response?.data?.detail ?? 'Invalid code. Please try again.')
      setOtp(['', '', '', '', '', ''])
      otpRefs.current[0]?.focus()
    } finally { setLoading(false) }
  }

  return (
    <div
      className="min-h-screen flex items-center justify-center px-5 py-12"
      style={{ background: 'var(--color-bg)' }}
    >
      <div className="w-full max-w-md">
        {/* ── Brand mark ─────────────────────────────────────────────── */}
        <div className="flex items-center gap-3 mb-10">
          <div
            className="w-10 h-10 rounded-[10px] flex items-center justify-center"
            style={{
              background: 'var(--mon-700)',
              color: '#fff',
              fontSize: '17px',
              fontWeight: 600,
              letterSpacing: '-0.01em',
            }}
          >
            H
          </div>
          <div className="leading-none">
            <p
              style={{
                fontSize: '16px',
                fontWeight: 600,
                color: 'var(--ink-900)',
                letterSpacing: '-0.01em',
              }}
            >
              HASTA
            </p>
            <p
              className="mt-1.5"
              style={{
                fontSize: '10px',
                color: 'var(--ink-400)',
                letterSpacing: '0.16em',
                textTransform: 'uppercase',
                fontWeight: 500,
              }}
            >
              Patient Portal
            </p>
          </div>
        </div>

        {/* ── Card ──────────────────────────────────────────────────── */}
        <div
          className="rounded-[14px] p-7 lg:p-8"
          style={{
            background: '#fff',
            border: '1px solid var(--color-border)',
            boxShadow: 'var(--shadow-card)',
          }}
        >
          {step === 'phone' ? (
            <>
              <h1
                style={{
                  fontSize: '22px',
                  fontWeight: 600,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.015em',
                  lineHeight: 1.2,
                }}
              >
                Sign in
              </h1>
              <p
                className="mt-1.5"
                style={{ fontSize: '13px', color: 'var(--ink-400)' }}
              >
                Enter your registered mobile number to continue.
              </p>

              <Label>Mobile number</Label>
              <div
                className="flex rounded-[8px] overflow-hidden mt-1.5 transition-shadow"
                style={{
                  background: '#fff',
                  border: '1px solid var(--color-border)',
                }}
              >
                <span
                  className="flex items-center px-3.5"
                  style={{
                    fontSize: '13px',
                    fontWeight: 500,
                    color: 'var(--ink-600)',
                    background: 'var(--linen-100)',
                    borderRight: '1px solid var(--color-border)',
                  }}
                >
                  +91
                </span>
                <input
                  type="tel"
                  inputMode="numeric"
                  maxLength={10}
                  value={phone}
                  onChange={e => setPhone(e.target.value.replace(/\D/g, '').slice(0, 10))}
                  onKeyDown={e => e.key === 'Enter' && handleSendOTP()}
                  placeholder="98765 43210"
                  autoFocus
                  className="flex-1 outline-none px-3.5 py-2.5"
                  style={{
                    fontSize: '14px',
                    color: 'var(--ink-900)',
                    background: 'transparent',
                  }}
                />
              </div>

              {error && <InlineError message={error} />}

              <PrimaryButton
                onClick={handleSendOTP}
                disabled={loading || phone.replace(/\D/g, '').length !== 10}
                className="mt-5"
              >
                {loading ? 'Sending code…' : (
                  <>Send code <ArrowRight size={15} strokeWidth={2} /></>
                )}
              </PrimaryButton>

              <p
                className="mt-5"
                style={{
                  fontSize: '11.5px',
                  color: 'var(--ink-400)',
                  lineHeight: 1.55,
                }}
              >
                We'll send a one-time password to your number.
                By continuing you agree to our terms of service.
              </p>
            </>
          ) : (
            <>
              <button
                onClick={() => { setStep('phone'); setOtp(['','','','','','']); setError(null) }}
                className="inline-flex items-center gap-1.5 mb-5 transition-colors"
                style={{
                  fontSize: '12.5px',
                  color: 'var(--ink-500)',
                  fontWeight: 500,
                }}
                onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--ink-800)' }}
                onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--ink-500)' }}
              >
                <ArrowLeft size={13} strokeWidth={2} />
                Change number
              </button>

              <h1
                style={{
                  fontSize: '22px',
                  fontWeight: 600,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.015em',
                  lineHeight: 1.2,
                }}
              >
                Verification code
              </h1>
              <p
                className="mt-1.5"
                style={{ fontSize: '13px', color: 'var(--ink-400)' }}
              >
                We sent a 6-digit code to{' '}
                <span style={{ color: 'var(--ink-800)', fontWeight: 500, fontFamily: 'var(--font-mono)' }}>
                  +91 {phone}
                </span>
              </p>

              <Label className="mt-5">Enter code</Label>
              <div
                className="grid grid-cols-6 gap-2 mt-1.5"
                onPaste={handleOtpPaste}
              >
                {otp.map((d, i) => (
                  <input
                    key={i}
                    ref={el => { otpRefs.current[i] = el }}
                    type="text"
                    inputMode="numeric"
                    maxLength={1}
                    value={d}
                    onChange={e => handleOtpChange(i, e.target.value)}
                    onKeyDown={e => handleOtpKeyDown(i, e)}
                    className="w-full text-center outline-none transition-shadow"
                    style={{
                      fontSize: '18px',
                      fontWeight: 600,
                      fontFamily: 'var(--font-mono)',
                      color: 'var(--ink-900)',
                      background: '#fff',
                      border: '1px solid var(--color-border)',
                      borderRadius: '8px',
                      height: '48px',
                      minWidth: 0,
                      letterSpacing: '0.02em',
                      padding: 0,
                    }}
                    onFocus={(e) => {
                      e.currentTarget.style.borderColor = 'var(--mon-600)'
                      e.currentTarget.style.boxShadow   = 'var(--shadow-focus)'
                    }}
                    onBlur={(e) => {
                      e.currentTarget.style.borderColor = 'var(--color-border)'
                      e.currentTarget.style.boxShadow   = 'none'
                    }}
                  />
                ))}
              </div>

              {error && <InlineError message={error} />}

              <PrimaryButton
                onClick={handleVerifyOTP}
                disabled={loading || otp.join('').length !== 6}
                className="mt-5"
              >
                {loading ? 'Verifying…' : 'Verify and continue'}
              </PrimaryButton>

              <div
                className="mt-4 flex items-center justify-between"
                style={{ fontSize: '12px' }}
              >
                <span style={{ color: 'var(--ink-400)' }}>
                  Didn't get it?
                </span>
                <button
                  onClick={handleSendOTP}
                  disabled={cooldown > 0 || loading}
                  style={{
                    color: cooldown > 0 ? 'var(--ink-400)' : 'var(--mon-700)',
                    fontWeight: 500,
                    cursor: cooldown > 0 ? 'not-allowed' : 'pointer',
                  }}
                >
                  {cooldown > 0 ? `Resend in ${cooldown}s` : 'Resend code'}
                </button>
              </div>
            </>
          )}
        </div>

        {/* ── Footer trust line ─────────────────────────────────────── */}
        <div
          className="flex items-center gap-1.5 mt-6 px-1"
          style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}
        >
          <ShieldCheck size={13} strokeWidth={1.75} />
          Secured by one-time password · Your data is encrypted
        </div>
      </div>
    </div>
  )
}

// ── Local primitives ───────────────────────────────────────────────────────

function Label({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <label
      className={`block ${className ?? ''}`}
      style={{
        fontSize: '11px',
        fontWeight: 500,
        letterSpacing: '0.06em',
        textTransform: 'uppercase',
        color: 'var(--ink-500)',
        marginTop: className?.includes('mt-') ? undefined : '20px',
      }}
    >
      {children}
    </label>
  )
}

function PrimaryButton({
  children, onClick, disabled, className,
}: {
  children: React.ReactNode
  onClick: () => void
  disabled?: boolean
  className?: string
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className={`w-full inline-flex items-center justify-center gap-2 rounded-[8px] py-2.5 transition-colors disabled:cursor-not-allowed ${className ?? ''}`}
      style={{
        fontSize: '13.5px',
        fontWeight: 500,
        letterSpacing: '-0.005em',
        background: disabled ? 'var(--ink-200)' : 'var(--mon-700)',
        color: disabled ? 'var(--ink-400)' : '#fff',
        boxShadow: disabled ? 'none' : 'var(--shadow-xs)',
      }}
      onMouseEnter={(e) => {
        if (!disabled) e.currentTarget.style.background = 'var(--mon-800)'
      }}
      onMouseLeave={(e) => {
        if (!disabled) e.currentTarget.style.background = 'var(--mon-700)'
      }}
    >
      {children}
    </button>
  )
}

function InlineError({ message }: { message: string }) {
  return (
    <p
      className="mt-3 rounded-[8px] px-3 py-2"
      style={{
        fontSize: '12.5px',
        background: 'var(--color-red-lt)',
        color: 'var(--color-red)',
        border: '1px solid rgba(190, 58, 58, 0.18)',
        lineHeight: 1.5,
      }}
    >
      {message}
    </p>
  )
}
