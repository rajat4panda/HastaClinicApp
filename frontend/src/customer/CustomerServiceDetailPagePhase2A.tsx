/**
 * CustomerServiceDetailPagePhase2A — Crest enterprise edition.
 *
 * Same data flow (useService / useBranchId / CustomerPractitionersSection),
 * same routing. Visual layer rebuilt:
 *   • Inter h1 (was Fraunces italic 40px → 26px sans 600)
 *   • Hero image area uses subtle linen tint when no image
 *   • Sticky price card on desktop has clearer typography hierarchy
 *   • Mobile sticky CTA cleaned up
 *   • InfoSection uses the new Card variants (subtle-success / subtle-caution)
 *     which already point at the enterprise palette from iteration 2
 */

import { useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  ArrowRight,
  Clock,
  Shield,
  Check,
  Sparkles,
  Phone,
} from 'lucide-react'

import { Button, Card, Badge, EmptyState } from '@/customer/components/ui'
import { useStrings } from '@/lib/strings'
import { useService, useBranchId } from '@/customer/lib/serviceHooks'
import {
  CustomerPractitionersSection,
  type PractitionerSelection,
} from '@/customer/CustomerPractitionersSection'

/* ─── Local helpers ──────────────────────────────────────────────────────── */
function safePrice(raw: string | number | null | undefined): {
  total: string
  base:  string
  valid: boolean
} {
  const n = typeof raw === 'number' ? raw : parseFloat(String(raw ?? ''))
  if (!Number.isFinite(n) || n <= 0) {
    return { total: '—', base: '—', valid: false }
  }
  const base = n / 1.18
  return {
    total: `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`,
    base:  `₹${base.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`,
    valid: true,
  }
}

function useFmtDuration() {
  const { t } = useStrings()
  return (minutes: number): string => {
    if (!Number.isFinite(minutes) || minutes <= 0) return '—'
    if (minutes < 60) return t('customer.service.durationMins', { mins: minutes })
    const h = Math.floor(minutes / 60)
    const m = minutes % 60
    if (m === 0) {
      return h === 1
        ? t('customer.service.durationOneHour')
        : t('customer.service.durationHours', { hours: h })
    }
    return t('customer.service.durationHrMins', { hours: h, mins: m })
  }
}

/* ─── Trust bullet ───────────────────────────────────────────────────────── */
function TrustBullet({ icon, label }: { icon: React.ReactNode; label: string }) {
  return (
    <li
      style={{
        display:    'flex',
        alignItems: 'center',
        gap:        10,
        color:      'var(--ink-600)',
        fontSize:   12.5,
        lineHeight: 1.4,
      }}
    >
      <span
        aria-hidden
        style={{
          display:        'inline-flex',
          alignItems:     'center',
          justifyContent: 'center',
          width:          22,
          height:         22,
          borderRadius:   '50%',
          background:     'var(--color-primary-lt)',
          color:          'var(--color-primary-dk)',
          flexShrink:     0,
        }}
      >
        {icon}
      </span>
      {label}
    </li>
  )
}

/* ─── Eyebrow label ──────────────────────────────────────────────────────── */
function Eyebrow({ children, tone = 'ink' }: { children: React.ReactNode; tone?: 'ink' | 'primary' | 'caution' }) {
  const colorMap = {
    ink:     'var(--ink-400)',
    primary: 'var(--color-primary-dk)',
    caution: 'var(--color-amber)',
  }
  return (
    <div
      style={{
        fontSize:      11,
        fontWeight:    500,
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
        color:         colorMap[tone],
        marginBottom:  8,
      }}
    >
      {children}
    </div>
  )
}

/* ─── Screen ─────────────────────────────────────────────────────────────── */

