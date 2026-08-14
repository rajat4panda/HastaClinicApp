/**
 * MarketingCommsSection (S16.5-lite).
 *
 * A self-contained settings block for the three marketing-channel
 * opt-outs. Slotted into CustomerProfilePagePhase2A.tsx after the
 * existing "Notifications" section.
 *
 * Why a separate component
 * ------------------------
 * The profile page is already 1100 lines. Adding 200 more inline
 * would push it past comfortable maintenance. This component:
 *   * shares the visual language (props mirror ToggleRow's interface
 *     so styles match without code duplication)
 *   * keeps the marketing-prefs hook + audit logic in one file
 *
 * Wire format note
 * ----------------
 * The backend stores "opted_out" (true = stop sending). The UI
 * presents "Receive ..." (true = send), so each toggle flips the
 * semantics at render and write time. This matches user expectations
 * — toggles labeled "Receive emails" are ON by default, and the
 * customer flips them OFF to stop.
 */
import { Mail, MessageCircle, Phone, Send } from 'lucide-react'
import { useState } from 'react'

import { useStrings } from '@/lib/strings'
import {
  useMarketingPreferences,
  useUpdateMarketingPreferences,
} from '@/customer/lib/marketingPreferenceHooks'
import type {
  MarketingChannelSummary,
  MarketingPreferencesUpdate,
} from '@/customer/types'

/* ─── Public component ─────────────────────────────────────────────────── */

export function MarketingCommsSection() {
  const { t } = useStrings()
  const { data, isLoading, error } = useMarketingPreferences()
  const update = useUpdateMarketingPreferences()

  if (isLoading || !data) {
    return (
      <SectionShell
        title={t('customer.profile.secMarketingTitle')}
        description={t('customer.profile.secMarketingDesc')}
      >
        <div style={{ padding: '20px 18px', color: 'var(--ink-500)', fontSize: 13 }}>
          Loading…
        </div>
      </SectionShell>
    )
  }

  if (error) {
    return (
      <SectionShell
        title={t('customer.profile.secMarketingTitle')}
        description={t('customer.profile.secMarketingDesc')}
      >
        <div style={{ padding: '20px 18px', color: 'var(--color-red)', fontSize: 13 }}>
          Unable to load marketing preferences. Please retry.
        </div>
      </SectionShell>
    )
  }

  const findChannel = (
    ch: 'whatsapp' | 'email' | 'sms',
  ): MarketingChannelSummary | undefined =>
    data.channels.find((c) => c.channel === ch)

  /** Build the right payload — we always send the new opted_out value. */
  const handleToggle = async (
    field: keyof MarketingPreferencesUpdate,
    newReceiveValue: boolean,
  ) => {
    // The toggle is "Receive ..." (ON = send). The backend wants
    // "opted_out" (TRUE = stop sending). Flip here.
    const payload: MarketingPreferencesUpdate = { [field]: !newReceiveValue }
    await update.mutateAsync(payload)
  }

  const wa  = findChannel('whatsapp')
  const em  = findChannel('email')
  const sms = findChannel('sms')

  return (
    <SectionShell
      title={t('customer.profile.secMarketingTitle')}
      description={t('customer.profile.secMarketingDesc')}
    >
      {/* Cross-clinic note — only shown when relevant */}
      {data.linked_patient_count > 1 && (
        <Note>
          {t('customer.profile.marketingMultiBranchNote', {
            count: String(data.linked_patient_count),
          })}
        </Note>
      )}

      <ChannelToggle
        icon={<MessageCircle size={14} strokeWidth={1.75} />}
        label={t('customer.profile.marketingWhatsappLabel')}
        description={t('customer.profile.marketingWhatsappDesc')}
        // UI shows "Receive" — inverse of opted_out
        receive={!(wa?.opted_out ?? false)}
        sendsLast30={wa?.sends_last_30_days ?? 0}
        onToggle={(v) => handleToggle('whatsapp_opted_out', v)}
      />
      <ChannelToggle
        icon={<Mail size={14} strokeWidth={1.75} />}
        label={t('customer.profile.marketingEmailLabel')}
        description={t('customer.profile.marketingEmailDesc')}
        receive={!(em?.opted_out ?? false)}
        sendsLast30={em?.sends_last_30_days ?? 0}
        onToggle={(v) => handleToggle('email_opted_out', v)}
      />
      <ChannelToggle
        icon={<Phone size={14} strokeWidth={1.75} />}
        label={t('customer.profile.marketingSmsLabel')}
        description={t('customer.profile.marketingSmsDesc')}
        receive={!(sms?.opted_out ?? false)}
        sendsLast30={sms?.sends_last_30_days ?? 0}
        onToggle={(v) => handleToggle('sms_opted_out', v)}
        isLast
      />

      {/* Distinction footer — required by compliance copy review. */}
      <FooterNote>
        <Send size={12} strokeWidth={1.75} style={{ flexShrink: 0, marginTop: 2 }} />
        <span>{t('customer.profile.marketingDistinctionNote')}</span>
      </FooterNote>

      {update.isError && (
        <FooterError>
          Something went wrong. Your settings haven't changed. Please try again.
        </FooterError>
      )}
    </SectionShell>
  )
}

