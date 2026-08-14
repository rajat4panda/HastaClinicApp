/**
 * BodyMapAnnotator — Step 8
 * Interactive anterior/posterior body diagram. Click a zone to annotate it.
 * Annotations are stored as [{zone, label, color, notes}].
 */
import { useState } from 'react'
import { X } from 'lucide-react'
import { cn } from '@/lib/utils'

export interface BodyMapZone {
  zone:  string
  label: string
  color: string
  notes: string
}

interface Props {
  annotations: BodyMapZone[]
  onChange:    (annotations: BodyMapZone[]) => void
  readOnly?:   boolean
}

// Zone definitions: [id, label, cx, cy, r] on a 200x420 SVG viewport
const ZONES: { id: string; label: string; cx: number; cy: number; r: number }[] = [
  { id: 'head',          label: 'Head',            cx: 100, cy: 28,  r: 22 },
  { id: 'forehead',      label: 'Forehead',         cx: 100, cy: 16,  r: 10 },
  { id: 'neck',          label: 'Neck',             cx: 100, cy: 58,  r: 10 },
  { id: 'l-shoulder',    label: 'L Shoulder',       cx: 64,  cy: 80,  r: 12 },
  { id: 'r-shoulder',    label: 'R Shoulder',       cx: 136, cy: 80,  r: 12 },
  { id: 'chest',         label: 'Chest',            cx: 100, cy: 105, r: 20 },
  { id: 'l-upper-arm',   label: 'L Upper Arm',      cx: 46,  cy: 108, r: 11 },
  { id: 'r-upper-arm',   label: 'R Upper Arm',      cx: 154, cy: 108, r: 11 },
  { id: 'abdomen',       label: 'Abdomen',          cx: 100, cy: 148, r: 18 },
  { id: 'l-forearm',     label: 'L Forearm',        cx: 36,  cy: 148, r: 10 },
  { id: 'r-forearm',     label: 'R Forearm',        cx: 164, cy: 148, r: 10 },
  { id: 'l-hand',        label: 'L Hand',           cx: 28,  cy: 180, r: 9  },
  { id: 'r-hand',        label: 'R Hand',           cx: 172, cy: 180, r: 9  },
  { id: 'pelvis',        label: 'Pelvis',           cx: 100, cy: 185, r: 16 },
  { id: 'l-thigh',       label: 'L Thigh',          cx: 78,  cy: 228, r: 14 },
  { id: 'r-thigh',       label: 'R Thigh',          cx: 122, cy: 228, r: 14 },
  { id: 'l-knee',        label: 'L Knee',           cx: 76,  cy: 265, r: 10 },
  { id: 'r-knee',        label: 'R Knee',           cx: 124, cy: 265, r: 10 },
  { id: 'l-calf',        label: 'L Calf',           cx: 76,  cy: 300, r: 10 },
  { id: 'r-calf',        label: 'R Calf',           cx: 124, cy: 300, r: 10 },
  { id: 'l-foot',        label: 'L Foot',           cx: 74,  cy: 332, r: 9  },
  { id: 'r-foot',        label: 'R Foot',           cx: 126, cy: 332, r: 9  },
  // Face zones (enlarged head)
  { id: 'l-cheek',       label: 'L Cheek',          cx: 88,  cy: 34,  r: 7  },
  { id: 'r-cheek',       label: 'R Cheek',          cx: 112, cy: 34,  r: 7  },
  { id: 'scalp',         label: 'Scalp',            cx: 100, cy: 10,  r: 8  },
]

const COLORS = ['#EF4444','#F97316','#EAB308','#22C55E','#3B82F6','#8B5CF6','#EC4899']

