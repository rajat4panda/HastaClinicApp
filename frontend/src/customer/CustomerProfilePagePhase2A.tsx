/**
 * CustomerProfilePagePhase2A — Crest enterprise edition.
 *
 * Your profile — name, contact, medical info, notification prefs, sign out.
 *
 * Data layer unchanged byte-for-byte — reuses all existing profile hooks:
 *   useCustomerProfile, useUpdateProfile, useUpdateAllergies,
 *   useUpdateMedicalHistory, useUpdatePreferences, useUploadProfilePicture.
 *
 * Visual layer rebuilt: Inter throughout, Crest blue accents, slate hairlines,
 * shadow-card surfaces, weight-600 headings instead of Fraunces italic.
 */

import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Camera, Edit2, X, Plus, ChevronRight, LogOut,
  User, Phone, Mail, Heart, Bell, Shield,
} from 'lucide-react'

import { Button } from '@/customer/components/ui'
import { MarketingCommsSection } from '@/customer/components/MarketingCommsSection'
import { useStrings } from '@/lib/strings'
import {
  useCustomerProfile, useUpdateAllergies, useUpdateMedicalHistory,
  useUpdatePreferences, useUpdateProfile, useUploadProfilePicture,
} from '@/customer/lib/profileHooks'
import type { MedicalHistory, NotificationPreferences } from '@/customer/types'
import { useCustomerAuthStore } from '@/customer/auth/customerAuthStore'
import customerApi from '@/customer/lib/customerApi'

/* ─── Avatar with upload ─────────────────────────────────────────────────── */
function Avatar({
  url, name, phone, onUpload, uploading, changeLabel,
}: {
  url:       string | null
  name:      string | null
  phone:     string | null | undefined
  onUpload:  (f: File) => void
  uploading: boolean
  changeLabel: string
}) {
  const ref = useRef<HTMLInputElement>(null)
  const initials = name
    ? name.split(' ').filter(Boolean).slice(0, 2).map(w => (w[0] ?? '').toUpperCase()).join('')
    : (phone ?? '??').slice(-2)

  return (
    <div style={{ position: 'relative', flexShrink: 0 }}>
      {url ? (
        <img
          src={url}
          alt={name ?? 'Profile'}
          style={{
            width:        80,
            height:       80,
            borderRadius: '50%',
            objectFit:    'cover',
            border:       '1px solid var(--color-border)',
            boxShadow:    'var(--shadow-sm)',
          }}
        />
      ) : (
        <div
          style={{
            width:          80,
            height:         80,
            borderRadius:   '50%',
            display:        'flex',
            alignItems:     'center',
            justifyContent: 'center',
            background:     'var(--color-primary-lt)',
            color:          'var(--color-primary-dk)',
            fontFamily:     'var(--font-sans)',
            fontSize:       24,
            fontWeight:     600,
            letterSpacing:  '0.02em',
            border:         '1px solid var(--color-border)',
            boxShadow:      'var(--shadow-sm)',
          }}
        >
          {initials}
        </div>
      )}
      <button
        type="button"
        onClick={() => ref.current?.click()}
        disabled={uploading}
        aria-label={changeLabel}
        style={{
          position:       'absolute',
          bottom:         -2,
          right:          -2,
          width:          28,
          height:         28,
          borderRadius:   '50%',
          background:     'var(--ink-900)',
          color:          '#fff',
          border:         '2px solid #fff',
          display:        'inline-flex',
          alignItems:     'center',
          justifyContent: 'center',
          cursor:         uploading ? 'not-allowed' : 'pointer',
          opacity:        uploading ? 0.6 : 1,
          boxShadow:      'var(--shadow-sm)',
        }}
      >
        <Camera size={13} strokeWidth={2} />
      </button>
      <input
        ref={ref}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        style={{ display: 'none' }}
        onChange={e => { if (e.target.files?.[0]) onUpload(e.target.files[0]) }}
      />
    </div>
  )
}

