/**
 * CustomerProfilePage — redesigned.
 *
 * The old page stacked ~20 identical white rows. This design groups fields
 * into semantic cards with section intros, uses an editable hero card for
 * name/phone/avatar, and visually distinguishes medical info with a warm
 * accent so it reads as "healthcare" rather than "settings".
 */
import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  useCustomerProfile, useUpdateAllergies, useUpdateMedicalHistory,
  useUpdatePreferences, useUpdateProfile, useUploadProfilePicture,
} from '@/customer/lib/profileHooks'
import type { MedicalHistory, NotificationPreferences } from '@/customer/types'
import { useCustomerAuthStore } from '@/customer/auth/customerAuthStore'
import customerApi from '@/customer/lib/customerApi'
import { Page } from '@/customer/components/CustomerLayout'
import {
  IconCamera, IconEdit, IconX, IconPlus, IconChevronRight, IconLogOut,
  IconUser, IconPhone, IconMail, IconHeart, IconBell, IconShield,
} from '@/customer/components/icons'

/* ─── Avatar ──────────────────────────────────────────────────────────────── */
function Avatar({
  url, name, phone, onUpload, uploading,
}: {
  url:       string | null
  name:      string | null
  phone:     string | null | undefined
  onUpload:  (f: File) => void
  uploading: boolean
}) {
  const ref = useRef<HTMLInputElement>(null)
  const initials = name
    ? name.split(' ').filter(Boolean).slice(0, 2).map(w => w[0]!.toUpperCase()).join('')
    : (phone ?? '??').slice(-2)

  return (
    <div className="relative">
      {url ? (
        <img
          src={url}
          alt={name ?? 'Profile'}
          className="w-20 h-20 lg:w-24 lg:h-24 rounded-full object-cover"
          style={{ boxShadow: 'var(--c-shadow-md)' }}
        />
      ) : (
        <div
          className="w-20 h-20 lg:w-24 lg:h-24 rounded-full flex items-center justify-center font-display text-[28px] lg:text-[32px]"
          style={{
            background: 'var(--c-teal-ghost)',
            color: 'var(--c-teal-ink)',
            fontWeight: 500,
            boxShadow: 'var(--c-shadow-sm)',
          }}
        >
          {initials}
        </div>
      )}
      <button
        onClick={() => ref.current?.click()}
        disabled={uploading}
        className="absolute -bottom-0.5 -right-0.5 w-7 h-7 rounded-full flex items-center justify-center transition-transform active:scale-95 disabled:opacity-60"
        style={{
          background: 'var(--c-ink)',
          color: '#FAF8F5',
          boxShadow: 'var(--c-shadow-sm)',
        }}
        aria-label="Change photo"
      >
        <IconCamera size={13} />
      </button>
      <input
        ref={ref}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        className="hidden"
        onChange={e => { if (e.target.files?.[0]) onUpload(e.target.files[0]) }}
      />
    </div>
  )
}

/* ─── Section primitive ───────────────────────────────────────────────────── */
function Section({
  icon, title, description, children,
}: {
  icon?:        JSX.Element
  title:        string
  description?: string
  children:     React.ReactNode
}) {
  return (
    <section
      className="rounded-[18px] border"
      style={{
        background: 'var(--c-bg-elev)',
        borderColor: 'var(--c-line)',
        boxShadow: 'var(--c-shadow-sm)',
      }}
    >
      <header
        className="px-5 lg:px-6 py-4 border-b flex items-start gap-3"
        style={{ borderColor: 'var(--c-line)' }}
      >
        {icon && (
          <div
            className="w-8 h-8 rounded-full flex items-center justify-center shrink-0 mt-0.5"
            style={{ background: 'var(--c-teal-ghost)', color: 'var(--c-teal)' }}
          >
            {icon}
          </div>
        )}
        <div>
          <h2
            className="font-display text-[18px] leading-tight"
            style={{ color: 'var(--c-ink)', fontWeight: 500 }}
          >
            {title}
          </h2>
          {description && (
            <p className="text-[12.5px] mt-0.5" style={{ color: 'var(--c-ink-muted)' }}>
              {description}
            </p>
          )}
        </div>
      </header>
      <div>{children}</div>
    </section>
  )
}

