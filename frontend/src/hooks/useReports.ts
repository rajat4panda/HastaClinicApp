// src/hooks/useReports.ts
// P4-09 — TanStack Query hooks for the reports module

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { format } from 'date-fns'
import api from '@/lib/axios'
import type {
  ExportFormat,
  ReportName,
  ScheduledDelivery,
  ScheduledDeliveryCreate,
} from '@/types/reports'

// ── Query keys ────────────────────────────────────────────────────────────────

export const reportKeys = {
  all:       () => ['reports'] as const,
  list:      () => [...reportKeys.all(), 'list'] as const,
  schedules: () => [...reportKeys.all(), 'schedules'] as const,
}

// ── Download a report (triggers browser file download) ───────────────────────

interface DownloadParams {
  reportName: ReportName
  format:     ExportFormat
  dateFrom:   Date
  dateTo:     Date
}

export function useDownloadReport() {
  return useMutation({
    mutationFn: async ({ reportName, format: fmt, dateFrom, dateTo }: DownloadParams) => {
      const params = new URLSearchParams({
        format:    fmt,
        date_from: format(dateFrom, 'yyyy-MM-dd'),
        date_to:   format(dateTo,   'yyyy-MM-dd'),
      })

      const response = await api.post(
        `/reports/${reportName}/export?${params}`,
        {},
        { responseType: 'blob' },
      )

      // Parse filename from Content-Disposition header
      const disposition = response.headers['content-disposition'] ?? ''
      const match       = disposition.match(/filename="?([^"]+)"?/)
      const filename    = match?.[1] ?? `${reportName}_${format(dateFrom, 'yyyy-MM-dd')}.${fmt}`

      // Trigger browser download
      const url  = URL.createObjectURL(new Blob([response.data]))
      const link = document.createElement('a')
      link.href     = url
      link.download = filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)

      return filename
    },
  })
}

// ── Scheduled deliveries ─────────────────────────────────────────────────────

export function useScheduledDeliveries() {
  return useQuery({
    queryKey: reportKeys.schedules(),
    queryFn:  async (): Promise<ScheduledDelivery[]> => {
      const { data } = await api.get('/reports/schedules')
      return data.schedules
    },
  })
}

export function useCreateSchedule() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (payload: ScheduledDeliveryCreate) => {
      const { data } = await api.post('/reports/schedules', payload)
      return data as ScheduledDelivery
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: reportKeys.schedules() }),
  })
}

export function useDeleteSchedule() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (id: string) => {
      await api.delete(`/reports/schedules/${id}`)
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: reportKeys.schedules() }),
  })
}

export function useToggleSchedule() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, is_active }: { id: string; is_active: boolean }) => {
      const { data } = await api.patch(`/reports/schedules/${id}`, { is_active })
      return data as ScheduledDelivery
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: reportKeys.schedules() }),
  })
}
