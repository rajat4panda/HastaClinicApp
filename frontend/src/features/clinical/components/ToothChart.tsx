/**
 * HASTA — Tooth Chart (Odontogram) · Editorial Wellness
 *
 * FDI notation — 4 quadrants, 8 teeth each.
 *
 *   State tints:
 *     Selected  → Monsoon-700 (primary action)
 *     Treated   → Gold-100 border Gold-400 (previously recorded)
 *     Healthy   → White on Linen-300 border (baseline)
 *
 * Props unchanged: selected / onToggle / treated? / disabled?
 */
import { useState } from 'react'
import { cn } from '@/lib/utils'

// FDI Notation: Upper-right=11-18, Upper-left=21-28, Lower-left=31-38, Lower-right=41-48
const UPPER_RIGHT = [18, 17, 16, 15, 14, 13, 12, 11]
const UPPER_LEFT  = [21, 22, 23, 24, 25, 26, 27, 28]
const LOWER_LEFT  = [31, 32, 33, 34, 35, 36, 37, 38]
const LOWER_RIGHT = [48, 47, 46, 45, 44, 43, 42, 41]

const TOOTH_NAMES: Record<number, string> = {
  11: 'Central Incisor', 12: 'Lateral Incisor', 13: 'Canine',
  14: 'First Premolar',  15: 'Second Premolar', 16: 'First Molar',
  17: 'Second Molar',    18: 'Third Molar (Wisdom)',
  21: 'Central Incisor', 22: 'Lateral Incisor', 23: 'Canine',
  24: 'First Premolar',  25: 'Second Premolar', 26: 'First Molar',
  27: 'Second Molar',    28: 'Third Molar (Wisdom)',
  31: 'Central Incisor', 32: 'Lateral Incisor', 33: 'Canine',
  34: 'First Premolar',  35: 'Second Premolar', 36: 'First Molar',
  37: 'Second Molar',    38: 'Third Molar (Wisdom)',
  41: 'Central Incisor', 42: 'Lateral Incisor', 43: 'Canine',
  44: 'First Premolar',  45: 'Second Premolar', 46: 'First Molar',
  47: 'Second Molar',    48: 'Third Molar (Wisdom)',
}

interface Props {
  selected: string[]
  onToggle: (tooth: string) => void
  treated?: string[]
  disabled?: boolean
}

// ═══════════════════════════════════════════════════════════════════════════

function ToothButton({
  num, selected, treated, hovered, onEnter, onLeave, onClick, disabled,
}: {
  num: number
  selected: boolean
  treated: boolean
  hovered: boolean
  onEnter: () => void
  onLeave: () => void
  onClick: () => void
  disabled?: boolean
}) {
  // State styling
  let bg:     string
  let border: string
  let text:   string
  let dot:    string

  if (selected) {
    bg     = 'var(--mon-700)'
    border = 'var(--mon-800)'
    text   = 'var(--linen-50)'
    dot    = 'var(--gold-400)'
  } else if (treated) {
    bg     = 'var(--gold-100)'
    border = 'var(--gold-400)'
    text   = 'var(--gold-800)'
    dot    = 'var(--gold-600)'
  } else {
    bg     = 'white'
    border = hovered ? 'var(--mon-400)' : 'var(--linen-300)'
    text   = 'var(--ink-600)'
    dot    = 'var(--ink-200)'
  }

  return (
    <button
      type="button"
      onClick={onClick}
      onMouseEnter={onEnter}
      onMouseLeave={onLeave}
      disabled={disabled}
      title={`${num} — ${TOOTH_NAMES[num] ?? ''}`}
      className={cn(
        'w-7 h-10 rounded-md transition-all duration-considered ease-considered flex flex-col items-center justify-center gap-0.5',
        'focus:outline-none',
        selected && 'scale-[1.06]',
        !disabled && !selected && 'hover:scale-[1.06]',
        disabled && 'cursor-not-allowed opacity-50',
      )}
      style={{
        background: bg,
        border: `1px solid ${border}`,
        color: text,
        fontFamily: 'var(--font-mono)',
        fontSize: '10px',
        fontWeight: 500,
        letterSpacing: '0.02em',
        boxShadow: selected ? '0 2px 4px rgba(11,24,17,0.28)' : 'none',
      }}
    >
      <span style={{ lineHeight: 1 }}>{num}</span>
      <span
        className="w-1 h-1 rounded-full"
        style={{ background: dot }}
      />
    </button>
  )
}