/* ─── Section card ───────────────────────────────────────────────────────── */
function Section({
  icon, title, description, children,
}: {
  icon?:       React.ReactNode
  title:       string
  description?:string
  children:    React.ReactNode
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
          display:      'flex',
          alignItems:   'flex-start',
          gap:          12,
        }}
      >
        {icon && (
          <span
            aria-hidden
            style={{
              width:          30,
              height:         30,
              borderRadius:   'var(--radius-md)',
              background:     'var(--color-primary-lt)',
              color:          'var(--color-primary-dk)',
              display:        'inline-flex',
              alignItems:     'center',
              justifyContent: 'center',
              flexShrink:     0,
              marginTop:      1,
            }}
          >
            {icon}
          </span>
        )}
        <div>
          <h2
            style={{
              fontFamily:    'var(--font-sans)',
              fontWeight:    600,
              fontSize:      15,
              lineHeight:    1.25,
              letterSpacing: '-0.01em',
              color:         'var(--ink-900)',
              margin:        0,
            }}
          >
            {title}
          </h2>
          {description && (
            <p
              style={{
                fontSize:    12.5,
                color:       'var(--ink-500)',
                margin:      0,
                marginTop:   2,
                lineHeight:  1.4,
              }}
            >
              {description}
            </p>
          )}
        </div>
      </header>
      <div>{children}</div>
    </section>
  )
}

/* ─── Inline-edit field row ──────────────────────────────────────────────── */
function FieldRow({
  label, value, placeholder, type = 'text', onSave, isLast,
  saveCta, savingCta, cancelCta,
}: {
  label:        string
  value:        string
  placeholder?: string
  type?:        string
  /* S35-FIX: widened from Promise<void>. Handlers pass TanStack's
     mutateAsync, which resolves to the updated entity; the awaiting
     code discards it. Promise<unknown> states that contract without
     forcing a void-cast at every call site. */
  onSave:       (v: string) => Promise<unknown>
  isLast?:      boolean
  saveCta:      string
  savingCta:    string
  cancelCta:    string
}) {
  const [editing, setEditing] = useState(false)
  const [draft,   setDraft]   = useState(value)
  const [saving,  setSaving]  = useState(false)
  const [focused, setFocused] = useState(false)

  const save = async () => {
    if (draft === value) { setEditing(false); return }
    setSaving(true)
    try { await onSave(draft); setEditing(false) } finally { setSaving(false) }
  }

  return (
    <div
      style={{
        padding:      '12px 18px',
        borderBottom: isLast ? 'none' : '1px solid var(--color-border)',
        fontFamily:   'var(--font-sans)',
      }}
    >
      {editing ? (
        <div>
          <label
            style={{
              display:       'block',
              fontSize:      11,
              fontWeight:    500,
              letterSpacing: '0.06em',
              textTransform: 'uppercase',
              color:         'var(--ink-500)',
              marginBottom:  6,
            }}
          >
            {label}
          </label>
          <input
            type={type}
            value={draft}
            onChange={e => setDraft(e.target.value)}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            autoFocus
            placeholder={placeholder}
            style={{
              width:        '100%',
              padding:      '9px 12px',
              borderRadius: 'var(--radius-md)',
              border:       `1px solid ${focused ? 'var(--mon-700)' : 'var(--color-border)'}`,
              boxShadow:    focused ? 'var(--shadow-focus)' : 'none',
              background:   '#fff',
              color:        'var(--ink-900)',
              fontFamily:   'var(--font-sans)',
              fontSize:     13.5,
              outline:      'none',
              transition:   'border-color var(--transition-fast), box-shadow var(--transition-fast)',
            }}
          />
          <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
            <Button
              variant="primary"
              size="sm"
              onClick={save}
              loading={saving}
            >
              {saving ? savingCta : saveCta}
            </Button>
            <Button
              variant="tertiary"
              size="sm"
              onClick={() => { setEditing(false); setDraft(value) }}
              disabled={saving}
            >
              {cancelCta}
            </Button>
          </div>
        </div>
      ) : (
        <button
          type="button"
          onClick={() => { setDraft(value); setEditing(true) }}
          style={{
            width:          '100%',
            background:     'transparent',
            border:         'none',
            padding:        0,
            display:        'flex',
            alignItems:     'center',
            justifyContent: 'space-between',
            gap:            16,
            textAlign:      'left',
            cursor:         'pointer',
            fontFamily:     'inherit',
          }}
        >
          <div style={{ minWidth: 0, flex: 1 }}>
            <div
              style={{
                fontSize:      11,
                fontWeight:    500,
                letterSpacing: '0.06em',
                textTransform: 'uppercase',
                color:         'var(--ink-500)',
              }}
            >
              {label}
            </div>
            <div
              style={{
                fontSize:     14,
                marginTop:    3,
                color:        value ? 'var(--ink-900)' : 'var(--ink-400)',
                overflow:     'hidden',
                textOverflow: 'ellipsis',
                whiteSpace:   'nowrap',
              }}
            >
              {value || placeholder || '—'}
            </div>
          </div>
          <Edit2
            size={13}
            strokeWidth={2}
            style={{ color: 'var(--ink-400)', flexShrink: 0 }}
          />
        </button>
      )}
    </div>
  )
}

