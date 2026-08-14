/**
 * BookingProgress — redesigned.
 *
 * Single clean stepped rail — no more triple-redundant labels+dots+bar.
 * Completed steps are tappable to navigate back.
 */
import { IconCheck } from '@/customer/components/icons'

const STEPS = ['Service', 'Practitioner', 'Date & time', 'Details']

interface Props {
  current:     number           // 1-based
  onStepClick?: (step: number) => void
}

export function BookingProgress({ current, onStepClick }: Props) {
  return (
    <div className="w-full mb-8">
      <div className="flex items-center">
        {STEPS.map((label, i) => {
          const stepNum   = i + 1
          const isActive  = stepNum === current
          const isDone    = stepNum < current
          const clickable = isDone && !!onStepClick

          return (
            <div key={label} className="flex items-center flex-1 last:flex-none">
              <button
                disabled={!clickable}
                onClick={() => clickable && onStepClick?.(stepNum)}
                className="flex items-center gap-2 group"
              >
                {/* Step circle */}
                <span
                  className="w-7 h-7 rounded-full flex items-center justify-center text-[12px] font-medium transition-colors shrink-0"
                  style={{
                    background: isDone
                      ? 'var(--c-teal)'
                      : isActive
                      ? 'var(--c-teal-ghost)'
                      : 'var(--c-bg-sunken)',
                    color: isDone
                      ? '#FAF8F5'
                      : isActive
                      ? 'var(--c-teal-ink)'
                      : 'var(--c-ink-faint)',
                    border: isActive ? `1.5px solid var(--c-teal)` : 'none',
                  }}
                >
                  {isDone ? <IconCheck size={13} /> : stepNum}
                </span>

                {/* Label — visible on desktop, current-only on mobile */}
                <span
                  className={`text-[13px] font-medium whitespace-nowrap ${
                    isActive ? '' : 'hidden sm:inline'
                  } ${clickable ? 'group-hover:underline underline-offset-4' : ''}`}
                  style={{
                    color: isActive
                      ? 'var(--c-ink)'
                      : isDone
                      ? 'var(--c-teal)'
                      : 'var(--c-ink-faint)',
                  }}
                >
                  {label}
                </span>
              </button>

              {/* Connector */}
              {i < STEPS.length - 1 && (
                <span
                  className="flex-1 h-px mx-3"
                  style={{
                    background: stepNum < current ? 'var(--c-teal)' : 'var(--c-line)',
                  }}
                />
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
