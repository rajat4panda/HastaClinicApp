// tailwind.config.ts
// HASTA — "Aperture" console design system (Tailwind layer)              S33-UI
//
// Strategy:
//   • All shadcn HSL plumbing stays intact (theme reads from globals.css).
//   • Raw Tailwind ramps the feature pages already use are REMAPPED so every
//     existing utility (`bg-indigo-600`, `text-slate-500`, `border-gray-200`)
//     renders in Aperture colours with zero per-page edits.
//   • Legacy Hasta namespaces (`mon`, `linen`, `kumkum`, `gold`, `ink`,
//     `navy`, `teal`, `brand`) are likewise remapped, not removed.
//
// Semantic discipline — this is the one meaningful change from the previous
// config: BRAND and SUCCESS are no longer the same hue. Previously emerald/teal
// were folded into the brand green, so a "paid" badge and a primary button were
// indistinguishable. Now:
//     indigo / violet / purple  → iris    (brand)
//     emerald / teal / green    → green   (success — stays green)
//     amber / gold              → amber   (warning)
//     rose / red / kumkum       → red     (danger)
//     slate / gray / stone / zinc / neutral → cool neutral (chrome)
import type { Config } from 'tailwindcss'
import forms from '@tailwindcss/forms'

// ── Aperture ramps ────────────────────────────────────────────────────────────
const iris = {
  50:'#f4f4fe',100:'#eeeefc',200:'#d8d8f8',300:'#babaf2',400:'#8f8fe6',
  500:'#6f6fdd',600:'#5b5bd6',700:'#4747be',800:'#33338f',900:'#262670',950:'#191948',
}
const neutral = {
  50:'#f8f8fa',100:'#f1f1f4',200:'#e6e6eb',300:'#d2d2da',400:'#b2b2bc',
  500:'#8a8a94',600:'#66666f',700:'#4a4a53',800:'#33333b',900:'#101014',950:'#08080b',
}
const green = {
  50:'#e6f6ee',100:'#c6ebda',200:'#93d9bb',300:'#5cc298',400:'#28a877',
  500:'#12946a',600:'#0e8a55',700:'#0b6f45',800:'#0a5837',900:'#08462d',950:'#04281a',
}
const amber = {
  50:'#fdf7ea',100:'#fbeccd',200:'#f6d795',300:'#eebf5c',400:'#e0a52c',
  500:'#c98a0c',600:'#b26a00',700:'#8e5403',800:'#6f4207',900:'#52310a',950:'#2e1b05',
}
const red = {
  50:'#fdecec',100:'#fbd8d9',200:'#f6b3b5',300:'#ee8589',400:'#e15358',
  500:'#d33b41',600:'#ce2c31',700:'#a92126',800:'#841c20',900:'#5f1618',950:'#380c0d',
}
const cyanSeries = {
  50:'#eaf7fe',100:'#cdecfc',200:'#9ad9f8',300:'#63c4f3',400:'#3bb5f0',
  500:'#1c9fdd',600:'#1381b6',700:'#136892',800:'#155476',900:'#154662',950:'#0c2c40',
}

