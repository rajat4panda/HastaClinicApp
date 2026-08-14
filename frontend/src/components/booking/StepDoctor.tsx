// src/components/booking/StepDoctor.tsx — redesigned light theme
import { useEffect, useState } from 'react'
import type { ServiceItem } from './StepService'
import type { BookingDoctor } from '@/lib/bookingApi'
import { bookingApi } from '@/lib/bookingApi'
import { IconCheck } from '@/customer/components/icons'

interface Props {
  service:  ServiceItem
  selected: BookingDoctor | null
  onSelect: (d: BookingDoctor) => void
}

export function StepDoctor({ service, selected, onSelect }: Props) {
  const [doctors, setDoctors] = useState<BookingDoctor[]>([])
  const [loading, setLoading] = useState(true)
  const [error,   setError]   = useState<string | null>(null)

  const branchId = localStorage.getItem('hasta_branch_id') || ''

  useEffect(() => {
    if (!branchId) { setError('No branch configured.'); setLoading(false); return }
    bookingApi.getDoctors(branchId, service.id)
      .then(setDoctors)
      .catch(e => setError(e.response?.data?.detail ?? e.message))
      .finally(() => setLoading(false))
  }, [branchId, service.id])

  if (loading) return <LoadingList />
  if (error)   return (
    <div className="rounded-[12px] p-4 text-[13px]" style={{ background: 'var(--c-rose-ghost)', color: 'var(--c-rose)' }}>
      {error}
    </div>
  )

  return (
    <div className="space-y-5">
      <div>
        <h2
          className="font-display text-[24px] leading-tight"
          style={{ color: 'var(--c-ink)', fontWeight: 500 }}
        >
          Choose your practitioner
        </h2>
        <p className="text-[13.5px] mt-1" style={{ color: 'var(--c-ink-muted)' }}>
          For <span style={{ color: 'var(--c-teal)' }}>{service.name}</span>
        </p>
      </div>

      {doctors.length === 0 ? (
        <p className="text-center py-8 text-[13px]" style={{ color: 'var(--c-ink-muted)' }}>
          No practitioners available for this service right now.
        </p>
      ) : (
        <div className="space-y-2.5">
          {doctors.map(d => {
            const isSelected = selected?.id === d.id
            return (
              <button
                key={d.id}
                onClick={() => onSelect(d)}
                className="w-full text-left rounded-[14px] border p-4 transition-all hover:shadow-md"
                style={{
                  background: 'var(--c-bg-elev)',
                  borderColor: isSelected ? 'var(--c-teal)' : 'var(--c-line)',
                  boxShadow: isSelected ? '0 0 0 3px rgba(10,93,84,0.12)' : 'var(--c-shadow-sm)',
                }}
              >
                <div className="flex items-center gap-3">
                  <Avatar name={d.full_name} />
                  <div className="flex-1 min-w-0">
                    <p
                      className="font-display text-[16px] leading-snug"
                      style={{ color: 'var(--c-ink)', fontWeight: 500 }}
                    >
                      Dr. {d.full_name}
                    </p>
                    {d.specialization && (
                      <p className="text-[12.5px] mt-0.5" style={{ color: 'var(--c-ink-muted)' }}>
                        {d.specialization}
                      </p>
                    )}
                  </div>
                  {isSelected && (
                    <span
                      className="w-6 h-6 rounded-full flex items-center justify-center shrink-0"
                      style={{ background: 'var(--c-teal)', color: '#FAF8F5' }}
                    >
                      <IconCheck size={13} />
                    </span>
                  )}
                </div>
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}

function Avatar({ name }: { name: string }) {
  const initials = name.split(' ').slice(0, 2).map(w => w[0]).join('').toUpperCase()
  return (
    <div
      className="w-11 h-11 rounded-full flex items-center justify-center shrink-0 text-[14px] font-medium"
      style={{ background: 'var(--c-teal-ghost)', color: 'var(--c-teal-ink)' }}
    >
      {initials}
    </div>
  )
}

function LoadingList() {
  return (
    <div className="space-y-2.5">
      {Array.from({ length: 3 }).map((_, i) => (
        <div
          key={i}
          className="h-16 rounded-[14px] animate-pulse border"
          style={{ background: 'var(--c-bg-elev)', borderColor: 'var(--c-line)' }}
        />
      ))}
    </div>
  )
}
