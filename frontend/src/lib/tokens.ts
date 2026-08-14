/**
 * HASTA Phase 2A · Design tokens (JS/TS access)
 *
 * For cases where JS needs token values — Framer Motion configs, canvas drawing,
 * Chart.js themes, SVG attributes. For CSS, use the classes / variables in
 * src/styles/customer.css instead.
 *
 * Source of truth: Phase 2A Artifact 1 (Foundations). Keep in sync with
 * customer.css when tokens change.
 */

export const colors = {
  monsoon: {
    50:  '#F0F5F1',
    100: '#DDE8DB',
    200: '#BFD4BD',
    300: '#8FB195',
    400: '#5D8870',
    500: '#3F6B54',
    600: '#2E4F3D',
    800: '#1F3529',
    900: '#0F1D16',
  },
  linen: {
    50:  '#FDFBF6',
    100: '#F7F1E8',
    200: '#EFE7DC',
    300: '#E5D8C2',
    400: '#D9C5A8',
    500: '#B8A485',
    600: '#8A7559',
    800: '#5A4A30',
    900: '#2E2418',
  },
  ink: {
    50:  '#F5F2ED',
    100: '#E8E2D6',
    200: '#C8BFAE',
    300: '#A89C88',
    400: '#8A7E6A',
    500: '#6B5A44',
    600: '#4A3E2E',
    800: '#2E2418',
    900: '#1A130B',
  },
  semantic: {
    success:          '#2E4F3D',
    successSubtle:    '#DDE8DB',
    successInk:       '#1F3529',
    caution:          '#C17D2F',
    cautionSubtle:    '#F5E2C0',
    cautionInk:       '#6B4810',
    attention:        '#9C3A28',
    attentionSubtle:  '#F2DBD1',
    attentionInk:     '#6B2C18',
    info:             '#3D5F7A',
    infoSubtle:       '#DDE4EE',
    infoInk:          '#2C4558',
  },
} as const

export const spacing = {
  1: '4px',
  2: '8px',
  3: '12px',
  4: '16px',
  5: '24px',
  6: '32px',
  7: '48px',
  8: '64px',
  9: '96px',
} as const

export const radius = {
  subtle:  '4px',
  default: '8px',
  card:    '12px',
  surface: '16px',
  pill:    '9999px',
} as const

export const motion = {
  duration: {
    calm:       '2400ms',
    considered: '240ms',
    decisive:   '160ms',
  },
  /** Framer-Motion compatible cubic-bezier tuples */
  easingTuple: {
    calm:       [0.4, 0, 0.2, 1] as const,
    considered: [0.65, 0, 0.35, 1] as const,
    decisive:   [0.87, 0, 0.13, 1] as const,
  },
  /** CSS string form */
  easingCss: {
    calm:       'cubic-bezier(0.4, 0, 0.2, 1)',
    considered: 'cubic-bezier(0.65, 0, 0.35, 1)',
    decisive:   'cubic-bezier(0.87, 0, 0.13, 1)',
  },
} as const

export const fonts = {
  display: "'Inter Tight', 'Inter', system-ui, sans-serif",
  body:    "'Inter', system-ui, -apple-system, sans-serif",
  mono:    "'JetBrains Mono', ui-monospace, monospace",
} as const

export const typeScale = {
  micro:   { size: 10, lineHeight: 14, weight: 500, letterSpacing: '0.15em' },
  caption: { size: 13, lineHeight: 20, weight: 400 },
  body:    { size: 15, lineHeight: 24, weight: 400 },
  h3:      { size: 18, lineHeight: 23, weight: 500, letterSpacing: '-0.01em' },
  h2:      { size: 24, lineHeight: 29, weight: 400, letterSpacing: '-0.015em' },
  h1:      { size: 32, lineHeight: 37, weight: 400, letterSpacing: '-0.02em' },
  display: { size: 42, lineHeight: 44, weight: 400, letterSpacing: '-0.025em' },
} as const

export const tokens = { colors, spacing, radius, motion, fonts, typeScale } as const
export type Tokens = typeof tokens
