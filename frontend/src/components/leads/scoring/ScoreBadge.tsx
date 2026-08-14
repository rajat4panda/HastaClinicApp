/**
 * components/leads/scoring/ScoreBadge.tsx — compact lead-score pill.
 *
 * Used on the Leads list rows and the Lead Detail header. Shows the
 * 0-100 number and a coloured bucket label. Hover surfaces the
 * timestamp of the last recompute via the title attribute so support
 * can debug "why didn't this lead heat up yet?".
 *
 * Three sizes: 'sm' for list rows (compact), 'md' for cards/columns,
 * 'lg' for the detail page header.
 */
import { cn } from '@/lib/utils'
import {
  BUCKET_LABEL,
  BUCKET_TONE,
  type ScoreBucket,
} from '@/api/leadScoring'
import { formatDistanceToNow } from 'date-fns'

interface Props {
  score:      number
  bucket:     ScoreBucket
  updatedAt?: string | null
  size?:      'sm' | 'md' | 'lg'
  /** When true, renders the score number only with no bucket label. */
  numberOnly?: boolean
  className?: string
}

const SIZE_CLASSES: Record<NonNullable<Props['size']>, string> = {
  sm: 'text-[11px] px-2 py-0.5 gap-1.5',
  md: 'text-xs    px-2.5 py-1   gap-2',
  lg: 'text-sm    px-3 py-1.5   gap-2.5',
}

const NUMBER_SIZE: Record<NonNullable<Props['size']>, string> = {
  sm: 'text-[13px] font-semibold tabular-nums',
  md: 'text-base   font-semibold tabular-nums',
  lg: 'text-lg     font-semibold tabular-nums',
}

export function ScoreBadge({
  score, bucket, updatedAt, size = 'md', numberOnly, className,
}: Props) {
  const title = updatedAt
    ? `Score updated ${formatDistanceToNow(new Date(updatedAt))} ago`
    : 'Score not yet computed'

  if (numberOnly) {
    return (
      <span
        title={title}
        className={cn(
          'inline-flex items-center rounded-full border',
          BUCKET_TONE[bucket],
          SIZE_CLASSES[size],
          className,
        )}
      >
        <span className={NUMBER_SIZE[size]}>{score}</span>
      </span>
    )
  }

  return (
    <span
      title={title}
      className={cn(
        'inline-flex items-center rounded-full border',
        BUCKET_TONE[bucket],
        SIZE_CLASSES[size],
        className,
      )}
    >
      <span className={NUMBER_SIZE[size]}>{score}</span>
      <span className="uppercase tracking-wider opacity-80">
        {BUCKET_LABEL[bucket]}
      </span>
    </span>
  )
}