/* ─── Local primitives ─────────────────────────────────────────────────── */

function SectionShell({
  title, description, children,
}: {
  title:        string
  description?: string
  children:     React.ReactNode
}) {
  return (
    <section
      style={{
        background:   '#fff',
        border:       '1px solid var(--color-border)',
        borderRadius: 'var(--radius-lg)',
        boxShadow:    'var(--shadow-card)',
        overflow:     'hidden',
        fontFamily:   'var(--font-sans)',
      }}
    >
      <header
        style={{
          padding:      '14px 18px',
          borderBottom: '1px solid var(--color-border)',
          background:   'var(--linen-50)',
        }}
      >
        <div style={{ fontWeight: 600, fontSize: 14, color: 'var(--ink-900)' }}>
          {title}
        </div>
        {description && (
          <div
            style={{
              fontSize:   12.5,
              color:      'var(--ink-500)',
              marginTop:  2,
              lineHeight: 1.5,
            }}
          >
            {description}
          </div>
        )}
      </header>
      {children}
    </section>
  )
}

function Note({ children }: { children: React.ReactNode }) {
  return (
    <div
      style={{
        padding:      '10px 18px',
        background:   'var(--color-primary-lt)',
        color:        'var(--color-primary-dk)',
        fontSize:     12.5,
        lineHeight:   1.5,
        borderBottom: '1px solid var(--color-border)',
      }}
    >
      {children}
    </div>
  )
}

function FooterNote({ children }: { children: React.ReactNode }) {
  return (
    <div
      style={{
        padding:    '12px 18px',
        background: 'var(--linen-50)',
        color:      'var(--ink-500)',
        fontSize:   12,
        lineHeight: 1.5,
        borderTop:  '1px solid var(--color-border)',
        display:    'flex',
        alignItems: 'flex-start',
        gap:        8,
      }}
    >
      {children}
    </div>
  )
}

function FooterError({ children }: { children: React.ReactNode }) {
  return (
    <div
      role="alert"
      style={{
        padding:    '10px 18px',
        background: 'var(--color-red-lt)',
        color:      'var(--color-red)',
        fontSize:   12.5,
        lineHeight: 1.5,
        borderTop:  '1px solid var(--color-border)',
      }}
    >
      {children}
    </div>
  )
}

function ChannelToggle({
  icon, label, description, receive, sendsLast30, onToggle, isLast,
}: {
  icon:         React.ReactNode
  label:        string
  description?: string
  receive:      boolean
  sendsLast30:  number
  onToggle:     (v: boolean) => Promise<void>
  isLast?:      boolean
}) {
  const { t } = useStrings()
  const [saving, setSaving] = useState(false)
  const sendsCaption = sendsLast30 === 0
    ? t('customer.profile.marketingSends30dZero')
    : t('customer.profile.marketingSends30d', { count: String(sendsLast30) })

  return (
    <button
      type="button"
      onClick={async () => {
        if (saving) return
        setSaving(true)
        try { await onToggle(!receive) } finally { setSaving(false) }
      }}
      disabled={saving}
      aria-pressed={receive}
      style={{
        width:          '100%',
        background:     'transparent',
        border:         'none',
        borderBottom:   isLast ? 'none' : '1px solid var(--color-border)',
        padding:        '12px 18px',
        display:        'flex',
        alignItems:     'center',
        justifyContent: 'space-between',
        gap:            16,
        textAlign:      'left',
        cursor:         saving ? 'wait' : 'pointer',
        fontFamily:     'var(--font-sans)',
        opacity:        saving ? 0.7 : 1,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 0, flex: 1 }}>
        <div
          aria-hidden
          style={{
            width:          30,
            height:         30,
            borderRadius:   'var(--radius-md)',
            background:     'var(--linen-100)',
            color:          'var(--ink-600)',
            display:        'inline-flex',
            alignItems:     'center',
            justifyContent: 'center',
            flexShrink:     0,
          }}
        >
          {icon}
        </div>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontWeight: 500, fontSize: 14, color: 'var(--ink-900)' }}>
            {label}
          </div>
          {description && (
            <div style={{ fontSize: 12, color: 'var(--ink-500)', marginTop: 2 }}>
              {description}
            </div>
          )}
          <div
            style={{
              fontSize:   11.5,
              color:      'var(--ink-500)',
              marginTop:  3,
              fontFamily: 'var(--font-mono)',
            }}
          >
            {sendsCaption}
          </div>
        </div>
      </div>

      {/* Pill switch */}
      <span
        aria-hidden
        style={{
          flexShrink:   0,
          width:        38,
          height:       22,
          borderRadius: 11,
          background:   receive ? 'var(--color-primary)' : 'var(--color-border)',
          position:     'relative',
          transition:   'background 120ms ease',
        }}
      >
        <span
          style={{
            position:     'absolute',
            top:          2,
            left:         receive ? 18 : 2,
            width:        18,
            height:       18,
            borderRadius: 9,
            background:   '#fff',
            boxShadow:    'var(--shadow-sm)',
            transition:   'left 120ms ease',
          }}
        />
      </span>
    </button>
  )
}