export default {
  darkMode: ['class'],
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // ═════════════════════════════════════════════════════════════════
        //  Raw Tailwind ramp overrides — this is what re-skins every page.
        // ═════════════════════════════════════════════════════════════════
        indigo:  iris,
        violet:  iris,
        purple:  iris,
        fuchsia: iris,

        emerald: green,
        green:   green,

        slate:   neutral,
        gray:    neutral,
        stone:   neutral,
        zinc:    neutral,

        amber:   amber,
        yellow:  amber,
        orange:  amber,

        rose:    red,
        red:     red,
        pink:    red,

        sky:     cyanSeries,
        cyan:    cyanSeries,
        blue:    iris,   // "info" blue folds into brand iris — one cool hue only

        // ═════════════════════════════════════════════════════════════════
        //  Categorical series ramp — for composition bars, charts, legends.
        //  Literal class names only (`bg-series-1` … `bg-series-6`); never
        //  construct these at runtime or the JIT scanner will miss them.
        // ═════════════════════════════════════════════════════════════════
        series: {
          1: '#3bb5f0',
          2: '#f0913b',
          3: '#2fb574',
          4: '#5b5bd6',
          5: '#a855f7',
          6: '#94949f',
        },

        // Notice band (the pale attention strip)
        notice: {
          bg:     '#fdfbec',
          border: '#f0e6bc',
          dot:    '#d9a404',
          ink:    '#6b5405',
        },

        // ═════════════════════════════════════════════════════════════════
        //  Legacy Hasta namespaces
        // ═════════════════════════════════════════════════════════════════
        mon: iris,

        linen: {
          50:  '#efeff2',
          100: '#f6f6f8',
          200: '#ecedf0',
          300: '#e6e6eb',
          400: '#dcdce3',
          500: '#b2b2bc',
          600: '#8a8a94',
          700: '#66666f',
          800: '#33333b',
          900: '#101014',
        },

        kumkum: red,
        gold:   amber,
        ink:    neutral,
        navy:   iris,
        teal:   green,

        brand: {
          navy: '#33338f',
          teal: '#5b5bd6',
          sky:  '#8f8fe6',
          iris: '#5b5bd6',
        },

        // ═════════════════════════════════════════════════════════════════
        //  Shadcn/ui CSS variable mappings (unchanged plumbing)
        // ═════════════════════════════════════════════════════════════════
        border:      'hsl(var(--border))',
        input:       'hsl(var(--input))',
        ring:        'hsl(var(--ring))',
        background:  'hsl(var(--background))',
        foreground:  'hsl(var(--foreground))',
        primary: {
          DEFAULT:    'hsl(var(--primary))',
          foreground: 'hsl(var(--primary-foreground))',
        },
        secondary: {
          DEFAULT:    'hsl(var(--secondary))',
          foreground: 'hsl(var(--secondary-foreground))',
        },
        destructive: {
          DEFAULT:    'hsl(var(--destructive))',
          foreground: 'hsl(var(--destructive-foreground))',
        },
        muted: {
          DEFAULT:    'hsl(var(--muted))',
          foreground: 'hsl(var(--muted-foreground))',
        },
        accent: {
          DEFAULT:    'hsl(var(--accent))',
          foreground: 'hsl(var(--accent-foreground))',
        },
        popover: {
          DEFAULT:    'hsl(var(--popover))',
          foreground: 'hsl(var(--popover-foreground))',
        },
        card: {
          DEFAULT:    'hsl(var(--card))',
          foreground: 'hsl(var(--card-foreground))',
        },
      },

      borderRadius: {
        lg: 'var(--radius)',
        md: 'calc(var(--radius) - 2px)',
        sm: 'calc(var(--radius) - 4px)',
        panel: 'var(--radius-xl)',
      },

      boxShadow: {
        card:  'var(--shadow-card)',
        raise: 'var(--shadow-raise)',
        panel: 'var(--shadow-sm)',
      },

      fontFamily: {
        // Two-role pairing: Inter Tight carries titles and numerals (tight,
        // heavy); Inter carries everything readable at body size.
        sans:    ['Inter', 'system-ui', 'sans-serif'],
        display: ['Inter Tight', 'Inter', 'system-ui', 'sans-serif'],
        geist:   ['Inter', 'system-ui', 'sans-serif'], // legacy alias
        mono:    ['JetBrains Mono', 'ui-monospace', 'monospace'],
      },

      letterSpacing: {
        tightest: '-0.035em',
        tighter:  '-0.028em',
        micro:    '0.09em',
      },

      transitionTimingFunction: {
        calm:       'cubic-bezier(0.32, 0.72, 0, 1)',
        considered: 'cubic-bezier(0.32, 0.72, 0, 1)',
        decisive:   'cubic-bezier(0.32, 0.72, 0, 1)',
      },
      transitionDuration: {
        considered: '180ms',
        decisive:   '110ms',
        calm:       '260ms',
      },
      keyframes: {
        kpiReveal: {
          from: { opacity: '0', transform: 'translateY(10px)' },
          to:   { opacity: '1', transform: 'translateY(0)' },
        },
        panelReveal: {
          from: { opacity: '0', transform: 'translateY(8px)' },
          to:   { opacity: '1', transform: 'translateY(0)' },
        },
        livePulse: {
          '0%, 100%': { opacity: '1' },
          '50%':      { opacity: '0.28' },
        },
      },
      animation: {
        'kpi-reveal':   'kpiReveal 360ms cubic-bezier(0.32, 0.72, 0, 1) both',
        'panel-reveal': 'panelReveal 400ms cubic-bezier(0.32, 0.72, 0, 1) both',
        'live-pulse':   'livePulse 2s ease-in-out infinite',
      },
    },
  },
  plugins: [forms],
} satisfies Config