export default function CustomerServiceDetailPagePhase2A() {
  const { serviceId } = useParams<{ serviceId: string }>()
  const navigate = useNavigate()
  const { t } = useStrings()
  const branchId = useBranchId()
  const fmtDuration = useFmtDuration()

  const { data: service, isLoading, error } = useService(branchId, serviceId ?? null)

  const [practitionerSel, setPractitionerSel] =
    useState<PractitionerSelection | null>(null)

  /* ─── Loading ───────────────────────────────────────────────────────── */
  if (isLoading) {
    return (
      <div
        style={{
          margin:   '0 auto',
          padding:  '24px 20px 80px',
          maxWidth: 'var(--content-max-width)',
        }}
      >
        <div
          aria-busy
          aria-label={t('common.labels.loading')}
          style={{
            height:       260,
            background:   '#fff',
            border:       '1px solid var(--color-border)',
            borderRadius: 'var(--radius-lg)',
            boxShadow:    'var(--shadow-card)',
            opacity:      0.6,
            marginBottom: 24,
          }}
        />
        <div
          aria-hidden
          style={{
            height:       120,
            background:   '#fff',
            border:       '1px solid var(--color-border)',
            borderRadius: 'var(--radius-lg)',
            boxShadow:    'var(--shadow-card)',
            opacity:      0.6,
          }}
        />
      </div>
    )
  }

  /* ─── Not found / error ────────────────────────────────────────────── */
  if (error || !service) {
    return (
      <div
        style={{
          margin:   '0 auto',
          padding:  '24px 20px 80px',
          maxWidth: 'var(--content-max-width)',
        }}
      >
        <EmptyState
          icon={<Sparkles size={20} strokeWidth={1.75} />}
          title={t('customer.service.notFoundTitle')}
          body={t('customer.service.notFoundSub')}
          cta={{
            label: t('customer.service.notFoundBack'),
            onClick: () => navigate('/customer/services'),
          }}
          tone="neutral"
        />
      </div>
    )
  }

  /* ─── Main screen ──────────────────────────────────────────────────── */
  const price = safePrice(service.price)
  const bookable = service.is_bookable_online

  const handleBook = () => {
    const params = new URLSearchParams({ service_id: service.id })
    if (practitionerSel) {
      params.set('doctor_id',     practitionerSel.doctor.id)
      params.set('slot_datetime', practitionerSel.scheduledAt)
    }
    navigate(`/customer/book?${params.toString()}`)
  }

  const bookCtaLabel = practitionerSel
    ? `Book with Dr. ${practitionerSel.doctor.full_name.split(' ')[0]}`
    : bookable
      ? t('customer.service.bookCta')
      : t('customer.service.callToBookCta')

  return (
    <div
      style={{
        margin:   '0 auto',
        padding:  '24px 20px 120px',  // bottom space for mobile sticky CTA
        maxWidth: 'var(--content-max-width)',
      }}
    >
      {/* ─── Back link ───────────────────────────────────────────────── */}
      <div style={{ marginBottom: 16 }}>
        <Button
          variant="ghost"
          size="sm"
          leadingIcon={<ArrowLeft size={13} strokeWidth={1.75} />}
          onClick={() => navigate('/customer/services')}
        >
          {t('customer.service.backToServices')}
        </Button>
      </div>

      {/* ─── Two-column layout on desktop ────────────────────────────── */}
      <div
        style={{
          display:             'grid',
          gridTemplateColumns: 'minmax(0, 1fr)',
          gap:                 24,
        }}
        className="phase2a-detail-grid"
      >
        {/* ─── Left column: content ──────────────────────────────── */}
        <div style={{ minWidth: 0 }}>
          {/* Hero image / placeholder */}
          <div
            style={{
              height:       220,
              borderRadius: 'var(--radius-lg)',
              marginBottom: 22,
              border:       '1px solid var(--color-border)',
              boxShadow:    'var(--shadow-card)',
              background:   service.image_url
                ? `url(${service.image_url}) center/cover`
                : 'linear-gradient(135deg, var(--color-primary-lt) 0%, var(--linen-100) 100%)',
              position:   'relative',
              overflow:   'hidden',
            }}
          >
            {!service.image_url && (
              <div
                aria-hidden
                style={{
                  position:       'absolute',
                  inset:          0,
                  display:        'flex',
                  alignItems:     'center',
                  justifyContent: 'center',
                  color:          'var(--color-primary)',
                  opacity:        0.4,
                }}
              >
                <Sparkles size={48} strokeWidth={1.5} />
              </div>
            )}
          </div>

          {/* Category chip */}
          {service.category_name && (
            <div style={{ marginBottom: 10 }}>
              <Badge variant="info" showDot={false}>
                {service.category_name}
              </Badge>
            </div>
          )}

          {/* Title */}
          <h1
            style={{
              fontFamily:    'var(--font-sans)',
              fontWeight:    600,
              fontSize:      28,
              lineHeight:    1.15,
              letterSpacing: '-0.02em',
              color:         'var(--ink-900)',
              margin:        0,
              marginBottom:  10,
            }}
          >
            {service.name}
          </h1>

          {/* Duration */}
          <div
            style={{
              display:    'inline-flex',
              alignItems: 'center',
              gap:        6,
              fontSize:   12.5,
              color:      'var(--ink-500)',
              marginBottom: 22,
            }}
          >
            <Clock size={13} strokeWidth={1.75} />
            {fmtDuration(service.duration_minutes)}
          </div>

          {/* Description */}
          {service.description && (
            <>
              <Eyebrow>{t('customer.service.descriptionLabel')}</Eyebrow>
              <p
                style={{
                  fontSize:     14,
                  lineHeight:   1.65,
                  color:        'var(--ink-700)',
                  margin:       0,
                  marginBottom: 24,
                }}
              >
                {service.description}
              </p>
            </>
          )}

          {/* Info sections — each optional */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {service.eligibility_notes && (
              <InfoSection
                title={t('customer.service.eligibilityLabel')}
                body={service.eligibility_notes}
                variant="subtle-success"
              />
            )}
            {service.preparation_notes && (
              <InfoSection
                title={t('customer.service.prepLabel')}
                body={service.preparation_notes}
                variant="subtle-success"
              />
            )}
            {service.aftercare_notes && (
              <InfoSection
                title={t('customer.service.aftercareLabel')}
                body={service.aftercare_notes}
                variant="subtle-success"
              />
            )}
            {service.contraindications && (
              <InfoSection
                title={t('customer.service.contraindicationsLabel')}
                body={service.contraindications}
                variant="subtle-caution"
              />
            )}
          </div>

          {/* ─── Practitioners + slot pre-selection ──────────────────── */}
          {bookable && (
            <div style={{ marginTop: 32 }}>
              <CustomerPractitionersSection
                serviceId={service.id}
                branchId={branchId}
                onSelectionChange={setPractitionerSel}
              />
            </div>
          )}
        </div>

        {/* ─── Right column: sticky price card (desktop only) ───────── */}
        <aside
          className="phase2a-detail-aside"
          style={{ minWidth: 0 }}
        >
          <div
            style={{
              background:   '#fff',
              border:       '1px solid var(--color-border)',
              borderRadius: 'var(--radius-lg)',
              boxShadow:    'var(--shadow-card)',
              padding:      22,
            }}
          >
            <Eyebrow>{t('customer.service.priceEyebrow')}</Eyebrow>
            <div
              style={{
                fontFamily:    'var(--font-sans)',
                fontSize:      30,
                fontWeight:    600,
                color:         'var(--ink-900)',
                lineHeight:    1,
                letterSpacing: '-0.02em',
                marginBottom:  6,
              }}
            >
              {price.total}
            </div>
            <div
              style={{
                fontSize:    11.5,
                color:       'var(--ink-500)',
                lineHeight:  1.5,
                marginBottom: 20,
              }}
            >
              {t('customer.service.priceGstNote', { base: price.base })}
            </div>

            <Button
              variant="primary"
              size="md"
              fullWidth
              onClick={handleBook}
              disabled={!bookable}
              trailingIcon={bookable ? <ArrowRight size={14} strokeWidth={2} /> : undefined}
              leadingIcon={!bookable ? <Phone size={14} strokeWidth={1.75} /> : undefined}
            >
              {bookCtaLabel}
            </Button>

            {!bookable && (
              <div
                style={{
                  fontSize:    12,
                  color:       'var(--ink-500)',
                  lineHeight:  1.5,
                  marginTop:   10,
                  textAlign:   'center',
                }}
              >
                {t('customer.service.callNote')}
              </div>
            )}

            {/* Trust bullets */}
            <ul
              style={{
                listStyle:     'none',
                padding:       0,
                margin:        0,
                marginTop:     20,
                paddingTop:    18,
                borderTop:     '1px solid var(--color-border)',
                display:       'flex',
                flexDirection: 'column',
                gap:           10,
              }}
            >
              <TrustBullet
                icon={<Shield size={12} strokeWidth={1.75} />}
                label={t('customer.service.trustVerified')}
              />
              <TrustBullet
                icon={<Check size={12} strokeWidth={1.75} />}
                label={t('customer.service.trustReschedule')}
              />
              <TrustBullet
                icon={<Clock size={12} strokeWidth={1.75} />}
                label={t('customer.service.trustHold')}
              />
            </ul>
          </div>
        </aside>
      </div>

      {/* ─── Mobile sticky bottom bar ─────────────────────────────────── */}
      {bookable && (
        <div
          className="phase2a-detail-mobile-cta"
          style={{
            position:       'fixed',
            left:           0,
            right:          0,
            bottom:         76,                  // clears bottom nav from CustomerLayout
            zIndex:         20,
            padding:        '0 16px',
            paddingBottom:  'env(safe-area-inset-bottom)',
          }}
        >
          <div
            style={{
              display:        'flex',
              alignItems:     'center',
              justifyContent: 'space-between',
              gap:            12,
              background:     '#fff',
              border:         '1px solid var(--color-border)',
              borderRadius:   'var(--radius-lg)',
              padding:        '10px 14px',
              boxShadow:      'var(--shadow-md)',
            }}
          >
            <div style={{ minWidth: 0 }}>
              <div
                style={{
                  fontSize:      10,
                  fontWeight:    500,
                  color:         'var(--ink-400)',
                  letterSpacing: '0.12em',
                  textTransform: 'uppercase',
                }}
              >
                {t('customer.service.mobilePriceLabel')}
              </div>
              <div
                style={{
                  fontFamily:    'var(--font-sans)',
                  fontSize:      18,
                  fontWeight:    600,
                  letterSpacing: '-0.015em',
                  lineHeight:    1,
                  color:         'var(--ink-900)',
                  marginTop:     3,
                }}
              >
                {price.total}
              </div>
            </div>
            <Button
              variant="primary"
              size="md"
              onClick={handleBook}
              trailingIcon={<ArrowRight size={13} strokeWidth={2} />}
            >
              {practitionerSel
                ? `Book with Dr. ${practitionerSel.doctor.full_name.split(' ')[0]}`
                : t('customer.service.mobileBookCta')}
            </Button>
          </div>
        </div>
      )}

      {/* Inline CSS for responsive grid — keeps all layout in-file */}
      <style>{`
        .phase2a-detail-mobile-cta { display: block; }
        @media (min-width: 1024px) {
          .phase2a-detail-grid {
            grid-template-columns: minmax(0, 2fr) minmax(300px, 1fr) !important;
            gap: 32px !important;
          }
          .phase2a-detail-aside {
            position: sticky;
            top: 24px;
            align-self: start;
          }
          .phase2a-detail-mobile-cta { display: none; }
        }
      `}</style>
    </div>
  )
}

/* ─── Info section — Crest enterprise edition ────────────────────────────── */
function InfoSection({
  title,
  body,
  variant,
}: {
  title: string
  body:  string
  variant: 'subtle-success' | 'subtle-caution'
}) {
  const isCaution = variant === 'subtle-caution'
  return (
    <Card variant={variant} padding="md">
      <div
        style={{
          fontSize:      11,
          fontWeight:    500,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
          color:         isCaution ? 'var(--color-amber)' : 'var(--color-primary-dk)',
          marginBottom:  8,
        }}
      >
        {title}
      </div>
      <div
        style={{
          fontSize:    13.5,
          lineHeight:  1.6,
          color:       isCaution ? 'var(--color-amber)' : 'var(--ink-800)',
          whiteSpace:  'pre-wrap',
        }}
      >
        {body}
      </div>
    </Card>
  )
}
