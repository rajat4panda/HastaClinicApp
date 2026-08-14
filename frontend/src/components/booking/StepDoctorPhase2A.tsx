/**
 * StepDoctorPhase2A — Step 2 of the booking wizard, Crest enterprise edition.
 *
 * Contract preserved:
 *   - Same props: { service, selected, onSelect }
 *   - Same API call: bookingApi.getDoctors(branchId, service.id)
 *   - Same selection behavior: tap → onSelect → shell advances to Step 3
 *
 * Visual layer rebuilt:
 *   - Inter throughout (no Fraunces serif on doctor names)
 *   - Avatar fallback uses Crest blue tint
 *   - Tile selected state mirrors StepService — Crest blue border + lifted shadow
 *   - Language chips: linen-100 background, mono font, slate text
 */

import { useEffect, useState } from 'react'
import { AlertCircle, Check } from 'lucide-react'

import { EmptyState } from '@/customer/components/ui'
import { useStrings } from '@/lib/strings'
import { bookingApi } from '@/lib/bookingApi'
import type { BookingDoctor } from '@/lib/bookingApi'
import type { ServiceItem } from './StepService'

interface Props {
  service:  ServiceItem
  selected: BookingDoctor | null
  onSelect: (d: BookingDoctor) => void
}

/* ─── Avatar — photo or initials ─────────────────────────────────────────── */
function Avatar({ name, photoUrl }: { name: string; photoUrl?: string }) {
  const [imgError, setImgError] = useState(false)

  const initials = name
    .split(' ')
    .slice(0, 2)
    .map(w => w[0] ?? '')
    .join('')
    .toUpperCase() || '·'

  if (photoUrl && !imgError) {
    return (
      <div
        aria-hidden
        style={{
          width:        48,
          height:       48,
          borderRadius: '50%',
          overflow:     'hidden',
          flexShrink:   0,
          background:   'var(--linen-100)',
          border:       '1px solid var(--color-border)',
        }}
      >
        <img
          src={photoUrl}
          alt=""
          onError={() => setImgError(true)}
          style={{ width: '100%', height: '100%', objectFit: 'cover' }}
        />
      </div>
    )
  }

  return (
    <div
      aria-hidden
      style={{
        width:          48,
        height:         48,
        borderRadius:   '50%',
        background:     'var(--color-primary-lt)',
        color:          'var(--color-primary-dk)',
        display:        'inline-flex',
        alignItems:     'center',
        justifyContent: 'center',
        fontFamily:     'var(--font-sans)',
        fontSize:       14,
        fontWeight:     600,
        flexShrink:     0,
        letterSpacing:  '0.02em',
      }}
    >
      {initials}
    </div>
  )
}

/* ─── Language chips ─────────────────────────────────────────────────────── */
function LanguageChips({ languages }: { languages: string }) {
  const codes = languages
    .split(',')
    .map(s => s.trim().toUpperCase())
    .filter(Boolean)
    .slice(0, 4)

  if (codes.length === 0) return null

  return (
    <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginTop: 6 }}>
      {codes.map(code => (
        <span
          key={code}
          style={{
            fontFamily:    'var(--font-mono)',
            fontSize:      10,
            fontWeight:    500,
            letterSpacing: '0.06em',
            color:         'var(--ink-500)',
            background:    'var(--linen-100)',
            border:        '1px solid var(--color-border)',
            borderRadius:  4,
            padding:       '1px 6px',
          }}
        >
          {code}
        </span>
      ))}
    </div>
  )
}

/* ─── Doctor tile ────────────────────────────────────────────────────────── */
function DoctorTile({
  doctor, selected, onClick, displayName, selectedLabel,
}: {
  doctor:        BookingDoctor
  selected:      boolean
  onClick:       () => void
  displayName:   string
  selectedLabel: string
}) {
  const [hovered, setHovered] = useState(false)
  const hasProfile = !!(doctor.bio || doctor.years_experience || doctor.languages)

  return (
    <button
      type="button"
      onClick={onClick}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      aria-pressed={selected}
      style={{
        width:          '100%',
        textAlign:      'left',
        padding:        hasProfile ? '14px 16px' : '12px 16px',
        borderRadius:   'var(--radius-lg)',
        background:     '#fff',
        border:         `1px solid ${selected ? 'var(--mon-700)' : hovered ? 'var(--color-border-2)' : 'var(--color-border)'}`,
        boxShadow:      selected
          ? '0 0 0 3px rgba(20, 72, 194, 0.12), var(--shadow-card)'
          : hovered
            ? 'var(--shadow-sm)'
            : 'var(--shadow-card)',
        cursor:         'pointer',
        display:        'flex',
        alignItems:     hasProfile ? 'flex-start' : 'center',
        gap:            14,
        fontFamily:     'var(--font-sans)',
        transition:     'border-color var(--transition-fast), box-shadow var(--transition-fast)',
      }}
    >
      <Avatar name={doctor.full_name} photoUrl={doctor.photo_url} />

      <div style={{ flex: 1, minWidth: 0 }}>
        {/* Name */}
        <div
          style={{
            fontSize:      14.5,
            fontWeight:    600,
            lineHeight:    1.25,
            letterSpacing: '-0.01em',
            color:         'var(--ink-900)',
            overflow:      'hidden',
            textOverflow:  'ellipsis',
            whiteSpace:    'nowrap',
          }}
        >
          {displayName}
        </div>

        {/* Specialization + years experience */}
        {(doctor.specialization || doctor.years_experience) && (
          <div
            style={{
              fontSize:    12,
              color:       'var(--ink-500)',
              marginTop:   3,
              display:     'flex',
              alignItems:  'center',
              gap:         6,
              overflow:    'hidden',
            }}
          >
            {doctor.specialization && (
              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {doctor.specialization}
              </span>
            )}
            {doctor.specialization && doctor.years_experience && (
              <span aria-hidden style={{ color: 'var(--ink-300)' }}>·</span>
            )}
            {doctor.years_experience && (
              <span style={{ whiteSpace: 'nowrap', flexShrink: 0, fontFamily: 'var(--font-mono)' }}>
                {doctor.years_experience} yrs
              </span>
            )}
          </div>
        )}

        {/* Bio */}
        {doctor.bio && (
          <div
            style={{
              fontSize:    12,
              lineHeight:  1.5,
              color:       'var(--ink-500)',
              marginTop:   6,
              display:     '-webkit-box',
              WebkitLineClamp: 2,
              WebkitBoxOrient: 'vertical',
              overflow:    'hidden',
            }}
          >
            {doctor.bio}
          </div>
        )}

        {/* Language chips */}
        {doctor.languages && <LanguageChips languages={doctor.languages} />}
      </div>

      {/* Selected indicator */}
      {selected && (
        <span
          aria-label={selectedLabel}
          style={{
            width:          22,
            height:         22,
            borderRadius:   '50%',
            background:     'var(--mon-700)',
            color:          '#fff',
            display:        'inline-flex',
            alignItems:     'center',
            justifyContent: 'center',
            flexShrink:     0,
            marginTop:      hasProfile ? 2 : 0,
          }}
        >
          <Check size={12} strokeWidth={2.5} />
        </span>
      )}
    </button>
  )
}