/* ─── Select row ─────────────────────────────────────────────────────────── */
function SelectRow({
  label, value, options, onSave, isLast, notSetLabel, selectPlaceholder,
}: {
  label:   string
  value:   string
  options: { label: string; value: string }[]
  onSave:  (v: string) => Promise<unknown>
  isLast?: boolean
  notSetLabel: string
  selectPlaceholder: string
}) {
  const [saving, setSaving] = useState(false)
  const display = options.find(o => o.value === value)?.label

  return (
    <div
      style={{
        padding:        '12px 18px',
        borderBottom:   isLast ? 'none' : '1px solid var(--color-border)',
        display:        'flex',
        alignItems:     'center',
        justifyContent: 'space-between',
        gap:            16,
        fontFamily:     'var(--font-sans)',
      }}
    >
      <div>
        <div
          style={{
            fontSize:      11,
            fontWeight:    500,
            letterSpacing: '0.06em',
            textTransform: 'uppercase',
            color:         'var(--ink-500)',
          }}
        >
          {label}
        </div>
        <div
          style={{
            fontSize:    14,
            marginTop:   3,
            color:       display ? 'var(--ink-900)' : 'var(--ink-400)',
          }}
        >
          {display || notSetLabel}
        </div>
      </div>
      <select
        value={value}
        onChange={async e => {
          setSaving(true)
          try { await onSave(e.target.value) } finally { setSaving(false) }
        }}
        disabled={saving}
        style={{
          maxWidth:     180,
          padding:      '7px 10px',
          borderRadius: 'var(--radius-md)',
          border:       '1px solid var(--color-border)',
          background:   '#fff',
          color:        'var(--ink-900)',
          fontFamily:   'var(--font-sans)',
          fontSize:     13,
          cursor:       saving ? 'not-allowed' : 'pointer',
          opacity:      saving ? 0.5 : 1,
        }}
      >
        <option value="">{selectPlaceholder}</option>
        {options.map(o => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
    </div>
  )
}

/* ─── Tag list editor ────────────────────────────────────────────────────── */
function TagListEditor({
  label, items, onSave, placeholder, emptyLabel, addLabel, removeLabelTpl,
}: {
  label:       string
  items:       string[]
  onSave:      (items: string[]) => Promise<unknown>
  placeholder: string
  emptyLabel:  string
  addLabel:    string
  removeLabelTpl: (item: string) => string
}) {
  const [draft,   setDraft]   = useState('')
  const [saving,  setSaving]  = useState(false)
  const [focused, setFocused] = useState(false)

  const add = async () => {
    const t = draft.trim()
    if (!t || items.includes(t)) { setDraft(''); return }
    setSaving(true)
    try { await onSave([...items, t]); setDraft('') } finally { setSaving(false) }
  }
  const remove = async (item: string) => {
    setSaving(true)
    try { await onSave(items.filter(i => i !== item)) } finally { setSaving(false) }
  }

  return (
    <div
      style={{
        padding:      '14px 18px',
        borderBottom: '1px solid var(--color-border)',
        fontFamily:   'var(--font-sans)',
      }}
    >
      <div
        style={{
          fontSize:      11,
          fontWeight:    500,
          letterSpacing: '0.06em',
          textTransform: 'uppercase',
          color:         'var(--ink-500)',
          marginBottom:  10,
        }}
      >
        {label}
      </div>

      {items.length > 0 ? (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 12 }}>
          {items.map(item => (
            <span
              key={item}
              style={{
                display:       'inline-flex',
                alignItems:    'center',
                gap:           4,
                paddingLeft:   10,
                paddingRight:  4,
                paddingTop:    3,
                paddingBottom: 3,
                borderRadius:  'var(--radius-full)',
                background:    'var(--color-primary-lt)',
                color:         'var(--color-primary-dk)',
                fontSize:      12.5,
                fontWeight:    500,
                border:        '1px solid rgba(26, 86, 219, 0.18)',
              }}
            >
              {item}
              <button
                type="button"
                onClick={() => remove(item)}
                disabled={saving}
                aria-label={removeLabelTpl(item)}
                style={{
                  width:          16,
                  height:         16,
                  borderRadius:   '50%',
                  border:         'none',
                  background:     'transparent',
                  color:          'var(--color-primary-dk)',
                  display:        'inline-flex',
                  alignItems:     'center',
                  justifyContent: 'center',
                  cursor:         saving ? 'not-allowed' : 'pointer',
                  padding:        0,
                }}
              >
                <X size={11} strokeWidth={2.5} />
              </button>
            </span>
          ))}
        </div>
      ) : (
        <div
          style={{
            fontSize:    13,
            color:       'var(--ink-400)',
            marginBottom: 12,
            fontStyle:   'italic',
          }}
        >
          {emptyLabel}
        </div>
      )}

      <div style={{ display: 'flex', gap: 8 }}>
        <input
          value={draft}
          onChange={e => setDraft(e.target.value)}
          onKeyDown={e => {
            if (e.key === 'Enter') { e.preventDefault(); add() }
          }}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          placeholder={placeholder}
          style={{
            flex:         1,
            padding:      '9px 12px',
            borderRadius: 'var(--radius-md)',
            border:       `1px solid ${focused ? 'var(--mon-700)' : 'var(--color-border)'}`,
            boxShadow:    focused ? 'var(--shadow-focus)' : 'none',
            background:   '#fff',
            color:        'var(--ink-900)',
            fontFamily:   'var(--font-sans)',
            fontSize:     13.5,
            outline:      'none',
            transition:   'border-color var(--transition-fast), box-shadow var(--transition-fast)',
          }}
        />
        <Button
          variant="primary"
          size="md"
          onClick={add}
          disabled={saving || !draft.trim()}
          leadingIcon={<Plus size={13} strokeWidth={2} />}
        >
          {addLabel}
        </Button>
      </div>
    </div>
  )
}

