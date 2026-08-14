/**
 * HASTA Customer — Icon library.
 * Pure SVG, stroke-based, all 20×20 with `currentColor`. No external deps.
 */
import type { SVGProps } from 'react'

type IconProps = SVGProps<SVGSVGElement> & { size?: number }

const base = (p: IconProps) => ({
  width: p.size ?? 20,
  height: p.size ?? 20,
  viewBox: '0 0 20 20',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.5,
  strokeLinecap: 'round' as const,
  strokeLinejoin: 'round' as const,
  ...p,
})

export const IconHome = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M3 9l7-6 7 6v8a1.5 1.5 0 0 1-1.5 1.5H12V13H8v5.5H4.5A1.5 1.5 0 0 1 3 17V9z" />
  </svg>
)

export const IconSparkle = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M10 2.5l1.6 4.4 4.4 1.6-4.4 1.6L10 14.5 8.4 10.1 4 8.5l4.4-1.6L10 2.5z" />
    <path d="M16 13.5l.7 1.9 1.8.6-1.8.6-.7 1.9-.6-1.9-1.9-.6 1.9-.6.6-1.9z" opacity=".7" />
  </svg>
)

export const IconCalendar = (p: IconProps) => (
  <svg {...base(p)}>
    <rect x="3" y="4.5" width="14" height="13" rx="2" />
    <path d="M3 8.5h14M7 2.5v3M13 2.5v3" />
  </svg>
)

export const IconUser = (p: IconProps) => (
  <svg {...base(p)}>
    <circle cx="10" cy="7" r="3.2" />
    <path d="M3.5 17.5c.8-3.2 3.3-5 6.5-5s5.7 1.8 6.5 5" />
  </svg>
)

export const IconReceipt = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M5 2.5h10v15l-2-1.5-1.6 1.5L10 16l-1.4 1.5L7 16l-2 1.5v-15z" />
    <path d="M7.5 6.5h5M7.5 9.5h5M7.5 12.5h3" />
  </svg>
)

export const IconClock = (p: IconProps) => (
  <svg {...base(p)}>
    <circle cx="10" cy="10" r="7.5" />
    <path d="M10 6v4.2l2.7 1.8" />
  </svg>
)

export const IconMapPin = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M10 18s6-5 6-10a6 6 0 1 0-12 0c0 5 6 10 6 10z" />
    <circle cx="10" cy="8" r="2.3" />
  </svg>
)

export const IconArrowRight = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M4 10h12M11 5l5 5-5 5" />
  </svg>
)

export const IconArrowLeft = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M16 10H4M9 15l-5-5 5-5" />
  </svg>
)

export const IconChevronRight = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M7.5 4l6 6-6 6" />
  </svg>
)

export const IconChevronDown = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M5 7.5l5 5 5-5" />
  </svg>
)

export const IconSearch = (p: IconProps) => (
  <svg {...base(p)}>
    <circle cx="9" cy="9" r="5.5" />
    <path d="M13.5 13.5L17 17" />
  </svg>
)

export const IconCheck = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M4 10.5l4 4 8-9" strokeWidth={2} />
  </svg>
)

export const IconX = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M5 5l10 10M15 5L5 15" />
  </svg>
)

export const IconPlus = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M10 4v12M4 10h12" />
  </svg>
)

export const IconShield = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M10 2.5L4 5v5.5c0 3.5 2.5 6.5 6 8 3.5-1.5 6-4.5 6-8V5l-6-2.5z" />
    <path d="M7.5 10l2 2 3.5-3.5" />
  </svg>
)

export const IconPhone = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M5.5 3.5h3l1.5 4-2 1.2a9 9 0 0 0 3.3 3.3l1.2-2 4 1.5v3a1.5 1.5 0 0 1-1.5 1.5C8.5 16.5 3.5 11.5 3.5 5a1.5 1.5 0 0 1 1.5-1.5h.5z" />
  </svg>
)

export const IconMail = (p: IconProps) => (
  <svg {...base(p)}>
    <rect x="3" y="5" width="14" height="10" rx="1.5" />
    <path d="M3.5 5.5l6.5 5 6.5-5" />
  </svg>
)

export const IconHeart = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M10 17s-6-4-6-8.5A3.5 3.5 0 0 1 10 6a3.5 3.5 0 0 1 6 2.5c0 4.5-6 8.5-6 8.5z" />
  </svg>
)

export const IconDownload = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M10 3v10m0 0l-4-4m4 4l4-4M3 16h14" />
  </svg>
)

export const IconEdit = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M13 4l3 3-9 9H4v-3l9-9z" />
  </svg>
)

export const IconLogOut = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M8 3.5H4.5a1 1 0 0 0-1 1v11a1 1 0 0 0 1 1H8M12.5 6.5l3.5 3.5-3.5 3.5M16 10H8" />
  </svg>
)

export const IconBell = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M5 15h10l-1.5-2v-3.5a3.5 3.5 0 1 0-7 0V13L5 15z" />
    <path d="M8.5 17.5a1.5 1.5 0 0 0 3 0" />
  </svg>
)

export const IconInfo = (p: IconProps) => (
  <svg {...base(p)}>
    <circle cx="10" cy="10" r="7.5" />
    <path d="M10 9.5v4M10 6.5v.01" strokeWidth={1.8} />
  </svg>
)

export const IconAlert = (p: IconProps) => (
  <svg {...base(p)}>
    <path d="M10 2.5l8 14H2l8-14z" />
    <path d="M10 8v3M10 13.5v.01" strokeWidth={1.8} />
  </svg>
)

export const IconCamera = (p: IconProps) => (
  <svg {...base(p)}>
    <rect x="2.5" y="6" width="15" height="11" rx="2" />
    <circle cx="10" cy="11.5" r="3" />
    <path d="M7 6l1.5-2h3L13 6" />
  </svg>
)

/** HASTA monogram — used as the app mark in header/auth */
export const HastaMark = ({ size = 32, className }: { size?: number; className?: string }) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 32 32"
    className={className}
    aria-label="HASTA"
  >
    <rect width="32" height="32" rx="9" fill="var(--c-teal)" />
    <path
      d="M10 9v14M22 9v14M10 16h12"
      stroke="#FAF8F5"
      strokeWidth="2.2"
      strokeLinecap="round"
    />
    <circle cx="16" cy="16" r="1.6" fill="var(--c-gold)" />
  </svg>
)