function QuadrantLabel({ label }: { label: string }) {
  return (
    <div
      style={{
        fontSize: '9.5px',
        color: 'var(--ink-400)',
        fontWeight: 600,
        letterSpacing: '0.1em',
        textTransform: 'uppercase',
        textAlign: 'center',
        padding: '4px 0',
      }}
    >
      {label}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════

export default function ToothChart({ selected, onToggle, treated = [], disabled }: Props) {
  const [hovered, setHovered] = useState<number | null>(null)
  const selectedSet = new Set(selected)
  const treatedSet  = new Set(treated)

  return (
    <div
      className="rounded-xl p-5 select-none"
      style={{
        background: 'var(--linen-50)',
        border: '1px solid var(--linen-300)',
      }}
    >
      {/* Title */}
      <div className="flex items-center justify-between mb-4 flex-wrap gap-2">
        <div>
          <h4
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '15px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.01em',
            }}
          >
            Odontogram
          </h4>
          <p
            className="mt-0.5"
            style={{
              fontSize: '11px',
              color: 'var(--ink-400)',
              letterSpacing: '-0.005em',
            }}
          >
            FDI notation · click a tooth to select
          </p>
        </div>

        {hovered && (
          <div
            className="rounded-full px-2.5 py-1"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              fontSize: '11px',
              color: 'var(--ink-700)',
              boxShadow: 'var(--shadow-xs)',
            }}
          >
            <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 500, letterSpacing: '0.02em' }}>
              {hovered}
            </span>
            <span style={{ color: 'var(--ink-400)' }}> · </span>
            <span style={{ letterSpacing: '-0.005em' }}>
              {TOOTH_NAMES[hovered]}
            </span>
          </div>
        )}
      </div>

      {/* Upper arch */}
      <div className="flex gap-px justify-center">
        {UPPER_RIGHT.map(n => (
          <ToothButton
            key={n}
            num={n}
            selected={selectedSet.has(String(n))}
            treated={treatedSet.has(String(n))}
            hovered={hovered === n}
            onEnter={() => setHovered(n)}
            onLeave={() => setHovered(null)}
            onClick={() => onToggle(String(n))}
            disabled={disabled}
          />
        ))}
        <div className="w-3" />
        {UPPER_LEFT.map(n => (
          <ToothButton
            key={n}
            num={n}
            selected={selectedSet.has(String(n))}
            treated={treatedSet.has(String(n))}
            hovered={hovered === n}
            onEnter={() => setHovered(n)}
            onLeave={() => setHovered(null)}
            onClick={() => onToggle(String(n))}
            disabled={disabled}
          />
        ))}
      </div>
      <div className="flex justify-center gap-px mt-1">
        <QuadrantLabel label="← Upper Right · Q1" />
        <div className="w-16" />
        <QuadrantLabel label="Upper Left · Q2 →" />
      </div>

      {/* Divider — warm dashed */}
      <div
        className="my-3"
        style={{
          height: 0,
          borderTop: '1px dashed var(--linen-400)',
        }}
      />

      {/* Lower arch */}
      <div className="flex gap-px justify-center">
        {LOWER_RIGHT.slice().reverse().map(n => (
          <ToothButton
            key={n}
            num={n}
            selected={selectedSet.has(String(n))}
            treated={treatedSet.has(String(n))}
            hovered={hovered === n}
            onEnter={() => setHovered(n)}
            onLeave={() => setHovered(null)}
            onClick={() => onToggle(String(n))}
            disabled={disabled}
          />
        ))}
        <div className="w-3" />
        {LOWER_LEFT.map(n => (
          <ToothButton
            key={n}
            num={n}
            selected={selectedSet.has(String(n))}
            treated={treatedSet.has(String(n))}
            hovered={hovered === n}
            onEnter={() => setHovered(n)}
            onLeave={() => setHovered(null)}
            onClick={() => onToggle(String(n))}
            disabled={disabled}
          />
        ))}
      </div>
      <div className="flex justify-center gap-px mt-1">
        <QuadrantLabel label="← Lower Right · Q4" />
        <div className="w-16" />
        <QuadrantLabel label="Lower Left · Q3 →" />
      </div>

      {/* Legend + selection */}
      <div
        className="mt-4 pt-3 flex items-center justify-between gap-3 flex-wrap"
        style={{ borderTop: '1px solid var(--linen-300)' }}
      >
        <div className="flex items-center gap-4 flex-wrap">
          <LegendChip color="var(--mon-700)" border="var(--mon-800)" label="Selected" />
          <LegendChip color="var(--gold-100)" border="var(--gold-400)" label="Treated" />
          <LegendChip color="white" border="var(--linen-300)" label="Healthy" />
        </div>

        {selected.length > 0 && (
          <div
            className="rounded-full px-3 py-1 inline-flex items-center gap-2"
            style={{
              background: 'var(--mon-100)',
              border: '1px solid var(--mon-200)',
            }}
          >
            <span
              style={{
                fontSize: '10px',
                fontWeight: 600,
                color: 'var(--mon-700)',
                letterSpacing: '0.1em',
                textTransform: 'uppercase',
              }}
            >
              Selected
            </span>
            <span
              style={{
                fontFamily: 'var(--font-mono)',
                fontSize: '11.5px',
                color: 'var(--mon-800)',
                fontWeight: 500,
                letterSpacing: '0.02em',
              }}
            >
              {selected.join(', ')}
            </span>
          </div>
        )}
      </div>
    </div>
  )
}

function LegendChip({
  color, border, label,
}: {
  color: string
  border: string
  label: string
}) {
  return (
    <div className="flex items-center gap-1.5">
      <span
        className="w-3 h-3 rounded-sm"
        style={{
          background: color,
          border: `1px solid ${border}`,
        }}
      />
      <span
        style={{
          fontSize: '10.5px',
          color: 'var(--ink-500)',
          letterSpacing: '-0.005em',
        }}
      >
        {label}
      </span>
    </div>
  )
}