/* ─── Toggle row ─────────────────────────────────────────────────────────── */
function ToggleRow({
  icon, label, description, value, onToggle, isLast,
}: {
  icon:         React.ReactNode
  label:        string
  description?: string
  value:        boolean
  onToggle:     (v: boolean) => Promise<unknown>
  isLast?:      boolean
}) {
  const [saving, setSaving] = useState(false)
  return (
    <button
      type="button"
      onClick={async () => {
        setSaving(true)
        try { await onToggle(!value) } finally { setSaving(false) }
      }}
      disabled={saving}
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
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 0 }}>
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
          <div
            style={{
              fontSize:   13.5,
              fontWeight: 500,
              color:      'var(--ink-900)',
            }}
          >
            {label}
          </div>
          {description && (
            <div
              style={{
                fontSize:   11.5,
                color:      'var(--ink-500)',
                marginTop:  2,
                lineHeight: 1.4,
              }}
            >
              {description}
            </div>
          )}
        </div>
      </div>
      <span
        aria-hidden
        style={{
          position:     'relative',
          display:      'inline-block',
          width:        38,
          height:       22,
          borderRadius: 'var(--radius-full)',
          background:   value ? 'var(--mon-700)' : 'var(--ink-300)',
          flexShrink:   0,
          transition:   'background var(--transition-fast)',
        }}
      >
        <span
          style={{
            position:     'absolute',
            top:          2,
            left:         2,
            width:        18,
            height:       18,
            borderRadius: '50%',
            background:   '#fff',
            boxShadow:    '0 1px 2px rgba(0, 0, 0, 0.2)',
            transform:    value ? 'translateX(16px)' : 'translateX(0)',
            transition:   'transform var(--transition-fast)',
          }}
        />
      </span>
    </button>
  )
}

