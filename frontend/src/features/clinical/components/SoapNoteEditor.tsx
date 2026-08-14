/**
 * HASTA — SOAP Note Editor · Editorial Wellness
 *
 * The doctor's canvas for a consultation. Four SOAP sections are
 * rendered as distinct color-coded cards — S, O, A, P — so the
 * cognitive zone is unmistakable at a glance:
 *
 *   S · Subjective   → Monsoon   (what the patient reports)
 *   O · Objective    → Gold      (what the clinician observes)
 *   A · Assessment   → Kumkum    (diagnosis — decisive, warm-red)
 *   P · Plan         → Ink       (forward action, high-contrast)
 *
 * The rest of the workspace (template quick-fill, clinical-meta row,
 * vitals, body map, photos, save bar) supports without competing.
 *
 * All hooks and payloads preserved byte-for-byte:
 *   useQuery(['clinical-templates'])        GET /clinical/templates
 *   useMutation applyTemplate               GET /clinical/templates/:code
 *   useMutation saveMutation                PUT /clinical/encounters/:id/soap
 */
import { useState, useEffect } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Save, Loader2, ChevronDown, ChevronUp, Sparkles, Camera, Map,
  User, Stethoscope, Brain, Target, Pill, CalendarClock,
  AlertCircle, Activity,
} from 'lucide-react'
import axios from '@/lib/axios'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'
import { BodyMapAnnotator, type BodyMapZone } from './BodyMapAnnotator'
import { PhotoUploadPanel } from './PhotoUploadPanel'

// ── Types (preserved verbatim) ───────────────────────────────────────────────

interface SoapData {
  subjective?: string; objective?: string; assessment?: string; plan?: string
  allergies?: string; currentMeds?: string
  vitalBpSys?: number; vitalBpDia?: number; vitalPulse?: number; vitalTemp?: number
  vitalWeight?: number; vitalHeight?: number; vitalSpo2?: number
  followUpDays?: number; followUpDate?: string; prescriptionText?: string
  bodyMapAnnotations?: BodyMapZone[]
  beforePhotos?: string[]; afterPhotos?: string[]
}

interface TemplateItem   { code: string; name: string; department: string }
interface TemplateDetail {
  code: string; name: string; subjective: string; objective: string
  assessment: string; plan: string; followUpDays: number
}

interface Props {
  encounterId:  string
  initialData?: SoapData
  onSaved?:     (data: SoapData) => void
  readOnly?:    boolean
}

// ── SOAP section design tokens ───────────────────────────────────────────────

type SoapKey = 'subjective' | 'objective' | 'assessment' | 'plan'

interface SoapSection {
  key: SoapKey
  letter: string
  label: string
  caption: string
  placeholder: string
  icon: React.ReactNode
  tintBg: string
  tintBorder: string
  tintLetter: string
  tintLetterText: string
  tintCaption: string
  tintFocus: string
}