/* ─── Inline field row ────────────────────────────────────────────────────── */
function FieldRow({
  label, value, placeholder, type = 'text', onSave, isLast,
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
}) {
  const [editing, setEditing] = useState(false)
  const [draft,   setDraft]   = useState(value)
  const [saving,  setSaving]  = useState(false)

  const save = async () => {
    if (draft === value) { setEditing(false); return }
    setSaving(true)
    try { await onSave(draft); setEditing(false) } finally { setSaving(false) }
  }

  return (
    <div
      className={`px-5 lg:px-6 py-3.5 ${isLast ? '' : 'border-b'}`}
      style={{ borderColor: 'var(--c-line)' }}
    >
      {editing ? (
        <div>
          <label
            className="block text-[11px] tracking-[0.14em] uppercase mb-2"
            style={{ color: 'var(--c-ink-muted)' }}
          >
            {label}
          </label>
          <input
            type={type}
            value={draft}
            onChange={e => setDraft(e.target.value)}
            autoFocus
            placeholder={placeholder}
            className="text-[15px]"
          />
          <div className="flex gap-2 mt-3">
            <button
              onClick={save}
              disabled={saving}
              className="px-4 py-1.5 rounded-full text-[12.5px] font-medium text-white disabled:opacity-50"
              style={{ background: 'var(--c-teal)' }}
            >
              {saving ? 'Saving…' : 'Save'}
            </button>
            <button
              onClick={() => { setEditing(false); setDraft(value) }}
              className="px-4 py-1.5 rounded-full text-[12.5px] font-medium border"
              style={{
                background: 'var(--c-bg-elev)',
                borderColor: 'var(--c-line)',
                color: 'var(--c-ink-soft)',
              }}
            >
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button
          onClick={() => { setDraft(value); setEditing(true) }}
          className="w-full flex items-center justify-between gap-4 group text-left"
        >
          <div className="min-w-0">
            <p
              className="text-[11px] tracking-[0.14em] uppercase"
              style={{ color: 'var(--c-ink-muted)' }}
            >
              {label}
            </p>
            <p
              className="text-[14.5px] mt-1 truncate"
              style={{ color: value ? 'var(--c-ink)' : 'var(--c-ink-faint)' }}
            >
              {value || placeholder || 'Not set'}
            </p>
          </div>
          <IconEdit
            size={15}
            className="opacity-0 group-hover:opacity-100 transition-opacity shrink-0"
            style={{ color: 'var(--c-ink-muted)' }}
          />
        </button>
      )}
    </div>
  )
}