/* ─── Main component ─────────────────────────────────────────────────────── */

export default function CustomerProfilePagePhase2A() {
  const navigate = useNavigate()
  const { t } = useStrings()
  const { clearAuth } = useCustomerAuthStore()

  const { data: profile, isLoading } = useCustomerProfile()
  const updateProfile     = useUpdateProfile()
  const updateAllergies   = useUpdateAllergies()
  const updateMedical     = useUpdateMedicalHistory()
  const updatePreferences = useUpdatePreferences()
  const uploadPicture     = useUploadProfilePicture()

  const [uploadError, setUploadError] = useState<string | null>(null)

  const handleUpload = async (file: File) => {
    setUploadError(null)
    try { await uploadPicture.mutateAsync(file) }
    catch { setUploadError(t('customer.profile.avatarError')) }
  }

  const handleLogout = async () => {
    try {
      const rt = localStorage.getItem('hasta_customer_refresh')
      if (rt) await customerApi.post('/auth/logout', { refresh_token: rt })
    } finally {
      clearAuth()
      navigate('/customer/login', { replace: true })
    }
  }

  const pageContainerStyle: React.CSSProperties = {
    maxWidth:   'var(--content-max-width, 1024px)',
    margin:     '0 auto',
    padding:    '24px 20px 80px',
    fontFamily: 'var(--font-sans)',
  }

  /* ─── Loading ─────────────────────────────────────────────────────── */
  if (isLoading || !profile) {
    return (
      <div style={pageContainerStyle}>
        <header style={{ marginBottom: 24 }}>
          <h1
            style={{
              fontFamily:    'var(--font-sans)',
              fontWeight:    600,
              fontSize:      28,
              lineHeight:    1.15,
              letterSpacing: '-0.02em',
              color:         'var(--ink-900)',
              margin:        0,
            }}
          >
            {t('customer.profile.heroTitle')}
          </h1>
        </header>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          {[120, 220, 220, 200, 140].map((h, i) => (
            <div
              key={i}
              aria-busy
              style={{
                height:       h,
                background:   '#fff',
                border:       '1px solid var(--color-border)',
                borderRadius: 'var(--radius-lg)',
                boxShadow:    'var(--shadow-card)',
                opacity:      0.6,
              }}
            />
          ))}
        </div>
      </div>
    )
  }

  const medical = (profile.medical_history ?? {}) as MedicalHistory
  const prefs   = (profile.preferences ?? {}) as NotificationPreferences

  const genderOptions = [
    { label: t('customer.profile.genderMale'),         value: 'MALE' },
    { label: t('customer.profile.genderFemale'),       value: 'FEMALE' },
    { label: t('customer.profile.genderOther'),        value: 'OTHER' },
    { label: t('customer.profile.genderPreferNotSay'), value: 'PREFER_NOT_TO_SAY' },
  ]

  const saveCta   = t('customer.profile.saveCta')
  const savingCta = t('customer.profile.savingCta')
  const cancelCta = t('customer.profile.cancelCta')
  const addCta    = t('customer.profile.addCta')

  return (
    <div style={pageContainerStyle}>
      {/* ─── Hero ─────────────────────────────────────────────────────── */}
      <header style={{ marginBottom: 24 }}>
        <h1
          style={{
            fontFamily:    'var(--font-sans)',
            fontWeight:    600,
            fontSize:      28,
            lineHeight:    1.15,
            letterSpacing: '-0.02em',
            color:         'var(--ink-900)',
            margin:        0,
            marginBottom:  6,
          }}
        >
          {t('customer.profile.heroTitle')}
        </h1>
        <p
          style={{
            fontSize:    13.5,
            lineHeight:  1.55,
            color:       'var(--ink-500)',
            margin:      0,
            maxWidth:    480,
          }}
        >
          {t('customer.profile.heroSub')}
        </p>
      </header>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        {/* ─── Avatar hero card ────────────────────────────────────── */}
        <section
          style={{
            background:   '#fff',
            border:       '1px solid var(--color-border)',
            borderRadius: 'var(--radius-lg)',
            boxShadow:    'var(--shadow-card)',
            padding:      18,
            display:      'flex',
            alignItems:   'center',
            gap:          18,
            flexWrap:     'wrap',
          }}
        >
          <Avatar
            url={profile.profile_picture_url}
            name={profile.full_name}
            phone={profile.phone}
            onUpload={handleUpload}
            uploading={uploadPicture.isPending}
            changeLabel={t('customer.profile.avatarChange')}
          />
          <div style={{ flex: 1, minWidth: 0 }}>
            <div
              style={{
                fontFamily:    'var(--font-sans)',
                fontWeight:    600,
                fontSize:      20,
                lineHeight:    1.2,
                letterSpacing: '-0.015em',
                color:         'var(--ink-900)',
              }}
            >
              {profile.full_name || t('customer.profile.heroAddName')}
            </div>
            <div
              style={{
                fontSize:    13,
                color:       'var(--ink-500)',
                marginTop:   4,
                fontFamily:  'var(--font-mono)',
              }}
            >
              +91 {profile.phone}
              {profile.email && <span style={{ fontFamily: 'var(--font-sans)' }}> · {profile.email}</span>}
            </div>
            {uploadPicture.isPending && (
              <div
                style={{
                  fontSize:   12,
                  color:      'var(--mon-700)',
                  marginTop:  8,
                  fontWeight: 500,
                }}
              >
                {t('customer.profile.avatarUploading')}
              </div>
            )}
            {uploadError && (
              <div
                role="alert"
                style={{
                  fontSize:   12,
                  color:      'var(--color-red)',
                  marginTop:  8,
                  fontWeight: 500,
                }}
              >
                {uploadError}
              </div>
            )}
          </div>
        </section>

        {/* ─── Personal information ───────────────────────────────── */}
        <Section
          icon={<User size={14} strokeWidth={1.75} />}
          title={t('customer.profile.secPersonalTitle')}
          description={t('customer.profile.secPersonalDesc')}
        >
          <FieldRow
            label={t('customer.profile.fieldFullName')}
            value={profile.full_name ?? ''}
            placeholder={t('customer.profile.fieldFullNamePlaceholder')}
            onSave={v => updateProfile.mutateAsync({ full_name: v })}
            saveCta={saveCta} savingCta={savingCta} cancelCta={cancelCta}
          />
          <FieldRow
            label={t('customer.profile.fieldEmail')}
            value={profile.email ?? ''}
            placeholder={t('customer.profile.fieldEmailPlaceholder')}
            type="email"
            onSave={v => updateProfile.mutateAsync({ email: v })}
            saveCta={saveCta} savingCta={savingCta} cancelCta={cancelCta}
          />
          <FieldRow
            label={t('customer.profile.fieldDob')}
            value={profile.dob ?? ''}
            placeholder={t('customer.profile.fieldDobPlaceholder')}
            type="date"
            onSave={v => updateProfile.mutateAsync({ dob: v })}
            saveCta={saveCta} savingCta={savingCta} cancelCta={cancelCta}
          />
          <SelectRow
            label={t('customer.profile.fieldGender')}
            value={profile.gender ?? ''}
            options={genderOptions}
            onSave={v => updateProfile.mutateAsync({ gender: v })}
            notSetLabel={t('customer.profile.genderNotSet')}
            selectPlaceholder={t('customer.profile.genderSelect')}
          />
          <FieldRow
            label={t('customer.profile.fieldAddress')}
            value={profile.address ?? ''}
            placeholder={t('customer.profile.fieldAddressPlaceholder')}
            onSave={v => updateProfile.mutateAsync({ address: v })}
            isLast
            saveCta={saveCta} savingCta={savingCta} cancelCta={cancelCta}
          />
        </Section>

        {/* ─── Emergency contact ──────────────────────────────────── */}
        <Section
          icon={<Phone size={14} strokeWidth={1.75} />}
          title={t('customer.profile.secEmergencyTitle')}
          description={t('customer.profile.secEmergencyDesc')}
        >
          <FieldRow
            label={t('customer.profile.fieldEmergencyName')}
            value={profile.emergency_contact_name ?? ''}
            placeholder={t('customer.profile.fieldEmergencyNamePlaceholder')}
            onSave={v => updateProfile.mutateAsync({ emergency_contact_name: v })}
            saveCta={saveCta} savingCta={savingCta} cancelCta={cancelCta}
          />
          <FieldRow
            label={t('customer.profile.fieldEmergencyPhone')}
            value={profile.emergency_contact_phone ?? ''}
            placeholder={t('customer.profile.fieldEmergencyPhonePlaceholder')}
            type="tel"
            onSave={v => updateProfile.mutateAsync({ emergency_contact_phone: v })}
            isLast
            saveCta={saveCta} savingCta={savingCta} cancelCta={cancelCta}
          />
        </Section>

        {/* ─── Medical information ────────────────────────────────── */}
        <Section
          icon={<Heart size={14} strokeWidth={1.75} />}
          title={t('customer.profile.secMedicalTitle')}
          description={t('customer.profile.secMedicalDesc')}
        >
          <TagListEditor
            label={t('customer.profile.medAllergies')}
            items={profile.allergies ?? []}
            placeholder={t('customer.profile.medAllergiesPlaceholder')}
            onSave={allergies => updateAllergies.mutateAsync({ allergies })}
            emptyLabel={t('customer.profile.medEmpty')}
            addLabel={addCta}
            removeLabelTpl={item => t('customer.profile.removeTag', { tag: item })}
          />
          <TagListEditor
            label={t('customer.profile.medConditions')}
            items={medical.conditions ?? []}
            placeholder={t('customer.profile.medConditionsPlaceholder')}
            onSave={conditions => updateMedical.mutateAsync({ conditions })}
            emptyLabel={t('customer.profile.medEmpty')}
            addLabel={addCta}
            removeLabelTpl={item => t('customer.profile.removeTag', { tag: item })}
          />
          <TagListEditor
            label={t('customer.profile.medMedications')}
            items={medical.medications ?? []}
            placeholder={t('customer.profile.medMedicationsPlaceholder')}
            onSave={medications => updateMedical.mutateAsync({ medications })}
            emptyLabel={t('customer.profile.medEmpty')}
            addLabel={addCta}
            removeLabelTpl={item => t('customer.profile.removeTag', { tag: item })}
          />
          <TagListEditor
            label={t('customer.profile.medSurgical')}
            items={medical.surgical_history ?? []}
            placeholder={t('customer.profile.medSurgicalPlaceholder')}
            onSave={surgical_history => updateMedical.mutateAsync({ surgical_history })}
            emptyLabel={t('customer.profile.medEmpty')}
            addLabel={addCta}
            removeLabelTpl={item => t('customer.profile.removeTag', { tag: item })}
          />
          <FieldRow
            label={t('customer.profile.medNotes')}
            value={medical.notes ?? ''}
            placeholder={t('customer.profile.medNotesPlaceholder')}
            onSave={notes => updateMedical.mutateAsync({ notes })}
            isLast
            saveCta={saveCta} savingCta={savingCta} cancelCta={cancelCta}
          />
        </Section>

        {/* ─── Notifications ──────────────────────────────────────── */}
        <Section
          icon={<Bell size={14} strokeWidth={1.75} />}
          title={t('customer.profile.secNotificationsTitle')}
          description={t('customer.profile.secNotificationsDesc')}
        >
          <ToggleRow
            icon={<Mail size={14} strokeWidth={1.75} />}
            label={t('customer.profile.notifEmailLabel')}
            description={t('customer.profile.notifEmailDesc')}
            value={prefs.email ?? true}
            onToggle={email => updatePreferences.mutateAsync({ email })}
          />
          <ToggleRow
            icon={<Phone size={14} strokeWidth={1.75} />}
            label={t('customer.profile.notifSmsLabel')}
            description={t('customer.profile.notifSmsDesc')}
            value={prefs.sms ?? true}
            onToggle={sms => updatePreferences.mutateAsync({ sms })}
          />
          <ToggleRow
            icon={<Mail size={14} strokeWidth={1.75} />}
            label={t('customer.profile.notifWhatsappLabel')}
            description={t('customer.profile.notifWhatsappDesc')}
            value={prefs.whatsapp ?? true}
            onToggle={whatsapp => updatePreferences.mutateAsync({ whatsapp })}
          />
          <ToggleRow
            icon={<Bell size={14} strokeWidth={1.75} />}
            label={t('customer.profile.notifPushLabel')}
            description={t('customer.profile.notifPushDesc')}
            value={prefs.push ?? true}
            onToggle={push => updatePreferences.mutateAsync({ push })}
            isLast
          />
        </Section>

        {/* ─── Marketing communications (S16.5-lite) ──────────────── */}
        <MarketingCommsSection />

        {/* ─── Account / Sign out ─────────────────────────────────── */}
        <Section
          icon={<Shield size={14} strokeWidth={1.75} />}
          title={t('customer.profile.secAccountTitle')}
          description={t('customer.profile.secAccountDesc')}
        >
          <button
            type="button"
            onClick={handleLogout}
            style={{
              width:          '100%',
              background:     'transparent',
              border:         'none',
              padding:        '14px 18px',
              display:        'flex',
              alignItems:     'center',
              justifyContent: 'space-between',
              gap:            12,
              textAlign:      'left',
              cursor:         'pointer',
              fontFamily:     'var(--font-sans)',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <div
                aria-hidden
                style={{
                  width:          30,
                  height:         30,
                  borderRadius:   'var(--radius-md)',
                  background:     'var(--color-red-lt)',
                  color:          'var(--color-red)',
                  display:        'inline-flex',
                  alignItems:     'center',
                  justifyContent: 'center',
                }}
              >
                <LogOut size={14} strokeWidth={1.75} />
              </div>
              <div>
                <div
                  style={{
                    fontSize:   13.5,
                    fontWeight: 500,
                    color:      'var(--color-red)',
                  }}
                >
                  {t('customer.profile.signOutLabel')}
                </div>
                <div
                  style={{
                    fontSize:   11.5,
                    color:      'var(--ink-500)',
                    marginTop:  2,
                  }}
                >
                  {t('customer.profile.signOutDesc')}
                </div>
              </div>
            </div>
            <ChevronRight size={15} strokeWidth={2} style={{ color: 'var(--ink-400)' }} />
          </button>
        </Section>
      </div>
    </div>
  )
}
