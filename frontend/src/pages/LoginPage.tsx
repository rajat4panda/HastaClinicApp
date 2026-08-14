/**
 * HASTA — Staff Login Page · Editorial Wellness
 *
 * Email + password → POST /auth/login → store tokens + user → navigate to
 * either the route they came from or /dashboard.
 *
 * Hooks + behaviour preserved verbatim:
 *   POST /auth/login                          ← unchanged
 *   useAuthStore().setAuth(user, accessToken) ← unchanged
 *   navigate(from, { replace: true })         ← unchanged
 *   zod schema                                ← unchanged
 *   error handling (Pydantic detail array + string fallback) ← unchanged
 */
import { useState } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { useMutation } from '@tanstack/react-query'
import {
  Eye, EyeOff, Loader2, Mail, KeyRound, AlertTriangle, ArrowRight,
} from 'lucide-react'
import { useAuthStore } from '@/stores/authStore'
import api from '@/lib/axios'

const schema = z.object({
  email:    z.string().email('Enter a valid email address'),
  password: z.string().min(8, 'Password must be at least 8 characters'),
})
type FormValues = z.infer<typeof schema>

// Matches backend LoginResponse schema exactly
interface LoginResponse {
  tokens: {
    access_token:  string
    refresh_token: string
    token_type:    string
    expires_in:    number
  }
  user: {
    id:        string
    email:     string
    full_name: string
    role:      string
    branch_id: string | null
    is_active: boolean
  }
}

export function LoginPage() {
  const navigate    = useNavigate()
  const location    = useLocation()
  const { setAuth } = useAuthStore()
  const [showPwd, setShowPwd] = useState(false)

  const from =
    (location.state as { from?: { pathname: string } })?.from?.pathname ?? '/dashboard'

  const {
    register, handleSubmit, formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema) })

  const loginMutation = useMutation({
    mutationFn: async (values: FormValues) => {
      const { data } = await api.post<LoginResponse>('/auth/login', values)
      return data
    },
    onSuccess: (data) => {
      // data.tokens.access_token — correctly nested from LoginResponse
      setAuth(data.user as any, data.tokens.access_token)
      navigate(from, { replace: true })
    },
  })

  return (
    <form
      onSubmit={handleSubmit((v) => loginMutation.mutate(v))}
      noValidate
      className="space-y-5"
    >
      {/* ── Header ────────────────────────────────────────────────────────── */}
      <header>
        <h2
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '22px',
            fontWeight: 400,
            color: 'var(--ink-900)',
            letterSpacing: '-0.015em',
            lineHeight: 1.2,
          }}
        >
          Welcome back
        </h2>
        <p
          className="mt-1"
          style={{
            fontSize: '13px',
            color: 'var(--ink-500)',
            letterSpacing: '-0.005em',
          }}
        >
          Enter your clinic credentials to continue.
        </p>
      </header>

      {/* ── Auth error banner ────────────────────────────────────────────── */}
      {loginMutation.isError && (
        <div
          className="rounded-lg px-3.5 py-3 flex items-start gap-2.5 lp-fade-in"
          style={{
            background: 'var(--kumkum-50)',
            border: '1px solid var(--kumkum-200)',
          }}
          role="alert"
        >
          <AlertTriangle
            size={14}
            className="shrink-0 mt-0.5"
            style={{ color: 'var(--kumkum-600)' }}
          />
          <span
            style={{
              fontSize: '12.5px',
              color: 'var(--kumkum-700)',
              letterSpacing: '-0.005em',
              lineHeight: 1.45,
            }}
          >
            {(() => {
              const detail = (loginMutation.error as any)?.response?.data?.detail
              if (Array.isArray(detail)) {
                return detail.map((e: any) => e.msg ?? String(e)).join(' · ')
              }
              return typeof detail === 'string' ? detail : 'Invalid email or password'
            })()}
          </span>
        </div>
      )}

      {/* ── Email ────────────────────────────────────────────────────────── */}
      <Field
        id="email"
        label="Email address"
        icon={<Mail size={12} />}
        error={errors.email?.message}
      >
        <input
          id="email"
          type="email"
          autoComplete="email"
          autoFocus
          {...register('email')}
          placeholder="you@clinic.com"
          className="w-full rounded-lg pl-9 pr-3 py-2.5 text-[13.5px] transition-shadow duration-considered"
          style={{
            background: 'white',
            border: `1px solid ${errors.email ? 'var(--kumkum-300)' : 'var(--linen-300)'}`,
            color: 'var(--ink-900)',
            letterSpacing: '-0.005em',
          }}
          onFocus={focusRing}
          onBlur={blurRing}
        />
      </Field>

      {/* ── Password ─────────────────────────────────────────────────────── */}
      <Field
        id="password"
        label="Password"
        icon={<KeyRound size={12} />}
        error={errors.password?.message}
        trailing={
          <button
            type="button"
            onClick={() => setShowPwd((p) => !p)}
            tabIndex={-1}
            aria-label={showPwd ? 'Hide password' : 'Show password'}
            className="rounded-md transition-colors duration-decisive p-1"
            style={{ color: 'var(--ink-400)' }}
            onMouseEnter={(e) => { e.currentTarget.style.color = 'var(--ink-700)' }}
            onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--ink-400)' }}
          >
            {showPwd ? <EyeOff size={15} /> : <Eye size={15} />}
          </button>
        }
      >
        <input
          id="password"
          type={showPwd ? 'text' : 'password'}
          autoComplete="current-password"
          {...register('password')}
          placeholder="••••••••"
          className="w-full rounded-lg pl-9 pr-10 py-2.5 text-[13.5px] transition-shadow duration-considered"
          style={{
            background: 'white',
            border: `1px solid ${errors.password ? 'var(--kumkum-300)' : 'var(--linen-300)'}`,
            color: 'var(--ink-900)',
            letterSpacing: '-0.005em',
            fontFamily: showPwd ? 'var(--font-sans)' : 'var(--font-mono)',
          }}
          onFocus={focusRing}
          onBlur={blurRing}
        />
      </Field>

      {/* ── Submit ───────────────────────────────────────────────────────── */}
      <button
        type="submit"
        disabled={loginMutation.isPending}
        className="w-full inline-flex items-center justify-center gap-1.5 rounded-full px-4 py-2.5 text-[13.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-60 disabled:cursor-not-allowed"
        style={{
          background: 'var(--mon-800)',
          color: 'var(--linen-50)',
          boxShadow:
            '0 1px 0 rgba(255,255,255,0.10) inset, 0 1px 2px rgba(11,24,17,0.30)',
          letterSpacing: '-0.005em',
        }}
      >
        {loginMutation.isPending ? (
          <>
            <Loader2 size={14} className="animate-spin" />
            Signing in…
          </>
        ) : (
          <>
            Sign in
            <ArrowRight size={13} />
          </>
        )}
      </button>

      {/* ── Helper line ──────────────────────────────────────────────────── */}
      <p
        className="text-center"
        style={{
          fontSize: '11.5px',
          color: 'var(--ink-400)',
          letterSpacing: '-0.005em',
        }}
      >
        Trouble signing in? Contact your clinic administrator.
      </p>

      <style>{`
        @keyframes lp-fadein {
          from { opacity: 0; transform: translateY(-4px); }
          to   { opacity: 1; transform: none; }
        }
        .lp-fade-in { animation: lp-fadein 0.24s ease; }
      `}</style>
    </form>
  )
}