function SelectRow({
  label, value, options, onSave, isLast,
}: {
  label:   string
  value:   string
  options: { label: string; value: string }[]
  onSave:  (v: string) => Promise<unknown>
  isLast?: boolean
}) {
  const [saving, setSaving] = useState(false)
  const display = options.find(o => o.value === value)?.label

  return (
    <div
      className={`px-5 lg:px-6 py-3.5 flex items-center justify-between gap-4 ${isLast ? '' : 'border-b'}`}
      style={{ borderColor: 'var(--c-line)' }}
    >
      <div>
        <p
          className="text-[11px] tracking-[0.14em] uppercase"
          style={{ color: 'var(--c-ink-muted)' }}
        >
          {label}
        </p>
        <p
          className="text-[14.5px] mt-1"
          style={{ color: display ? 'var(--c-ink)' : 'var(--c-ink-faint)' }}
        >
          {display || 'Not set'}
        </p>
      </div>
      <select
        value={value}
        onChange={async e => {
          setSaving(true)
          try { await onSave(e.target.value) } finally { setSaving(false) }
        }}
        disabled={saving}
        className="max-w-[160px] text-[13px]"
        style={{ padding: '8px 12px' }}
      >
        <option value="">Select…</option>
        {options.map(o => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
    </div>
  )
}

function TagListEditor({
  items, onSave, placeholder,
}: {
  items:       string[]
  onSave:      (items: string[]) => Promise<unknown>
  placeholder: string
}) {
  const [draft,  setDraft]  = useState('')
  const [saving, setSaving] = useState(false)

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
    <div className="px-5 lg:px-6 py-4">
      {items.length > 0 ? (
        <div className="flex flex-wrap gap-2 mb-3">
          {items.map(item => (
            <span
              key={item}
              className="inline-flex items-center gap-1 text-[12.5px] pl-3 pr-1.5 py-1 rounded-full"
              style={{ background: 'var(--c-teal-ghost)', color: 'var(--c-teal-ink)' }}
            >
              {item}
              <button
                onClick={() => remove(item)}
                disabled={saving}
                className="w-5 h-5 rounded-full flex items-center justify-center transition-colors"
                style={{ color: 'var(--c-teal)' }}
                aria-label={`Remove ${item}`}
              >
                <IconX size={12} />
              </button>
            </span>
          ))}
        </div>
      ) : (
        <p
          className="text-[13px] mb-3 italic"
          style={{ color: 'var(--c-ink-faint)' }}
        >
          None added yet.
        </p>
      )}
      <div className="flex gap-2">
        <input
          value={draft}
          onChange={e => setDraft(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && (e.preventDefault(), add())}
          placeholder={placeholder}
          className="flex-1 text-[14px]"
          style={{ padding: '10px 12px' }}
        />
        <button
          onClick={add}
          disabled={saving || !draft.trim()}
          className="px-4 rounded-[12px] text-[13px] font-medium transition-colors disabled:opacity-40"
          style={{ background: 'var(--c-teal)', color: '#FAF8F5' }}
        >
          <span className="hidden sm:inline">Add</span>
          <IconPlus size={16} className="sm:hidden" />
        </button>
      </div>
    </div>
  )
}

function ToggleRow({
  icon, label, description, value, onToggle, isLast,
}: {
  icon:         JSX.Element
  label:        string
  description?: string
  value:        boolean
  onToggle:     (v: boolean) => Promise<unknown>
  isLast?:      boolean
}) {
  const [saving, setSaving] = useState(false)
  return (
    <button
      onClick={async () => { setSaving(true); try { await onToggle(!value) } finally { setSaving(false) } }}
      disabled={saving}
      className={`w-full px-5 lg:px-6 py-3.5 flex items-center justify-between gap-4 text-left ${isLast ? '' : 'border-b'}`}
      style={{ borderColor: 'var(--c-line)' }}
    >
      <div className="flex items-center gap-3 min-w-0">
        <div
          className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0"
          style={{ background: 'var(--c-bg-sunken)', color: 'var(--c-ink-soft)' }}
        >
          {icon}
        </div>
        <div className="min-w-0">
          <p className="text-[14px]" style={{ color: 'var(--c-ink)' }}>
            {label}
          </p>
          {description && (
            <p className="text-[11.5px] mt-0.5" style={{ color: 'var(--c-ink-muted)' }}>
              {description}
            </p>
          )}
        </div>
      </div>
      <span
        className="relative inline-block w-10 h-6 rounded-full transition-colors shrink-0"
        style={{ background: value ? 'var(--c-teal)' : 'var(--c-line-strong)' }}
      >
        <span
          className="absolute top-0.5 left-0.5 w-5 h-5 rounded-full transition-transform"
          style={{
            background: '#FAF8F5',
            transform: value ? 'translateX(16px)' : 'translateX(0)',
            boxShadow: 'var(--c-shadow-sm)',
          }}
        />
      </span>
    </button>
  )
}

/* ─── Main ────────────────────────────────────────────────────────────────── */
export default function CustomerProfilePage() {
  const navigate  = useNavigate()
  const clearAuth = useCustomerAuthStore(s => s.clearAuth)

  const { data: profile, isLoading } = useCustomerProfile()
  const updateProfile     = useUpdateProfile()
  const updateMedical     = useUpdateMedicalHistory()
  const updateAllergies   = useUpdateAllergies()
  const updatePreferences = useUpdatePreferences()
  const uploadPicture     = useUploadProfilePicture()

  const [uploadError, setUploadError] = useState<string | null>(null)

  const handleUpload = async (file: File) => {
    setUploadError(null)
    try { await uploadPicture.mutateAsync(file) }
    catch { setUploadError('Failed to upload photo. Please try again.') }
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

  if (isLoading || !profile) {
    return (
      <Page title="Profile" subtitle="Loading your information…">
        <div className="space-y-4 animate-pulse">
          <div className="h-32 rounded-[18px]" style={{ background: 'var(--c-bg-elev)' }} />
          <div className="h-56 rounded-[18px]" style={{ background: 'var(--c-bg-elev)' }} />
          <div className="h-56 rounded-[18px]" style={{ background: 'var(--c-bg-elev)' }} />
        </div>
      </Page>
    )
  }

  const medical = (profile.medical_history ?? {}) as MedicalHistory
  const prefs   = (profile.preferences ?? {}) as NotificationPreferences

  const genderOptions = [
    { label: 'Male',   value: 'MALE' },
    { label: 'Female', value: 'FEMALE' },
    { label: 'Other',  value: 'OTHER' },
    { label: 'Prefer not to say', value: 'PREFER_NOT_TO_SAY' },
  ]

  return (
    <Page title="My profile" subtitle="Your personal information, medical history, and preferences.">
      <div className="space-y-5">
        {/* ── Hero card ───────────────────────────────────────────────────── */}
        <section
          className="rounded-[18px] border p-5 lg:p-6 flex items-center gap-5 flex-wrap"
          style={{
            background: 'var(--c-bg-elev)',
            borderColor: 'var(--c-line)',
            boxShadow: 'var(--c-shadow-sm)',
          }}
        >
          <Avatar
            url={profile.profile_picture_url}
            name={profile.full_name}
            phone={profile.phone}
            onUpload={handleUpload}
            uploading={uploadPicture.isPending}
          />
          <div className="min-w-0 flex-1">
            <h2
              className="font-display text-[22px] lg:text-[26px] leading-tight"
              style={{ color: 'var(--c-ink)', fontWeight: 500 }}
            >
              {profile.full_name || 'Add your name'}
            </h2>
            <p className="text-[13.5px] mt-1" style={{ color: 'var(--c-ink-muted)' }}>
              +91 {profile.phone}
              {profile.email && <> · {profile.email}</>}
            </p>
            {uploadPicture.isPending && (
              <p className="text-[12px] mt-2" style={{ color: 'var(--c-teal)' }}>Uploading…</p>
            )}
            {uploadError && (
              <p className="text-[12px] mt-2" style={{ color: 'var(--c-rose)' }}>{uploadError}</p>
            )}
          </div>
        </section>

        {/* ── Personal info ───────────────────────────────────────────────── */}
        <Section
          icon={<IconUser size={15} />}
          title="Personal information"
          description="Used on your bookings and invoices."
        >
          <FieldRow
            label="Full name"
            value={profile.full_name ?? ''}
            placeholder="Add your full name"
            onSave={v => updateProfile.mutateAsync({ full_name: v })}
          />
          <FieldRow
            label="Email address"
            value={profile.email ?? ''}
            placeholder="name@example.com"
            type="email"
            onSave={v => updateProfile.mutateAsync({ email: v })}
          />
          <FieldRow
            label="Date of birth"
            value={profile.dob ?? ''}
            placeholder="YYYY-MM-DD"
            type="date"
            onSave={v => updateProfile.mutateAsync({ dob: v })}
          />
          <SelectRow
            label="Gender"
            value={profile.gender ?? ''}
            options={genderOptions}
            onSave={v => updateProfile.mutateAsync({ gender: v })}
          />
          <FieldRow
            label="Address"
            value={profile.address ?? ''}
            placeholder="House, street, city, pincode"
            onSave={v => updateProfile.mutateAsync({ address: v })}
            isLast
          />
        </Section>

        {/* ── Emergency contact ───────────────────────────────────────────── */}
        <Section
          icon={<IconPhone size={15} />}
          title="Emergency contact"
          description="Who should we call if something urgent comes up?"
        >
          <FieldRow
            label="Contact name"
            value={profile.emergency_contact_name ?? ''}
            placeholder="e.g. Rohan Sharma"
            onSave={v => updateProfile.mutateAsync({ emergency_contact_name: v })}
          />
          <FieldRow
            label="Contact phone"
            value={profile.emergency_contact_phone ?? ''}
            placeholder="10-digit mobile number"
            type="tel"
            onSave={v => updateProfile.mutateAsync({ emergency_contact_phone: v })}
            isLast
          />
        </Section>

        {/* ── Medical ─────────────────────────────────────────────────────── */}
        <Section
          icon={<IconHeart size={15} />}
          title="Medical information"
          description="Helps your practitioner plan the safest treatment."
        >
          <div className="px-5 lg:px-6 py-4 border-b" style={{ borderColor: 'var(--c-line)' }}>
            <p
              className="text-[11px] tracking-[0.14em] uppercase mb-1"
              style={{ color: 'var(--c-ink-muted)' }}
            >
              Known allergies
            </p>
          </div>
          <TagListEditor
            items={profile.allergies ?? []}
            placeholder="e.g. Lidocaine, latex"
            onSave={allergies => updateAllergies.mutateAsync({ allergies })}
          />

          <div className="px-5 lg:px-6 py-4 border-b border-t" style={{ borderColor: 'var(--c-line)' }}>
            <p
              className="text-[11px] tracking-[0.14em] uppercase mb-1"
              style={{ color: 'var(--c-ink-muted)' }}
            >
              Current conditions
            </p>
          </div>
          <TagListEditor
            items={medical.conditions ?? []}
            placeholder="e.g. Hypertension"
            onSave={conditions => updateMedical.mutateAsync({ conditions })}
          />

          <div className="px-5 lg:px-6 py-4 border-b border-t" style={{ borderColor: 'var(--c-line)' }}>
            <p
              className="text-[11px] tracking-[0.14em] uppercase mb-1"
              style={{ color: 'var(--c-ink-muted)' }}
            >
              Current medications
            </p>
          </div>
          <TagListEditor
            items={medical.medications ?? []}
            placeholder="e.g. Metformin 500mg"
            onSave={medications => updateMedical.mutateAsync({ medications })}
          />

          <div className="px-5 lg:px-6 py-4 border-b border-t" style={{ borderColor: 'var(--c-line)' }}>
            <p
              className="text-[11px] tracking-[0.14em] uppercase mb-1"
              style={{ color: 'var(--c-ink-muted)' }}
            >
              Surgical history
            </p>
          </div>
          <TagListEditor
            items={medical.surgical_history ?? []}
            placeholder="e.g. Appendectomy 2018"
            onSave={surgical_history => updateMedical.mutateAsync({ surgical_history })}
          />

          <div
            className="border-t"
            style={{ borderColor: 'var(--c-line)' }}
          >
            <FieldRow
              label="Additional notes"
              value={medical.notes ?? ''}
              placeholder="Anything else your doctor should know"
              onSave={notes => updateMedical.mutateAsync({ notes })}
              isLast
            />
          </div>
        </Section>

        {/* ── Notifications ───────────────────────────────────────────────── */}
        <Section
          icon={<IconBell size={15} />}
          title="Notifications"
          description="How you'd like us to reach you."
        >
          <ToggleRow
            icon={<IconMail size={15} />}
            label="Email"
            description="Appointment confirmations and receipts"
            value={prefs.email ?? true}
            onToggle={email => updatePreferences.mutateAsync({ email })}
          />
          <ToggleRow
            icon={<IconPhone size={15} />}
            label="SMS"
            description="Reminders 24 hours before your visit"
            value={prefs.sms ?? true}
            onToggle={sms => updatePreferences.mutateAsync({ sms })}
          />
          <ToggleRow
            icon={<IconMail size={15} />}
            label="WhatsApp"
            description="Updates and chat-based support"
            value={prefs.whatsapp ?? true}
            onToggle={whatsapp => updatePreferences.mutateAsync({ whatsapp })}
          />
          <ToggleRow
            icon={<IconBell size={15} />}
            label="Push notifications"
            description="In-app reminders and updates"
            value={prefs.push ?? true}
            onToggle={push => updatePreferences.mutateAsync({ push })}
            isLast
          />
        </Section>

        {/* ── Privacy & sign out ──────────────────────────────────────────── */}
        <Section
          icon={<IconShield size={15} />}
          title="Account"
          description="Your data is encrypted and never sold."
        >
          <button
            onClick={handleLogout}
            className="w-full px-5 lg:px-6 py-4 flex items-center justify-between gap-3 text-left"
          >
            <div className="flex items-center gap-3">
              <div
                className="w-8 h-8 rounded-lg flex items-center justify-center"
                style={{ background: 'var(--c-rose-ghost)', color: 'var(--c-rose)' }}
              >
                <IconLogOut size={15} />
              </div>
              <div>
                <p className="text-[14px] font-medium" style={{ color: 'var(--c-rose)' }}>
                  Sign out
                </p>
                <p className="text-[11.5px] mt-0.5" style={{ color: 'var(--c-ink-muted)' }}>
                  End your session on this device
                </p>
              </div>
            </div>
            <IconChevronRight size={16} style={{ color: 'var(--c-ink-faint)' }} />
          </button>
        </Section>
      </div>
    </Page>
  )
}
