// src/tests/reports/ReportsPage.test.tsx
// P4-09 — Frontend tests for the Reports page
// Run: npm run test -- --coverage

import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

// Mock the hooks
vi.mock('@/hooks/useReports', () => ({
  useDownloadReport: () => ({
    mutateAsync: vi.fn().mockResolvedValue('dsr_2025-01-01_2025-01-31.pdf'),
    isPending: false,
    isError: false,
    error: null,
  }),
  useScheduledDeliveries: () => ({ data: [] }),
  useCreateSchedule: () => ({ mutateAsync: vi.fn().mockResolvedValue({}) }),
  useDeleteSchedule: () => ({ mutate: vi.fn() }),
  useToggleSchedule: () => ({ mutate: vi.fn() }),
  reportKeys: { all: () => ['reports'], schedules: () => ['reports', 'schedules'] },
}))

import ReportsPage from '@/pages/ReportsPage'

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>
}

describe('ReportsPage', () => {

  it('renders the rail with all 7 reports', () => {
    render(<ReportsPage />, { wrapper })
    expect(screen.getByText('Daily Sales Report')).toBeTruthy()
    expect(screen.getByText('GST Summary')).toBeTruthy()
    expect(screen.getByText('AR Ageing')).toBeTruthy()
    expect(screen.getByText('Tender Reconciliation')).toBeTruthy()
    expect(screen.getByText('GP by Service')).toBeTruthy()
    expect(screen.getByText('Inventory Valuation')).toBeTruthy()
    expect(screen.getByText('Expiring Stock')).toBeTruthy()
  })

  it('defaults to Daily Sales Report selected', () => {
    render(<ReportsPage />, { wrapper })
    const heading = screen.getAllByText('Daily Sales Report')
    // One in rail (button), one as page title (h1)
    expect(heading.length).toBeGreaterThanOrEqual(2)
  })

  it('shows date range for finance reports', () => {
    render(<ReportsPage />, { wrapper })
    expect(screen.getByText('Date range')).toBeTruthy()
    expect(screen.getByText('Today')).toBeTruthy()
    expect(screen.getByText('This month')).toBeTruthy()
  })

  it('hides date range for inventory reports', () => {
    render(<ReportsPage />, { wrapper })
    fireEvent.click(screen.getByText('Inventory Valuation'))
    expect(screen.queryByText('Date range')).toBeNull()
  })

  it('switches active report on rail click', () => {
    render(<ReportsPage />, { wrapper })
    fireEvent.click(screen.getByText('AR Ageing'))
    // h1 should now show AR Ageing
    const h1 = document.querySelector('h1')
    expect(h1?.textContent).toBe('AR Ageing')
  })

  it('renders format picker buttons', () => {
    render(<ReportsPage />, { wrapper })
    expect(screen.getByText('PDF')).toBeTruthy()
  })

  it('shows download button', () => {
    render(<ReportsPage />, { wrapper })
    expect(screen.getByText(/Download/)).toBeTruthy()
  })

  it('shows schedule delivery button', () => {
    render(<ReportsPage />, { wrapper })
    expect(screen.getByText('Schedule delivery')).toBeTruthy()
  })

  it('opens schedule drawer on button click', async () => {
    render(<ReportsPage />, { wrapper })
    fireEvent.click(screen.getByText('Schedule delivery'))
    await waitFor(() => {
      expect(screen.getByText('Schedule delivery', { selector: '[data-testid]' } as any)
        || screen.getAllByText('Schedule delivery').length > 1
      ).toBeTruthy()
    })
  })

  it('applies preset and updates active class', () => {
    render(<ReportsPage />, { wrapper })
    const todayBtn = screen.getByText('Today')
    fireEvent.click(todayBtn)
    expect(todayBtn.className).toContain('active')
  })

  it('clears preset label on manual date change', () => {
    render(<ReportsPage />, { wrapper })
    const fromInput = screen.getByDisplayValue(/\d{4}-\d{2}-\d{2}/) as HTMLInputElement
    fireEvent.change(fromInput, { target: { value: '2025-01-05' } })
    // active preset should be cleared — none of the preset buttons should be active
    const activePresets = document.querySelectorAll('.rp-preset.active')
    expect(activePresets.length).toBe(0)
  })

})

describe('GST Summary report', () => {
  it('shows XLSX as first format option', () => {
    render(<ReportsPage />, { wrapper })
    fireEvent.click(screen.getByText('GST Summary'))
    // XLSX should now be the first visible format button
    const formatBtns = document.querySelectorAll('.rp-format-btn')
    expect(formatBtns[0].textContent).toContain('XLSX')
  })
})