// ─── Field primitive ──────────────────────────────────────────────────────────
//
// Wraps an input with a label, leading icon, optional trailing element
// (e.g. password show/hide button), and an error caption. Uses a nested
// relative container around the input so left/right children align with
// the input itself, not with the label-plus-input combined height.

function Field({
  id, label, icon, error, trailing, children,
}: {
  id:        string
  label:     string
  icon:      React.ReactNode
  error?:    string
  trailing?: React.ReactNode
  children:  React.ReactNode
}) {
  return (
    <div>
      <label
        htmlFor={id}
        className="block mb-1.5"
        style={{
          fontSize: '10.5px',
          fontWeight: 600,
          letterSpacing: '0.12em',
          color: 'var(--ink-500)',
          textTransform: 'uppercase',
        }}
      >
        {label}
      </label>

      {/* Input wrapper — keeps icons positioned relative to the input only */}
      <div className="relative">
        <span
          aria-hidden
          className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none flex items-center"
          style={{ color: 'var(--ink-400)' }}
        >
          {icon}
        </span>
        {children}
        {trailing && (
          <span className="absolute right-2 top-1/2 -translate-y-1/2 flex items-center">
            {trailing}
          </span>
        )}
      </div>

      {error && (
        <p
          className="mt-1.5 flex items-center gap-1"
          style={{
            fontSize: '11px',
            color: 'var(--kumkum-600)',
            letterSpacing: '-0.005em',
          }}
        >
          <AlertTriangle size={10} />
          {error}
        </p>
      )}
    </div>
  )
}

function focusRing(e: React.FocusEvent<HTMLInputElement>) {
  e.currentTarget.style.borderColor = 'var(--mon-500)'
  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
}

function blurRing(e: React.FocusEvent<HTMLInputElement>) {
  e.currentTarget.style.boxShadow = 'none'
  // Border color reset is handled by inline style derived from `errors`
}