const SOAP_SECTIONS: SoapSection[] = [
  {
    key: 'subjective',
    letter: 'S',
    label: 'Subjective',
    caption: 'What the patient reports',
    placeholder: 'Chief complaint, history of present illness, patient-reported symptoms, concerns and expectations…',
    icon: <User size={14} />,
    tintBg:         'linear-gradient(135deg, var(--mon-50), #F1EDE4)',
    tintBorder:     'var(--mon-200)',
    tintLetter:     'var(--mon-700)',
    tintLetterText: 'var(--linen-50)',
    tintCaption:    'var(--mon-800)',
    tintFocus:      'rgba(46,79,61,0.14)',
  },
  {
    key: 'objective',
    letter: 'O',
    label: 'Objective',
    caption: 'What you observe on examination',
    placeholder: 'Vital signs, physical examination, skin assessment, imaging, lab reports, photographs reviewed…',
    icon: <Stethoscope size={14} />,
    tintBg:         'linear-gradient(135deg, var(--gold-100), #F1EDE4)',
    tintBorder:     'var(--gold-300)',
    tintLetter:     'var(--gold-700)',
    tintLetterText: 'var(--linen-50)',
    tintCaption:    'var(--gold-800)',
    tintFocus:      'rgba(168,130,63,0.18)',
  },
  {
    key: 'assessment',
    letter: 'A',
    label: 'Assessment',
    caption: 'Clinical impression · diagnosis',
    placeholder: 'Primary and differential diagnoses, severity, response to prior treatment…',
    icon: <Brain size={14} />,
    tintBg:         'linear-gradient(135deg, var(--kumkum-50), #F1EDE4)',
    tintBorder:     'var(--kumkum-200)',
    tintLetter:     'var(--kumkum-600)',
    tintLetterText: 'var(--linen-50)',
    tintCaption:    'var(--kumkum-800)',
    tintFocus:      'rgba(184,84,56,0.16)',
  },
  {
    key: 'plan',
    letter: 'P',
    label: 'Plan',
    caption: 'Forward action · treatment · follow-up',
    placeholder: 'Treatment plan, procedures, prescriptions, lifestyle advice, follow-up cadence, patient education…',
    icon: <Target size={14} />,
    tintBg:         'linear-gradient(135deg, #F1EDE4, #E8E1D3)',
    tintBorder:     'var(--ink-200)',
    tintLetter:     'var(--ink-800)',
    tintLetterText: 'var(--linen-50)',
    tintCaption:    'var(--ink-700)',
    tintFocus:      'rgba(27,36,46,0.16)',
  },
]

const DEPT_ORDER: string[] = ['AESTHETIC', 'SKIN', 'HAIR', 'DENTAL', 'WELLNESS']

// ═══════════════════════════════════════════════════════════════════════════
//  Main component
// ═══════════════════════════════════════════════════════════════════════════

