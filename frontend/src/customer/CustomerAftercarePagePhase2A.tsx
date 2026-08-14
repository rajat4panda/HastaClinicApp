/**
 * CustomerAftercarePagePhase2A — P2-13.
 *
 * Shown after a COMPLETED appointment. Displays:
 *   - Aftercare instructions snapshotted from the service at booking time
 *   - Warning signs section with clinic contact CTA
 *   - "Request follow-up" CTA that fires a callback request to staff
 *
 * Route: /customer/aftercare/:appointmentId
 *
 * Data: GET /api/v1/customer/appointments/:id
 * Follow-up: POST /api/v1/public/callback-request (source: "aftercare_followup")
 */

import { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useQuery }                from '@tanstack/react-query'
import { ArrowLeft, Phone, AlertTriangle, CheckCircle2, MessageCircle } from 'lucide-react'

import { Button, Card, Toast } from '@/customer/components/ui'
import { useStrings }           from '@/lib/strings'
import { useCustomerAuthStore } from '@/customer/auth/customerAuthStore'
import { customerStorage }      from '@/customer/lib/customerStorage'

/* ─── Types ──────────────────────────────────────────────────────────────── */

interface AppointmentDetail {
  id:               string
  treatment_type:   string | null
  appointment_date: string
  status:           string
  doctor:           { id: string; full_name: string } | null
  aftercare_notes:  string | null
}

/* ─── API helpers ─────────────────────────────────────────────────────────── */

const BASE = '/api/v1/customer'