export function BodyMapAnnotator({ annotations, onChange, readOnly = false }: Props) {
  const [activeZone, setActiveZone] = useState<string | null>(null)
  const [form, setForm] = useState({ label: '', color: COLORS[0], notes: '' })

  const annotatedIds = new Set(annotations.map(a => a.zone))

  function handleZoneClick(zoneId: string) {
    if (readOnly) return
    const existing = annotations.find(a => a.zone === zoneId)
    if (existing) {
      setActiveZone(zoneId)
      setForm({ label: existing.label, color: existing.color, notes: existing.notes })
    } else {
      setActiveZone(zoneId)
      setForm({ label: ZONES.find(z => z.id === zoneId)?.label ?? '', color: COLORS[0], notes: '' })
    }
  }

  function saveAnnotation() {
    if (!activeZone || !form.label.trim()) return
    const filtered = annotations.filter(a => a.zone !== activeZone)
    onChange([...filtered, { zone: activeZone, ...form }])
    setActiveZone(null)
  }

  function removeAnnotation(zone: string) {
    onChange(annotations.filter(a => a.zone !== zone))
    if (activeZone === zone) setActiveZone(null)
  }

  const activeZoneData = ZONES.find(z => z.id === activeZone)

  return (
    <div className="flex gap-4">
      {/* SVG body */}
      <div className="shrink-0">
        <svg
          viewBox="0 0 200 350"
          width={160}
          height={280}
          className="select-none"
          style={{ fontFamily: 'inherit' }}
        >
          {/* Body outline — simplified stick figure silhouette */}
          {/* Head */}
          <ellipse cx="100" cy="28" rx="22" ry="24"
            fill="var(--linen-100)" stroke="var(--linen-400)" strokeWidth="1.5" />
          {/* Neck */}
          <rect x="93" y="50" width="14" height="12" rx="3"
            fill="var(--linen-100)" stroke="var(--linen-400)" strokeWidth="1.5" />
          {/* Torso */}
          <rect x="70" y="62" width="60" height="100" rx="8"
            fill="var(--linen-100)" stroke="var(--linen-400)" strokeWidth="1.5" />
          {/* L Arm */}
          <rect x="38" y="68" width="32" height="110" rx="8"
            fill="var(--linen-100)" stroke="var(--linen-400)" strokeWidth="1.5" />
          {/* R Arm */}
          <rect x="130" y="68" width="32" height="110" rx="8"
            fill="var(--linen-100)" stroke="var(--linen-400)" strokeWidth="1.5" />
          {/* L Leg */}
          <rect x="68" y="162" width="28" height="170" rx="8"
            fill="var(--linen-100)" stroke="var(--linen-400)" strokeWidth="1.5" />
          {/* R Leg */}
          <rect x="104" y="162" width="28" height="170" rx="8"
            fill="var(--linen-100)" stroke="var(--linen-400)" strokeWidth="1.5" />

          {/* Clickable zones */}
          {ZONES.map(zone => {
            const ann = annotations.find(a => a.zone === zone.id)
            const isActive = activeZone === zone.id
            return (
              <g
                key={zone.id}
                className={readOnly ? '' : 'cursor-pointer'}
                onClick={() => handleZoneClick(zone.id)}
              >
                <circle
                  cx={zone.cx} cy={zone.cy} r={zone.r}
                  fill={ann ? ann.color : 'transparent'}
                  fillOpacity={ann ? 0.7 : 0}
                  stroke={isActive ? 'var(--mon-700)' : ann ? ann.color : 'transparent'}
                  strokeWidth={isActive ? 2 : 1}
                />
                {ann && (
                  <text
                    x={zone.cx} y={zone.cy}
                    textAnchor="middle" dominantBaseline="central"
                    fontSize="6" fill="white" fontWeight="600"
                    style={{ pointerEvents: 'none' }}
                  >
                    ✓
                  </text>
                )}
              </g>
            )
          })}
        </svg>
        {!readOnly && (
          <p
            className="text-center mt-2"
            style={{
              fontSize: '10.5px',
              color: 'var(--ink-400)',
              letterSpacing: '-0.005em',
            }}
          >
            Click a body area to annotate
          </p>
        )}
      </div>

      {/* Right panel */}
      <div className="flex-1 flex flex-col gap-3 min-w-0">
        {/* Active zone editor */}
        {activeZone && !readOnly && (
          <div
            className="rounded-xl p-3.5 space-y-2.5"
            style={{
              background: 'var(--mon-50)',
              border: '1px solid var(--mon-200)',
              boxShadow: 'var(--shadow-xs)',
            }}
          >
            <p
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '13.5px',
                fontWeight: 400,
                color: 'var(--mon-800)',
                letterSpacing: '-0.01em',
              }}
            >
              {activeZoneData?.label ?? activeZone}
            </p>
            <div>
              <label
                className="block mb-1"
                style={{
                  fontSize: '9.5px',
                  fontWeight: 600,
                  letterSpacing: '0.12em',
                  color: 'var(--mon-800)',
                  textTransform: 'uppercase',
                }}
              >
                Treatment label <span style={{ color: 'var(--kumkum-600)' }}>*</span>
              </label>
              <input
                value={form.label}
                onChange={e => setForm(f => ({ ...f, label: e.target.value }))}
                placeholder="e.g. Botox 4U"
                className="w-full rounded-md px-2.5 py-1 text-[12px] transition-shadow duration-considered"
                style={{
                  background: 'white',
                  border: '1px solid var(--mon-200)',
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.005em',
                }}
                onFocus={(e) => {
                  e.currentTarget.style.borderColor = 'var(--mon-500)'
                  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
                }}
                onBlur={(e) => {
                  e.currentTarget.style.borderColor = 'var(--mon-200)'
                  e.currentTarget.style.boxShadow = 'none'
                }}
              />
            </div>
            <div>
              <label
                className="block mb-1"
                style={{
                  fontSize: '9.5px',
                  fontWeight: 600,
                  letterSpacing: '0.12em',
                  color: 'var(--mon-800)',
                  textTransform: 'uppercase',
                }}
              >
                Notes
              </label>
              <input
                value={form.notes}
                onChange={e => setForm(f => ({ ...f, notes: e.target.value }))}
                placeholder="Optional notes"
                className="w-full rounded-md px-2.5 py-1 text-[12px] transition-shadow duration-considered"
                style={{
                  background: 'white',
                  border: '1px solid var(--mon-200)',
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.005em',
                }}
                onFocus={(e) => {
                  e.currentTarget.style.borderColor = 'var(--mon-500)'
                  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
                }}
                onBlur={(e) => {
                  e.currentTarget.style.borderColor = 'var(--mon-200)'
                  e.currentTarget.style.boxShadow = 'none'
                }}
              />
            </div>
            <div className="flex items-center gap-2">
              <span
                style={{
                  fontSize: '9.5px',
                  fontWeight: 600,
                  letterSpacing: '0.12em',
                  color: 'var(--mon-800)',
                  textTransform: 'uppercase',
                }}
              >
                Marker
              </span>
              <div className="flex items-center gap-1">
                {COLORS.map(c => (
                  <button
                    key={c}
                    type="button"
                    onClick={() => setForm(f => ({ ...f, color: c }))}
                    className={cn(
                      'h-5 w-5 rounded-full border-2 transition-transform',
                      form.color === c ? 'scale-125' : 'border-transparent'
                    )}
                    style={{
                      background: c,
                      borderColor: form.color === c ? 'var(--ink-700)' : 'transparent',
                    }}
                    aria-label={`Marker ${c}`}
                  />
                ))}
              </div>
            </div>
            <div className="flex gap-2 pt-1">
              <button
                type="button"
                onClick={saveAnnotation}
                className="inline-flex items-center rounded-full px-3.5 py-1 text-[11.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98]"
                style={{
                  background: 'var(--mon-800)',
                  color: 'var(--linen-50)',
                  boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
                  letterSpacing: '-0.005em',
                }}
              >
                Save
              </button>
              <button
                type="button"
                onClick={() => setActiveZone(null)}
                className="inline-flex items-center rounded-full px-3 py-1 text-[11.5px] transition-colors duration-decisive"
                style={{
                  background: 'transparent',
                  color: 'var(--ink-600)',
                  fontWeight: 500,
                }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        {/* Annotation list */}
        {annotations.length === 0 ? (
          <p
            style={{
              fontSize: '11.5px',
              color: 'var(--ink-400)',
              fontStyle: 'italic',
              padding: '4px 0',
            }}
          >
            No annotations yet — click a body zone to annotate.
          </p>
        ) : (
          <div className="space-y-1.5 overflow-y-auto max-h-56">
            {annotations.map(ann => (
              <div
                key={ann.zone}
                className="flex items-start gap-2.5 rounded-lg px-3 py-2"
                style={{
                  background: 'white',
                  border: '1px solid var(--linen-300)',
                }}
              >
                <div
                  className="mt-1 h-2.5 w-2.5 shrink-0 rounded-full"
                  style={{
                    background: ann.color,
                    boxShadow: `0 0 0 2px ${ann.color}22`,
                  }}
                />
                <div className="flex-1 min-w-0">
                  <div
                    className="truncate"
                    style={{
                      fontSize: '12px',
                      fontWeight: 500,
                      color: 'var(--ink-900)',
                      letterSpacing: '-0.005em',
                    }}
                  >
                    {ann.label}
                  </div>
                  <div
                    style={{
                      fontSize: '10.5px',
                      color: 'var(--ink-400)',
                      letterSpacing: '-0.005em',
                    }}
                  >
                    {ZONES.find(z => z.id === ann.zone)?.label ?? ann.zone}
                  </div>
                  {ann.notes && (
                    <div
                      className="truncate mt-0.5"
                      style={{
                        fontSize: '10.5px',
                        color: 'var(--ink-500)',
                        letterSpacing: '-0.005em',
                      }}
                    >
                      {ann.notes}
                    </div>
                  )}
                </div>
                {!readOnly && (
                  <button
                    type="button"
                    onClick={() => removeAnnotation(ann.zone)}
                    className="w-6 h-6 rounded-full flex items-center justify-center shrink-0 transition-colors duration-decisive"
                    style={{ color: 'var(--ink-400)' }}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.background = 'var(--kumkum-50)'
                      e.currentTarget.style.color = 'var(--kumkum-600)'
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.background = 'transparent'
                      e.currentTarget.style.color = 'var(--ink-400)'
                    }}
                    aria-label="Remove annotation"
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