export default function SoapNoteEditor({
  encounterId, initialData, onSaved, readOnly = false,
}: Props) {
  const qc = useQueryClient()

  const [soap, setSoap] = useState<SoapData>(initialData ?? {})
  const [bodyMap, setBodyMap] = useState<BodyMapZone[]>(initialData?.bodyMapAnnotations ?? [])
  const [showBodyMap, setShowBodyMap] = useState(false)
  const [showPhotos, setShowPhotos] = useState(false)
  const [showVitals, setShowVitals] = useState(false)
  const [activeSection, setActiveSection] = useState<SoapKey | null>(null)

  useEffect(() => {
    if (initialData) {
      setSoap(initialData)
      setBodyMap(initialData.bodyMapAnnotations ?? [])
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialData?.subjective])

  const { data: templates = [] } = useQuery<TemplateItem[]>({
    queryKey: ['clinical-templates'],
    queryFn:  () => axios.get('/clinical/templates').then(r => r.data),
  })

  const applyTemplate = useMutation({
    mutationFn: (code: string) =>
      axios.get<TemplateDetail>(`/clinical/templates/${code}`).then(r => r.data),
    onSuccess: (t) => {
      setSoap(s => ({
        ...s,
        subjective:   t.subjective,
        objective:    t.objective,
        assessment:   t.assessment,
        plan:         t.plan,
        followUpDays: t.followUpDays,
      }))
      toast({ title: 'Template applied', description: t.name })
    },
  })

  const saveMutation = useMutation({
    mutationFn: () =>
      axios.put(`/clinical/encounters/${encounterId}/soap`, {
        ...soap,
        bodyMapAnnotations: bodyMap,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['soap', encounterId] })
      toast({ title: 'SOAP note saved' })
      onSaved?.({ ...soap, bodyMapAnnotations: bodyMap })
    },
    onError: () => toast({ title: 'Save failed', variant: 'destructive' }),
  })

  function updateField(field: string, value: string | number | undefined) {
    setSoap(s => ({ ...s, [field]: value }))
  }

  return (
    <div className="space-y-6">
      {/* ── Template quick-fill bar ───────────────────────────────────── */}
      {!readOnly && (
        <TemplateBar
          templates={templates}
          onPick={(code) => applyTemplate.mutate(code)}
          applying={applyTemplate.isPending}
        />
      )}

      {/* ── SOAP sections ─────────────────────────────────────────────── */}
      <div className="space-y-4">
        {SOAP_SECTIONS.map((section) => (
          <SoapSectionCard
            key={section.key}
            section={section}
            value={(soap[section.key] as string) ?? ''}
            onChange={(v) => updateField(section.key, v)}
            readOnly={readOnly}
            isActive={activeSection === section.key}
            onFocus={() => setActiveSection(section.key)}
            onBlur={() => setActiveSection(null)}
          />
        ))}
      </div>

      {/* ── Clinical meta row ─────────────────────────────────────────── */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <MetaPanel
          title="Prescription"
          icon={<Pill size={13} />}
          tone="monsoon"
        >
          <textarea
            value={soap.prescriptionText ?? ''}
            onChange={(e) => updateField('prescriptionText', e.target.value)}
            readOnly={readOnly}
            rows={3}
            placeholder="Medications, dosage, instructions…"
            className="w-full rounded-lg px-3 py-2 text-[13px] transition-shadow duration-considered resize-none"
            style={editableInputStyle(readOnly)}
            onFocus={inputFocus}
            onBlur={inputBlur}
          />
        </MetaPanel>

        <MetaPanel
          title="Follow-up"
          icon={<CalendarClock size={13} />}
          tone="gold"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel>In days</FieldLabel>
              <input
                type="number"
                min={0}
                value={soap.followUpDays ?? ''}
                onChange={(e) => updateField('followUpDays', e.target.value ? Number(e.target.value) : undefined)}
                readOnly={readOnly}
                placeholder="14"
                className="w-full rounded-lg px-3 py-2 text-[13px] transition-shadow duration-considered"
                style={{
                  ...editableInputStyle(readOnly),
                  fontFamily: 'var(--font-mono)',
                  letterSpacing: '0.02em',
                }}
                onFocus={inputFocus}
                onBlur={inputBlur}
              />
            </div>
            <div>
              <FieldLabel>Specific date</FieldLabel>
              <input
                type="date"
                value={soap.followUpDate ?? ''}
                onChange={(e) => updateField('followUpDate', e.target.value)}
                readOnly={readOnly}
                className="w-full rounded-lg px-3 py-2 text-[13px] transition-shadow duration-considered"
                style={{
                  ...editableInputStyle(readOnly),
                  fontFamily: 'var(--font-mono)',
                  letterSpacing: '0.02em',
                }}
                onFocus={inputFocus}
                onBlur={inputBlur}
              />
            </div>
          </div>
        </MetaPanel>

        <MetaPanel
          title="Known allergies"
          icon={<AlertCircle size={13} />}
          tone="kumkum"
        >
          <input
            type="text"
            value={soap.allergies ?? ''}
            onChange={(e) => updateField('allergies', e.target.value)}
            readOnly={readOnly}
            placeholder="NKDA or list allergies"
            className="w-full rounded-lg px-3 py-2 text-[13px] transition-shadow duration-considered"
            style={editableInputStyle(readOnly)}
            onFocus={inputFocus}
            onBlur={inputBlur}
          />
        </MetaPanel>

        <MetaPanel
          title="Current medications"
          icon={<Pill size={13} />}
          tone="linen"
        >
          <input
            type="text"
            value={soap.currentMeds ?? ''}
            onChange={(e) => updateField('currentMeds', e.target.value)}
            readOnly={readOnly}
            placeholder="Medication list"
            className="w-full rounded-lg px-3 py-2 text-[13px] transition-shadow duration-considered"
            style={editableInputStyle(readOnly)}
            onFocus={inputFocus}
            onBlur={inputBlur}
          />
        </MetaPanel>
      </div>

      {/* ── Expandable clinical tools ─────────────────────────────────── */}
      <div className="space-y-3">
        <Expandable
          open={showVitals}
          onToggle={() => setShowVitals(v => !v)}
          icon={<Activity size={13} />}
          title="Vitals"
          caption="Blood pressure, pulse, SpO₂, temperature, weight, height"
          badge={countVitals(soap)}
        >
          <VitalsGrid soap={soap} updateField={updateField} readOnly={readOnly} />
        </Expandable>

        <Expandable
          open={showBodyMap}
          onToggle={() => setShowBodyMap(v => !v)}
          icon={<Map size={13} />}
          title="Body map annotations"
          caption="Anatomical location markers for findings"
          badge={bodyMap.length}
        >
          <BodyMapAnnotator
            annotations={bodyMap}
            onChange={setBodyMap}
            readOnly={readOnly}
          />
        </Expandable>

        <Expandable
          open={showPhotos}
          onToggle={() => setShowPhotos(v => !v)}
          icon={<Camera size={13} />}
          title="Before / after photos"
          caption="Clinical photography with timestamps"
        >
          <PhotoUploadPanel encounterId={encounterId} readOnly={readOnly} />
        </Expandable>
      </div>

      {/* ── Save bar ──────────────────────────────────────────────────── */}
      {!readOnly && (
        <div
          className="flex items-center justify-between gap-3 rounded-2xl px-5 py-4"
          style={{
            background: 'var(--linen-50)',
            border: '1px dashed var(--linen-400)',
          }}
        >
          <div style={{ fontSize: '12px', color: 'var(--ink-500)', lineHeight: 1.5 }}>
            Changes are kept locally until you press save. Completed encounters are read-only.
          </div>
          <button
            onClick={() => saveMutation.mutate()}
            disabled={saveMutation.isPending}
            className="inline-flex items-center gap-2 rounded-full px-5 py-2 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50 shrink-0"
            style={{
              background: 'var(--mon-800)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
              letterSpacing: '-0.005em',
            }}
          >
            {saveMutation.isPending ? (
              <><Loader2 size={13} className="animate-spin" /> Saving…</>
            ) : (
              <><Save size={13} /> Save SOAP note</>
            )}
          </button>
        </div>
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  SOAP section card
// ═══════════════════════════════════════════════════════════════════════════

function SoapSectionCard({
  section, value, onChange, readOnly, isActive, onFocus, onBlur,
}: {
  section: SoapSection
  value: string
  onChange: (v: string) => void
  readOnly: boolean
  isActive: boolean
  onFocus: () => void
  onBlur: () => void
}) {
  const filled = value.trim().length > 0

  return (
    <section
      className="rounded-2xl overflow-hidden transition-all duration-considered ease-considered"
      style={{
        background: 'white',
        border: `1px solid ${isActive ? section.tintBorder : 'var(--linen-300)'}`,
        boxShadow: isActive
          ? `0 0 0 3px ${section.tintFocus}, var(--shadow-sm)`
          : 'var(--shadow-sm)',
      }}
    >
      {/* Header band */}
      <div
        className="flex items-start gap-4 px-5 py-4"
        style={{
          background: section.tintBg,
          borderBottom: `1px solid ${section.tintBorder}`,
        }}
      >
        <div
          className="shrink-0 w-11 h-11 rounded-full flex items-center justify-center"
          style={{
            background: section.tintLetter,
            color: section.tintLetterText,
            fontFamily: 'var(--font-display)',
            fontSize: '22px',
            fontWeight: 400,
            letterSpacing: '-0.02em',
            boxShadow: '0 2px 4px rgba(11,24,17,0.18)',
          }}
        >
          {section.letter}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <h3
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '18px',
                fontWeight: 400,
                color: 'var(--ink-900)',
                letterSpacing: '-0.015em',
                lineHeight: 1.15,
              }}
            >
              {section.label}
            </h3>
            {filled && (
              <span
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full"
                style={{
                  background: 'rgba(255,255,255,0.6)',
                  color: section.tintCaption,
                  fontSize: '9.5px',
                  fontWeight: 600,
                  letterSpacing: '0.1em',
                  textTransform: 'uppercase',
                }}
              >
                <span
                  className="w-1 h-1 rounded-full"
                  style={{ background: section.tintLetter }}
                />
                Captured
              </span>
            )}
          </div>
          <p
            className="mt-0.5 flex items-center gap-1.5"
            style={{
              fontSize: '11.5px',
              color: section.tintCaption,
              letterSpacing: '-0.005em',
            }}
          >
            <span style={{ color: section.tintCaption, opacity: 0.7 }}>
              {section.icon}
            </span>
            {section.caption}
          </p>
        </div>
      </div>

      {/* Textarea */}
      <div className="p-5">
        <textarea
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onFocus={onFocus}
          onBlur={onBlur}
          readOnly={readOnly}
          rows={section.key === 'plan' ? 5 : 4}
          placeholder={section.placeholder}
          className="w-full transition-shadow duration-considered resize-none"
          style={{
            background: 'transparent',
            border: 'none',
            outline: 'none',
            color: 'var(--ink-900)',
            fontSize: '14px',
            lineHeight: 1.65,
            letterSpacing: '-0.005em',
            fontFamily: 'var(--font-sans)',
            padding: 0,
          }}
        />
      </div>
    </section>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Template bar
// ═══════════════════════════════════════════════════════════════════════════

function TemplateBar({
  templates, onPick, applying,
}: {
  templates: TemplateItem[]
  onPick: (code: string) => void
  applying: boolean
}) {
  const [selectedDept, setSelectedDept] = useState<string | null>(null)

  if (templates.length === 0) return null

  const deptsWithTemplates = DEPT_ORDER.filter(d => templates.some(t => t.department === d))
  const visibleTemplates = selectedDept
    ? templates.filter(t => t.department === selectedDept)
    : templates

  return (
    <section
      className="rounded-2xl p-4"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <div className="flex items-start gap-3 flex-wrap">
        <div
          className="w-8 h-8 rounded-full flex items-center justify-center shrink-0"
          style={{
            background: 'var(--gold-100)',
            color: 'var(--gold-700)',
          }}
        >
          <Sparkles size={14} />
        </div>

        <div className="flex-1 min-w-0">
          <h4
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '14px',
              color: 'var(--ink-900)',
              letterSpacing: '-0.01em',
            }}
          >
            Quick-fill from a procedure template
          </h4>
          <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-500)' }}>
            Pre-populate S/O/A/P with a clinic-approved template. You can edit after applying.
          </p>

          <div className="mt-3 flex items-center gap-1.5 flex-wrap">
            <button
              onClick={() => setSelectedDept(null)}
              className="px-3 py-1 rounded-full transition-all duration-considered ease-considered"
              style={{
                fontSize: '11.5px',
                fontWeight: !selectedDept ? 500 : 450,
                color: !selectedDept ? 'var(--linen-50)' : 'var(--ink-500)',
                background: !selectedDept ? 'var(--ink-900)' : 'transparent',
                letterSpacing: '-0.005em',
              }}
            >
              All
            </button>
            {deptsWithTemplates.map(dept => {
              const active = selectedDept === dept
              return (
                <button
                  key={dept}
                  onClick={() => setSelectedDept(dept)}
                  className="px-3 py-1 rounded-full transition-all duration-considered ease-considered"
                  style={{
                    fontSize: '11.5px',
                    fontWeight: active ? 500 : 450,
                    color: active ? 'var(--linen-50)' : 'var(--ink-600)',
                    background: active ? 'var(--ink-900)' : 'var(--linen-100)',
                    letterSpacing: '-0.005em',
                  }}
                >
                  {dept.charAt(0) + dept.slice(1).toLowerCase()}
                </button>
              )
            })}
          </div>

          <div className="mt-3 flex flex-wrap gap-1.5">
            {visibleTemplates.map(t => (
              <button
                key={t.code}
                onClick={() => onPick(t.code)}
                disabled={applying}
                className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 transition-all duration-decisive disabled:opacity-50"
                style={{
                  background: 'var(--linen-50)',
                  border: '1px solid var(--linen-300)',
                  color: 'var(--ink-800)',
                  fontSize: '11.5px',
                  fontWeight: 450,
                  letterSpacing: '-0.005em',
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.background = 'var(--gold-100)'
                  e.currentTarget.style.borderColor = 'var(--gold-300)'
                  e.currentTarget.style.color = 'var(--gold-800)'
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.background = 'var(--linen-50)'
                  e.currentTarget.style.borderColor = 'var(--linen-300)'
                  e.currentTarget.style.color = 'var(--ink-800)'
                }}
              >
                <Sparkles size={10} style={{ opacity: 0.6 }} />
                {t.name}
              </button>
            ))}
          </div>
        </div>

        {applying && (
          <Loader2 size={14} className="animate-spin shrink-0 mt-2" style={{ color: 'var(--gold-600)' }} />
        )}
      </div>
    </section>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Meta panel
// ═══════════════════════════════════════════════════════════════════════════

function MetaPanel({
  title, icon, tone, children,
}: {
  title: string
  icon: React.ReactNode
  tone: 'monsoon' | 'gold' | 'kumkum' | 'linen'
  children: React.ReactNode
}) {
  const toneColors = {
    monsoon: { dot: 'var(--mon-500)',    text: 'var(--mon-700)' },
    gold:    { dot: 'var(--gold-500)',   text: 'var(--gold-700)' },
    kumkum:  { dot: 'var(--kumkum-500)', text: 'var(--kumkum-700)' },
    linen:   { dot: 'var(--ink-400)',    text: 'var(--ink-700)' },
  }[tone]

  return (
    <section
      className="rounded-2xl p-4"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <div className="flex items-center gap-2 mb-3">
        <span
          className="w-1.5 h-1.5 rounded-full"
          style={{ background: toneColors.dot }}
        />
        <span
          className="flex items-center gap-1.5"
          style={{
            fontSize: '10px',
            fontWeight: 600,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: toneColors.text,
          }}
        >
          <span style={{ color: toneColors.text, opacity: 0.7 }}>{icon}</span>
          {title}
        </span>
      </div>
      {children}
    </section>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Vitals grid
// ═══════════════════════════════════════════════════════════════════════════

const VITAL_FIELDS: { key: keyof SoapData; label: string; unit: string }[] = [
  { key: 'vitalBpSys',  label: 'BP Sys',  unit: 'mmHg' },
  { key: 'vitalBpDia',  label: 'BP Dia',  unit: 'mmHg' },
  { key: 'vitalPulse',  label: 'Pulse',   unit: 'bpm' },
  { key: 'vitalSpo2',   label: 'SpO₂',    unit: '%' },
  { key: 'vitalTemp',   label: 'Temp',    unit: '°C' },
  { key: 'vitalWeight', label: 'Weight',  unit: 'kg' },
  { key: 'vitalHeight', label: 'Height',  unit: 'cm' },
]

function countVitals(soap: SoapData): number {
  return VITAL_FIELDS.reduce((n, f) => n + (soap[f.key] != null && soap[f.key] !== '' ? 1 : 0), 0)
}

function VitalsGrid({
  soap, updateField, readOnly,
}: {
  soap: SoapData
  updateField: (field: string, value: string | number | undefined) => void
  readOnly: boolean
}) {
  return (
    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
      {VITAL_FIELDS.map(({ key, label, unit }) => (
        <div key={key}>
          <FieldLabel>
            {label} <span style={{ color: 'var(--ink-300)', letterSpacing: 0 }}>({unit})</span>
          </FieldLabel>
          <input
            type="number"
            step="any"
            value={(soap as any)[key] ?? ''}
            onChange={(e) => updateField(key, e.target.value ? Number(e.target.value) : undefined)}
            readOnly={readOnly}
            className="w-full rounded-lg px-2.5 py-1.5 text-[13px] transition-shadow duration-considered"
            style={{
              ...editableInputStyle(readOnly),
              fontFamily: 'var(--font-mono)',
              letterSpacing: '0.02em',
              textAlign: 'center',
            }}
            onFocus={inputFocus}
            onBlur={inputBlur}
          />
        </div>
      ))}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Expandable section
// ═══════════════════════════════════════════════════════════════════════════

function Expandable({
  open, onToggle, icon, title, caption, badge, children,
}: {
  open: boolean
  onToggle: () => void
  icon: React.ReactNode
  title: string
  caption: string
  badge?: number
  children: React.ReactNode
}) {
  return (
    <section
      className="rounded-2xl overflow-hidden"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <button
        onClick={onToggle}
        className="w-full flex items-center justify-between gap-3 px-5 py-3.5 text-left transition-colors duration-decisive"
        style={{ background: open ? 'var(--linen-50)' : 'transparent' }}
        onMouseEnter={(e) => { if (!open) e.currentTarget.style.background = 'var(--linen-50)' }}
        onMouseLeave={(e) => { if (!open) e.currentTarget.style.background = 'transparent' }}
      >
        <div className="flex items-center gap-3 min-w-0">
          <span
            className="w-8 h-8 rounded-full flex items-center justify-center shrink-0"
            style={{
              background: open ? 'var(--mon-100)' : 'var(--linen-100)',
              color: open ? 'var(--mon-700)' : 'var(--ink-500)',
            }}
          >
            {icon}
          </span>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span
                style={{
                  fontFamily: 'var(--font-display)',
                  fontSize: '15px',
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.01em',
                }}
              >
                {title}
              </span>
              {badge != null && badge > 0 && (
                <span
                  className="inline-flex items-center justify-center min-w-[20px] px-1.5 h-5 rounded-full"
                  style={{
                    background: 'var(--mon-100)',
                    color: 'var(--mon-800)',
                    fontSize: '10px',
                    fontWeight: 600,
                    letterSpacing: '0.02em',
                  }}
                >
                  {badge}
                </span>
              )}
            </div>
            <p className="mt-0.5 truncate" style={{ fontSize: '11.5px', color: 'var(--ink-500)' }}>
              {caption}
            </p>
          </div>
        </div>
        <span className="shrink-0" style={{ color: 'var(--ink-400)' }}>
          {open ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
        </span>
      </button>

      {open && (
        <div
          className="px-5 py-4"
          style={{ borderTop: '1px solid var(--linen-200)' }}
        >
          {children}
        </div>
      )}
    </section>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Shared primitives
// ═══════════════════════════════════════════════════════════════════════════

function FieldLabel({ children }: { children: React.ReactNode }) {
  return (
    <label
      className="block mb-1.5"
      style={{
        fontSize: '10px',
        fontWeight: 600,
        letterSpacing: '0.12em',
        color: 'var(--ink-500)',
        textTransform: 'uppercase',
      }}
    >
      {children}
    </label>
  )
}

function editableInputStyle(readOnly: boolean): React.CSSProperties {
  return {
    background: readOnly ? 'var(--linen-50)' : 'white',
    border: '1px solid var(--linen-300)',
    color: 'var(--ink-900)',
    letterSpacing: '-0.005em',
    cursor: readOnly ? 'not-allowed' : 'text',
  }
}

function inputFocus(e: React.FocusEvent<HTMLInputElement | HTMLTextAreaElement>) {
  e.currentTarget.style.borderColor = 'var(--mon-500)'
  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
}

function inputBlur(e: React.FocusEvent<HTMLInputElement | HTMLTextAreaElement>) {
  e.currentTarget.style.borderColor = 'var(--linen-300)'
  e.currentTarget.style.boxShadow = 'none'
}