/* ─── Loading skeleton ───────────────────────────────────────────────────── */
function LoadingList() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {Array.from({ length: 3 }).map((_, i) => (
        <div
          key={i}
          aria-busy
          style={{
            height:       76,
            background:   '#fff',
            border:       '1px solid var(--color-border)',
            borderRadius: 'var(--radius-lg)',
            boxShadow:    'var(--shadow-card)',
            opacity:      0.6,
          }}
        />
      ))}
    </div>
  )
}

/* ─── Section eyebrow ────────────────────────────────────────────────────── */
function ContextLine({ children }: { children: React.ReactNode }) {
  return (
    <div
      style={{
        fontSize:      11,
        fontWeight:    500,
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
        color:         'var(--ink-400)',
        marginBottom:  14,
      }}
    >
      {children}
    </div>
  )
}

/* ─── Main component ─────────────────────────────────────────────────────── */

export function StepDoctorPhase2A({ service, selected, onSelect }: Props) {
  const { t } = useStrings()
  const [doctors,   setDoctors]   = useState<BookingDoctor[]>([])
  const [loading,   setLoading]   = useState(true)
  const [error,     setError]     = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    let cancelled = false
    const branchId = localStorage.getItem('hasta_branch_id') || ''
    if (!branchId) {
      setError(t('customer.bookingStepDoctor.loadErrorSub'))
      setLoading(false)
      return
    }
    setLoading(true); setError(null)
    bookingApi.getDoctors(branchId, service.id)
      .then(list => { if (!cancelled) setDoctors(list) })
      .catch((e: unknown) => {
        if (cancelled) return
        const err = e as { response?: { data?: { detail?: string } }; message?: string }
        setError(
          err.response?.data?.detail ?? err.message ?? t('customer.bookingStepDoctor.loadErrorSub'),
        )
      })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [service.id, reloadKey])

  if (error && !loading) {
    return (
      <div>
        <ContextLine>
          {t('customer.bookingStepDoctor.subtitleFor', { service: service.name })}
        </ContextLine>
        <EmptyState
          icon={<AlertCircle size={20} strokeWidth={1.75} />}
          title={t('customer.bookingStepDoctor.loadErrorTitle')}
          body={error}
          cta={{ label: t('customer.bookingStepDoctor.retryCta'), onClick: () => setReloadKey(k => k + 1) }}
          tone="neutral"
        />
      </div>
    )
  }

  if (loading) {
    return (
      <div>
        <ContextLine>
          {t('customer.bookingStepDoctor.subtitleFor', { service: service.name })}
        </ContextLine>
        <LoadingList />
      </div>
    )
  }

  if (doctors.length === 0) {
    return (
      <div>
        <ContextLine>
          {t('customer.bookingStepDoctor.subtitleFor', { service: service.name })}
        </ContextLine>
        <EmptyState
          icon={<AlertCircle size={20} strokeWidth={1.75} />}
          title={t('customer.bookingStepDoctor.emptyTitle')}
          body={t('customer.bookingStepDoctor.emptySub')}
          tone="neutral"
        />
      </div>
    )
  }

  return (
    <div>
      <ContextLine>
        {t('customer.bookingStepDoctor.subtitleFor', { service: service.name })}
      </ContextLine>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {doctors.map(d => (
          <DoctorTile
            key={d.id}
            doctor={d}
            selected={selected?.id === d.id}
            onClick={() => onSelect(d)}
            displayName={t('customer.bookingStepDoctor.drHonorific', { name: d.full_name })}
            selectedLabel={t('customer.bookingStepDoctor.selectedLabel')}
          />
        ))}
      </div>
    </div>
  )
}