async function tryRefresh(): Promise<string | null> {
  const rt = customerStorage.loadRefreshToken()
  if (!rt) return null
  try {
    const res = await fetch(`${BASE}/auth/refresh`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: rt }),
    })
    if (!res.ok) return null
    const data = await res.json()
    customerStorage.saveTokens(data.access_token, data.refresh_token)
    return data.access_token as string
  } catch { return null }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const token = customerStorage.loadAccessToken()
  let res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init?.headers,
    },
  })
  if (res.status === 401) {
    const nt = await tryRefresh()
    if (!nt) { customerStorage.clear(); window.location.href = '/customer/login'; throw new Error('unauthenticated') }
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${nt}`, ...init?.headers },
    })
  }
  if (!res.ok) { const d = await res.json().catch(() => ({})); throw new Error(d?.detail ?? `HTTP ${res.status}`) }
  return res.json()
}

/* ─── Section heading helper ─────────────────────────────────────────────── */

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <div
      style={{
        fontFamily: "'Inter', sans-serif",
        fontSize: 10, fontWeight: 500, letterSpacing: '0.15em',
        textTransform: 'uppercase', color: 'var(--ink-500)',
        marginBottom: 10,
      }}
    >
      {children}
    </div>
  )
}

/* ─── Screen ─────────────────────────────────────────────────────────────── */

export default function CustomerAftercarePagePhase2A() {
  const { appointmentId } = useParams<{ appointmentId: string }>()
  const navigate          = useNavigate()
  const { t }             = useStrings()
  const customer          = useCustomerAuthStore(s => s.customer)

  const [followUpSent,  setFollowUpSent]  = useState(false)
  const [followUpBusy,  setFollowUpBusy]  = useState(false)
  const [toastOpen,     setToastOpen]     = useState(false)
  const [toastMsg,      setToastMsg]      = useState('')
  const [toastVariant,  setToastVariant]  = useState<'success' | 'error'>('success')

  const { data: appt, isLoading, isError } = useQuery<AppointmentDetail>({
    queryKey: ['customer-aftercare', appointmentId],
    queryFn:  () => apiFetch(`/appointments/${appointmentId}`),
    enabled:  !!appointmentId,
    staleTime: 5 * 60 * 1000,
  })

  async function handleFollowUp() {
    if (!customer || followUpSent) return
    setFollowUpBusy(true)
    try {
      const treatmentName = appt?.treatment_type ?? 'my treatment'
      const doctorName    = appt?.doctor?.full_name

      await fetch('/api/v1/public/callback-request', {
        method:  'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name:   customer.full_name,
          phone:  customer.phone,
          notes:  `Follow-up request after ${treatmentName}${doctorName ? ` with Dr. ${doctorName}` : ''}.`,
          source: 'aftercare_followup',
        }),
      })
      setFollowUpSent(true)
      setToastMsg('Follow-up request sent. We\'ll be in touch soon.')
      setToastVariant('success')
      setToastOpen(true)
    } catch {
      setToastMsg('Something went wrong. Please call us directly.')
      setToastVariant('error')
      setToastOpen(true)
    } finally {
      setFollowUpBusy(false)
    }
  }

  /* ── Loading ──────────────────────────────────────────────────────────── */
  if (isLoading) {
    return (
      <div style={{ maxWidth: 680, margin: '0 auto', padding: '24px 20px 80px', background: 'var(--linen-50)', minHeight: '100vh' }}>
        {[240, 160, 120].map((h, i) => (
          <div key={i} aria-busy style={{ height: h, background: 'var(--linen-100)', borderRadius: 'var(--r-surface)', opacity: 0.6, marginBottom: 16 }} />
        ))}
      </div>
    )
  }

  /* ── Error / not found ────────────────────────────────────────────────── */
  if (isError || !appt) {
    return (
      <div style={{ maxWidth: 680, margin: '0 auto', padding: '24px 20px 80px', background: 'var(--linen-50)', minHeight: '100vh' }}>
        <Button variant="ghost" size="sm" leadingIcon={<ArrowLeft size={14} strokeWidth={1.75} />} onClick={() => navigate('/customer/appointments')}>
          Back
        </Button>
        <p style={{ fontFamily: "'Inter', sans-serif", fontSize: 14, color: 'var(--ink-500)', marginTop: 32 }}>
          We couldn't load your aftercare details. Please call us if you have questions.
        </p>
      </div>
    )
  }

  const doctorFirstName = appt.doctor?.full_name?.split(' ')[0] ?? 'your doctor'
  const treatmentName   = appt.treatment_type ?? 'your treatment'
  const hasAftercare    = !!appt.aftercare_notes?.trim()

  return (
    <div
      style={{
        maxWidth: 680,
        margin: '0 auto',
        padding: '24px 20px 100px',
        background: 'var(--linen-50)',
        minHeight: '100vh',
      }}
    >
      {/* ─── Back link ──────────────────────────────────────────────────── */}
      <div style={{ marginBottom: 24 }}>
        <Button
          variant="ghost"
          size="sm"
          leadingIcon={<ArrowLeft size={14} strokeWidth={1.75} />}
          onClick={() => navigate('/customer/appointments')}
        >
          {t('customer.aftercare.backLabel')}
        </Button>
      </div>

      {/* ─── Hero ───────────────────────────────────────────────────────── */}
      <header style={{ marginBottom: 32 }}>
        <div
          style={{
            fontFamily: "'Inter', sans-serif",
            fontSize: 11, fontWeight: 500, letterSpacing: '0.15em',
            textTransform: 'uppercase', color: 'var(--mon-600)', marginBottom: 8,
          }}
        >
          {t('customer.aftercare.eyebrow')}
        </div>
        <h1
          style={{
            fontFamily: 'var(--font-display)',
            fontWeight: 400, fontStyle: 'italic',
            fontSize: 38, lineHeight: 1.1,
            letterSpacing: '-0.02em',
            color: 'var(--ink-800)',
            margin: 0, marginBottom: 8,
          }}
        >
          {t('customer.aftercare.title', { doctor: doctorFirstName })}
        </h1>
        <p
          style={{
            fontFamily: "'Inter', sans-serif",
            fontSize: 14, color: 'var(--ink-500)', lineHeight: 1.6,
            margin: 0,
          }}
        >
          Following your <strong style={{ color: 'var(--ink-700)' }}>{treatmentName}</strong>.
        </p>
      </header>

      {/* ─── Care instructions ──────────────────────────────────────────── */}
      {hasAftercare ? (
        <section style={{ marginBottom: 24 }}>
          <SectionLabel>{t('customer.aftercare.todayLabel')}</SectionLabel>
          <Card variant="subtle-success" padding="md">
            <div
              style={{
                fontFamily: "'Inter', sans-serif",
                fontSize: 14, lineHeight: 1.75,
                color: 'var(--mon-800)',
                whiteSpace: 'pre-wrap',
              }}
            >
              {appt.aftercare_notes}
            </div>
          </Card>
        </section>
      ) : (
        <section style={{ marginBottom: 24 }}>
          <Card variant="subtle-success" padding="md">
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
              <CheckCircle2 size={18} strokeWidth={1.75} style={{ color: 'var(--mon-600)', flexShrink: 0, marginTop: 1 }} />
              <div
                style={{
                  fontFamily: "'Inter', sans-serif",
                  fontSize: 14, lineHeight: 1.7, color: 'var(--mon-800)',
                }}
              >
                Your care team will share specific aftercare guidance before you leave today. In general, rest well, stay hydrated, and avoid strenuous activity for 24 hours.
              </div>
            </div>
          </Card>
        </section>
      )}

      {/* ─── Warning signs ──────────────────────────────────────────────── */}
      <section style={{ marginBottom: 24 }}>
        <SectionLabel>{t('customer.aftercare.warningLabel')}</SectionLabel>
        <Card variant="subtle-caution" padding="md">
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
            <AlertTriangle size={18} strokeWidth={1.75} style={{ color: 'var(--sem-caution)', flexShrink: 0, marginTop: 1 }} />
            <div>
              <div
                style={{
                  fontFamily: "'Inter', sans-serif",
                  fontSize: 13, lineHeight: 1.7, color: 'var(--sem-caution-ink)',
                }}
              >
                Call us immediately if you notice: unusual pain or swelling, signs of infection, allergic reaction, or anything that feels unexpected.
              </div>
              <div style={{ marginTop: 10 }}>
                <Button
                  variant="secondary"
                  size="sm"
                  leadingIcon={<Phone size={14} strokeWidth={1.75} />}
                  onClick={() => window.open('tel:+914842221234')}
                >
                  {t('system.supportPhone')}
                </Button>
              </div>
            </div>
          </div>
        </Card>
      </section>

      {/* ─── Signoff ────────────────────────────────────────────────────── */}
      <div
        style={{
          fontFamily: 'var(--font-display)',
          fontStyle: 'italic',
          fontSize: 16, color: 'var(--ink-500)',
          marginBottom: 32,
        }}
      >
        {t('customer.aftercare.signoff', { doctor: doctorFirstName })}
      </div>

      {/* ─── Divider ────────────────────────────────────────────────────── */}
      <div style={{ borderTop: '0.5px solid var(--linen-300)', marginBottom: 28 }} />

      {/* ─── Follow-up CTA ──────────────────────────────────────────────── */}
      <section>
        <SectionLabel>Need anything?</SectionLabel>
        {followUpSent ? (
          <div
            style={{
              display: 'flex', alignItems: 'center', gap: 10,
              padding: '14px 16px',
              borderRadius: 'var(--r-surface)',
              background: 'var(--mon-50)',
              border: '0.5px solid var(--mon-200)',
            }}
          >
            <CheckCircle2 size={18} strokeWidth={1.75} style={{ color: 'var(--mon-600)', flexShrink: 0 }} />
            <div
              style={{
                fontFamily: "'Inter', sans-serif",
                fontSize: 13, color: 'var(--mon-800)', lineHeight: 1.5,
              }}
            >
              Follow-up request sent. We'll reach out to you shortly.
            </div>
          </div>
        ) : (
          <div>
            <p
              style={{
                fontFamily: "'Inter', sans-serif",
                fontSize: 13, color: 'var(--ink-500)', lineHeight: 1.6,
                margin: 0, marginBottom: 14,
              }}
            >
              Questions about your treatment? Something not feeling right? Let us know and we'll call you back.
            </p>
            <Button
              variant="primary"
              size="md"
              fullWidth
              loading={followUpBusy}
              disabled={followUpBusy}
              leadingIcon={<MessageCircle size={16} strokeWidth={1.75} />}
              onClick={handleFollowUp}
            >
              {followUpBusy ? 'Sending…' : 'Request a follow-up call'}
            </Button>
          </div>
        )}
      </section>

      {/* ─── Toast ──────────────────────────────────────────────────────── */}
      <Toast
        open={toastOpen}
        onOpenChange={setToastOpen}
        message={toastMsg}
        variant={toastVariant}
      />
    </div>
  )
}
