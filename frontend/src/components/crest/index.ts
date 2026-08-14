/**
 * Crest / Aperture UI primitives — barrel export.
 *
 * Use from new code as:
 *   import { Btn, Badge, StatusBadge } from '@/components/crest'
 *   import { PageHead, StatCard, ScoreCard, Notice } from '@/components/crest'
 */
export { Btn } from './Btn'
export { Badge, StatusBadge } from './Badge'
export type { BadgeVariant } from './Badge'

// Legacy primitives — still used by ~25 pages, restyled in place.
export { KpiCard, Panel, PageHeader, ProgressBar, EmptyState } from './Cards'

// Console primitives (S33-UI).
export {
  PageHead, Notice, ScoreCard, StatCard, AiNote,
  CompositionBar, SectionHead, SERIES_COLORS, seriesColor,
} from './Console'
export type { Fact, ScoreAction, CompositionSegment, Direction } from './Console'
