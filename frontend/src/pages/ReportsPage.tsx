/**
 * HASTA — Reports · Editorial Wellness
 *
 * Two-pane layout — keeps the left rail catalogue pattern from the
 * original design (which was thoughtful) but redresses it entirely
 * in Editorial Wellness tokens.
 *
 *   ┌──────────┬────────────────────────────────────────────────┐
 *   │ Rail     │ Main panel                                     │
 *   │ Finance  │   Header (Fraunces category + title + desc)   │
 *   │ ─ DSR    │   Date range (presets + from/to)               │
 *   │ ─ GST    │   Export format cards                          │
 *   │ ─ AR     │   Actions (Download + Schedule)                │
 *   │ ─ Tender │   Feedback (success / error)                   │
 *   │ ─ GP     │   Active schedules (inline list)               │
 *   │ Inventory│                                                 │
 *   │ ─ Stock  │                                                 │
 *   │ ─ Expiry │                                                 │
 *   └──────────┴────────────────────────────────────────────────┘
 *
 * Hooks preserved verbatim:
 *   useDownloadReport()
 *   useScheduledDeliveries()
 *   useCreateSchedule / useDeleteSchedule / useToggleSchedule
 *
 * REPORT_CATALOGUE and all report types imported unchanged from
 * @/types/reports.
 */
import { useState, useCallback } from 'react'
import { addDays, format, startOfMonth, endOfMonth, subMonths } from 'date-fns'
import {
  FileText, FileSpreadsheet, FileDown, Download, CalendarDays,
  Loader2, CheckCircle2, AlertTriangle, BellRing, ArrowRight,
  Coins, Archive, Settings2, Package2, CalendarCog, Users,
} from 'lucide-react'
import { useDownloadReport, useScheduledDeliveries } from '@/hooks/useReports'
import { ReportScheduleDrawer } from '@/components/reports/ReportScheduleDrawer'
import { REPORT_CATALOGUE } from '@/types/reports'
import type { ExportFormat, ReportMeta, ReportName } from '@/types/reports'

// ── Date range presets ────────────────────────────────────────────────────────

const TODAY = new Date()
const PRESETS = [
  { label: 'Today',       from: TODAY,                             to: TODAY },
  { label: 'Yesterday',   from: addDays(TODAY, -1),                to: addDays(TODAY, -1) },
  { label: 'Last 7 days', from: addDays(TODAY, -6),                to: TODAY },
  { label: 'This month',  from: startOfMonth(TODAY),               to: TODAY },
  { label: 'Last month',  from: startOfMonth(subMonths(TODAY, 1)), to: endOfMonth(subMonths(TODAY, 1)) },
]

// ── Format metadata ──────────────────────────────────────────────────────────

const FORMAT_META: Record<ExportFormat, {
  label: string
  description: string
  icon: React.ReactNode
}> = {
  pdf:  { label: 'PDF',  description: 'Print-ready, formatted layout',        icon: <FileText size={13} /> },
  xlsx: { label: 'XLSX', description: 'Excel — pivot tables, GSTR-1 ready',   icon: <FileSpreadsheet size={13} /> },
  csv:  { label: 'CSV',  description: 'Raw data — import anywhere',           icon: <FileDown size={13} /> },
}

// ── Category metadata ────────────────────────────────────────────────────────

function categoryMeta(category: 'finance' | 'inventory' | 'clinical' | 'crm') {
  switch (category) {
    case 'finance':
      return { label: 'Finance',   icon: <Coins size={11} />,   tint: { bg: 'var(--mon-100)',    text: 'var(--mon-800)' } }
    case 'inventory':
      return { label: 'Inventory', icon: <Archive size={11} />, tint: { bg: 'var(--gold-100)',   text: 'var(--gold-800)' } }
    case 'clinical':
      return { label: 'Clinical',  icon: <Package2 size={11} />, tint: { bg: 'var(--kumkum-50)',  text: 'var(--kumkum-700)' } }
    case 'crm':  // S17-B
      return { label: 'CRM',       icon: <Users size={11} />,   tint: { bg: 'var(--kumkum-50)',  text: 'var(--kumkum-700)' } }
  }
}

// ═══════════════════════════════════════════════════════════════════════════
//  Page
// ═══════════════════════════════════════════════════════════════════════════

export default function ReportsPage() {
  const [selected,       setSelected]       = useState<ReportMeta>(REPORT_CATALOGUE[0])
  const [dateFrom,       setDateFrom]       = useState<Date>(startOfMonth(TODAY))
  const [dateTo,         setDateTo]         = useState<Date>(TODAY)
  const [exportFormat,   setExportFormat]   = useState<ExportFormat>(REPORT_CATALOGUE[0].formats[0])
  const [activePreset,   setActivePreset]   = useState<string>('This month')
  const [scheduleOpen,   setScheduleOpen]   = useState(false)
  const [downloadedFile, setDownloadedFile] = useState<string | null>(null)

  const download  = useDownloadReport()
  const schedules = useScheduledDeliveries()

  const selectReport = useCallback((report: ReportMeta) => {
    setSelected(report)
    setExportFormat(report.formats[0])
    setDownloadedFile(null)
  }, [])

  const applyPreset = (preset: typeof PRESETS[0]) => {
    setDateFrom(preset.from)
    setDateTo(preset.to)
    setActivePreset(preset.label)
  }

  const handleDownload = async () => {
    setDownloadedFile(null)
    const filename = await download.mutateAsync({
      reportName: selected.name,
      format:     exportFormat,
      dateFrom,
      dateTo,
    })
    setDownloadedFile(filename)
  }

  const financeReports   = REPORT_CATALOGUE.filter(r => r.category === 'finance')
  const inventoryReports = REPORT_CATALOGUE.filter(r => r.category === 'inventory')
  const crmReports       = REPORT_CATALOGUE.filter(r => r.category === 'crm')        // S17-B

  const selectedCategoryMeta = categoryMeta(selected.category)

  // Scheduled deliveries for the currently-selected report
  const activeSchedules = (schedules.data ?? []).filter(s => s.report_name === selected.name)

  return (
    <div className="page-fade min-h-full" style={{ background: 'var(--linen-50)' }}>
      <div className="flex min-h-full">
        {/* ═══════════════════════════════════════════════════════════════════
         *  Rail — report catalogue
         * ═══════════════════════════════════════════════════════════════════ */}
        <aside
          className="w-[260px] shrink-0 py-6 hidden lg:block"
          style={{
            background: '#F1EDE4',
            borderRight: '1px solid var(--linen-300)',
          }}
        >
          <div className="px-5 mb-4">
            <p
              style={{
                fontSize: '9.5px',
                fontWeight: 600,
                letterSpacing: '0.16em',
                textTransform: 'uppercase',
                color: 'var(--ink-400)',
                fontFamily: 'var(--font-mono)',
              }}
            >
              Report catalogue
            </p>
          </div>

          <RailSection label="Finance" reports={financeReports} selected={selected} onSelect={selectReport} />
          <RailSection label="Inventory" reports={inventoryReports} selected={selected} onSelect={selectReport} />
          <RailSection label="CRM" reports={crmReports} selected={selected} onSelect={selectReport} />{/* S17-B */}

          {schedules.data && schedules.data.length > 0 && (
            <div className="mt-6 mx-4 px-3 py-3 rounded-xl"
              style={{
                background: 'var(--gold-100)',
                border: '1px solid var(--gold-300)',
              }}
            >
              <div className="flex items-center gap-1.5 mb-1">
                <BellRing size={11} style={{ color: 'var(--gold-700)' }} />
                <span
                  style={{
                    fontSize: '10px',
                    fontWeight: 600,
                    letterSpacing: '0.14em',
                    textTransform: 'uppercase',
                    color: 'var(--gold-800)',
                  }}
                >
                  {schedules.data.length} active schedule{schedules.data.length !== 1 ? 's' : ''}
                </span>
              </div>
              <p
                style={{
                  fontSize: '11px',
                  color: 'var(--gold-800)',
                  letterSpacing: '-0.005em',
                  lineHeight: 1.45,
                }}
              >
                Auto-delivered reports sending on their next run.
              </p>
            </div>
          )}
        </aside>

        {/* ═══════════════════════════════════════════════════════════════════
         *  Main panel
         * ═══════════════════════════════════════════════════════════════════ */}
        <main className="flex-1 min-w-0 px-6 lg:px-10 py-6 lg:py-10">
          <div className="max-w-[720px]">
            {/* Mobile rail replacement */}
            <div className="lg:hidden mb-4">
              <label
                className="block mb-1.5"
                style={{
                  fontSize: '10px',
                  fontWeight: 600,
                  letterSpacing: '0.14em',
                  textTransform: 'uppercase',
                  color: 'var(--ink-400)',
                }}
              >
                Report
              </label>
              <select
                value={selected.name}
                onChange={(e) => {
                  const r = REPORT_CATALOGUE.find(x => x.name === (e.target.value as ReportName))
                  if (r) selectReport(r)
                }}
                className="w-full rounded-lg px-3 py-2 text-[13px] cursor-pointer"
                style={{
                  background: 'white',
                  border: '1px solid var(--linen-300)',
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.005em',
                }}
                onFocus={focusRing}
                onBlur={blurRing}
              >
                <optgroup label="Finance">
                  {financeReports.map(r => <option key={r.name} value={r.name}>{r.title}</option>)}
                </optgroup>
                <optgroup label="Inventory">
                  {inventoryReports.map(r => <option key={r.name} value={r.name}>{r.title}</option>)}
                </optgroup>
                <optgroup label="CRM">{/* S17-B */}
                  {crmReports.map(r => <option key={r.name} value={r.name}>{r.title}</option>)}
                </optgroup>
              </select>
            </div>

            {/* Header */}
            <div className="mb-8">
              <div className="flex items-center gap-2 mb-3">
                <span
                  className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full"
                  style={{
                    background: selectedCategoryMeta.tint.bg,
                    color: selectedCategoryMeta.tint.text,
                    fontSize: '10px',
                    fontWeight: 600,
                    letterSpacing: '0.14em',
                    textTransform: 'uppercase',
                  }}
                >
                  {selectedCategoryMeta.icon}
                  {selectedCategoryMeta.label}
                </span>
              </div>
              <h1
                style={{
                  fontFamily: 'var(--font-display)',
                  fontSize: '32px',
                  fontWeight: 400,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.02em',
                  lineHeight: 1.1,
                  marginBottom: 8,
                }}
              >
                {selected.title}
              </h1>
              <p
                style={{
                  fontSize: '14.5px',
                  color: 'var(--ink-600)',
                  lineHeight: 1.55,
                  letterSpacing: '-0.005em',
                  maxWidth: 560,
                }}
              >
                {selected.description}
              </p>
            </div>

            {/* ── Date range section ───────────────────────────────────── */}
            {selected.requiresDateRange && (
              <section className="mb-7">
                <SectionLabel>Date range</SectionLabel>

                {/* Presets */}
                <div className="mt-3 mb-4 flex flex-wrap gap-1.5">
                  {PRESETS.map(p => {
                    const active = activePreset === p.label
                    return (
                      <button
                        key={p.label}
                        onClick={() => applyPreset(p)}
                        className="inline-flex items-center rounded-full px-3 py-1 text-[11.5px] transition-all duration-decisive"
                        style={{
                          background: active ? 'var(--ink-900)' : 'white',
                          color:      active ? 'var(--linen-50)' : 'var(--ink-600)',
                          border: `1px solid ${active ? 'var(--ink-900)' : 'var(--linen-300)'}`,
                          fontWeight: active ? 500 : 450,
                          letterSpacing: '-0.005em',
                        }}
                        onMouseEnter={(e) => {
                          if (!active) e.currentTarget.style.background = 'var(--linen-100)'
                        }}
                        onMouseLeave={(e) => {
                          if (!active) e.currentTarget.style.background = 'white'
                        }}
                      >
                        {p.label}
                      </button>
                    )
                  })}
                </div>

                {/* Date inputs */}
                <div className="grid grid-cols-2 gap-3">
                  <DateField
                    label="From"
                    value={format(dateFrom, 'yyyy-MM-dd')}
                    max={format(dateTo, 'yyyy-MM-dd')}
                    onChange={(v) => {
                      setDateFrom(new Date(v))
                      setActivePreset('')
                    }}
                  />
                  <DateField
                    label="To"
                    value={format(dateTo, 'yyyy-MM-dd')}
                    min={format(dateFrom, 'yyyy-MM-dd')}
                    max={format(TODAY, 'yyyy-MM-dd')}
                    onChange={(v) => {
                      setDateTo(new Date(v))
                      setActivePreset('')
                    }}
                  />
                </div>
              </section>
            )}

            {/* ── Format picker ───────────────────────────────────────── */}
            <section className="mb-7">
              <SectionLabel>Export format</SectionLabel>

              <div className="mt-3 grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                {selected.formats.map(f => {
                  const meta   = FORMAT_META[f]
                  const active = exportFormat === f
                  return (
                    <button
                      key={f}
                      onClick={() => setExportFormat(f)}
                      className="text-left rounded-xl p-3.5 transition-all duration-considered ease-considered"
                      style={{
                        background: active ? 'var(--ink-900)' : 'white',
                        color:      active ? 'var(--linen-50)' : 'var(--ink-900)',
                        border: `1px solid ${active ? 'var(--ink-900)' : 'var(--linen-300)'}`,
                        boxShadow: active ? 'var(--shadow-sm)' : 'var(--shadow-xs)',
                      }}
                      onMouseEnter={(e) => {
                        if (!active) e.currentTarget.style.borderColor = 'var(--ink-500)'
                      }}
                      onMouseLeave={(e) => {
                        if (!active) e.currentTarget.style.borderColor = 'var(--linen-300)'
                      }}
                    >
                      <div className="flex items-center gap-2 mb-1.5">
                        <span
                          className="shrink-0 w-7 h-7 rounded-full flex items-center justify-center"
                          style={{
                            background: active ? 'var(--gold-400)' : 'var(--linen-100)',
                            color:      active ? 'var(--ink-900)'  : 'var(--ink-700)',
                          }}
                        >
                          {meta.icon}
                        </span>
                        <span
                          style={{
                            fontFamily: 'var(--font-mono)',
                            fontSize: '13px',
                            fontWeight: 600,
                            letterSpacing: '0.04em',
                          }}
                        >
                          {meta.label}
                        </span>
                      </div>
                      <p
                        style={{
                          fontSize: '11px',
                          color: active ? 'rgba(247,241,232,0.75)' : 'var(--ink-500)',
                          lineHeight: 1.45,
                          letterSpacing: '-0.005em',
                        }}
                      >
                        {meta.description}
                      </p>
                    </button>
                  )
                })}
              </div>
            </section>

            {/* ── Actions ──────────────────────────────────────────────── */}
            <div className="flex items-center gap-2.5 flex-wrap mb-1">
              <button
                onClick={handleDownload}
                disabled={download.isPending}
                className="inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50"
                style={{
                  background: 'var(--mon-800)',
                  color: 'var(--linen-50)',
                  boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
                  letterSpacing: '-0.005em',
                }}
              >
                {download.isPending ? (
                  <><Loader2 size={13} className="animate-spin" /> Generating…</>
                ) : (
                  <><Download size={13} /> Download {exportFormat.toUpperCase()}</>
                )}
              </button>
              <button
                onClick={() => setScheduleOpen(true)}
                className="inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-[13px] transition-colors duration-decisive"
                style={{
                  background: 'white',
                  border: '1px solid var(--linen-300)',
                  color: 'var(--ink-700)',
                  fontWeight: 500,
                  letterSpacing: '-0.005em',
                }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
              >
                <CalendarCog size={13} />
                Schedule delivery
                {activeSchedules.length > 0 && (
                  <span
                    className="inline-flex items-center justify-center w-[18px] h-[18px] rounded-full"
                    style={{
                      background: 'var(--gold-400)',
                      color: 'var(--ink-900)',
                      fontSize: '10px',
                      fontWeight: 600,
                    }}
                  >
                    {activeSchedules.length}
                  </span>
                )}
              </button>
            </div>

            {/* Success */}
            {downloadedFile && !download.isPending && (
              <div
                className="rp-fade-in mt-4 rounded-lg px-4 py-3 flex items-center gap-2.5"
                style={{
                  background: 'var(--mon-50)',
                  border: '1px solid var(--mon-200)',
                }}
              >
                <CheckCircle2 size={14} style={{ color: 'var(--mon-700)' }} />
                <span style={{ fontSize: '12.5px', color: 'var(--mon-800)', letterSpacing: '-0.005em' }}>
                  <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 500, letterSpacing: '0.02em' }}>
                    {downloadedFile}
                  </span>{' '}
                  saved to Downloads
                </span>
              </div>
            )}

            {/* Error */}
            {download.isError && (
              <div
                className="mt-4 rounded-lg px-4 py-3 flex items-center gap-2.5"
                style={{
                  background: 'var(--kumkum-50)',
                  border: '1px solid var(--kumkum-200)',
                }}
              >
                <AlertTriangle size={14} style={{ color: 'var(--kumkum-600)' }} />
                <span style={{ fontSize: '12.5px', color: 'var(--kumkum-700)', letterSpacing: '-0.005em' }}>
                  Download failed — {(download.error as Error)?.message ?? 'please try again'}
                </span>
              </div>
            )}

            {/* ── Active schedules for this report ──────────────────────── */}
            {activeSchedules.length > 0 && (
              <div
                className="mt-8 pt-6"
                style={{ borderTop: '1px solid var(--linen-300)' }}
              >
                <SectionLabel>Active schedules for this report</SectionLabel>
                <div className="mt-3 space-y-2">
                  {activeSchedules.map(s => (
                    <div
                      key={s.id}
                      className="rounded-xl p-3 flex items-center gap-3"
                      style={{
                        background: 'white',
                        border: '1px solid var(--linen-300)',
                      }}
                    >
                      <span
                        className="shrink-0 w-8 h-8 rounded-full flex items-center justify-center"
                        style={{
                          background: s.is_active ? 'var(--mon-100)' : 'var(--linen-200)',
                          color:      s.is_active ? 'var(--mon-700)' : 'var(--ink-500)',
                        }}
                      >
                        <BellRing size={13} />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p
                          style={{
                            fontSize: '12.5px',
                            fontWeight: 500,
                            color: 'var(--ink-900)',
                            letterSpacing: '-0.005em',
                          }}
                        >
                          <span style={{ textTransform: 'capitalize' }}>{s.frequency}</span>
                          <span style={{ color: 'var(--ink-400)' }}> · </span>
                          <span style={{ fontFamily: 'var(--font-mono)', letterSpacing: '0.02em' }}>
                            {s.send_time} IST
                          </span>
                          <span style={{ color: 'var(--ink-400)' }}> · </span>
                          <span
                            style={{
                              fontFamily: 'var(--font-mono)',
                              fontSize: '10.5px',
                              fontWeight: 600,
                              color: 'var(--gold-800)',
                              background: 'var(--gold-100)',
                              padding: '1px 6px',
                              borderRadius: 999,
                              letterSpacing: '0.04em',
                            }}
                          >
                            {s.format.toUpperCase()}
                          </span>
                        </p>
                        <p
                          className="truncate mt-0.5"
                          style={{ fontSize: '11px', color: 'var(--ink-500)' }}
                        >
                          {s.recipients.join(', ')}
                        </p>
                      </div>
                      <button
                        onClick={() => setScheduleOpen(true)}
                        className="shrink-0 inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] transition-colors duration-decisive"
                        style={{
                          background: 'transparent',
                          color: 'var(--ink-600)',
                          fontWeight: 500,
                          letterSpacing: '-0.005em',
                        }}
                        onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
                        onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
                      >
                        Manage
                        <ArrowRight size={10} />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </main>
      </div>

      {/* Schedule drawer */}
      <ReportScheduleDrawer
        report={selected}
        open={scheduleOpen}
        onClose={() => setScheduleOpen(false)}
      />

      <style>{`
        @keyframes rp-fadein { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: none; } }
        .rp-fade-in { animation: rp-fadein 0.24s ease; }
      `}</style>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Rail section
// ═══════════════════════════════════════════════════════════════════════════

function RailSection({
  label, reports, selected, onSelect,
}: {
  label: string
  reports: ReportMeta[]
  selected: ReportMeta
  onSelect: (r: ReportMeta) => void
}) {
  return (
    <div className="mb-6">
      <p
        className="px-5 mb-1.5"
        style={{
          fontSize: '10px',
          fontWeight: 600,
          letterSpacing: '0.18em',
          textTransform: 'uppercase',
          color: 'var(--gold-700)',
          fontFamily: 'var(--font-mono)',
        }}
      >
        {label}
      </p>
      <div className="space-y-0.5">
        {reports.map(r => {
          const active = selected.name === r.name
          // Descriptions use em-dash to separate hook from detail; we rail-label the hook
          const shortDesc = r.description.split('—')[0].trim()

          return (
            <button
              key={r.name}
              onClick={() => onSelect(r)}
              className="w-full text-left px-5 py-2 transition-colors duration-decisive"
              style={{
                background: active ? 'var(--linen-50)' : 'transparent',
                borderLeft: `3px solid ${active ? 'var(--gold-400)' : 'transparent'}`,
                marginLeft: active ? 0 : 3,
                paddingLeft: active ? 20 : 20,
              }}
              onMouseEnter={(e) => {
                if (!active) e.currentTarget.style.background = '#EDE6D7'
              }}
              onMouseLeave={(e) => {
                if (!active) e.currentTarget.style.background = 'transparent'
              }}
            >
              <span
                className="block"
                style={{
                  fontSize: '13px',
                  fontWeight: active ? 500 : 450,
                  color: active ? 'var(--ink-900)' : 'var(--ink-700)',
                  letterSpacing: '-0.005em',
                  lineHeight: 1.3,
                }}
              >
                {r.title}
              </span>
              <span
                className="block mt-0.5"
                style={{
                  fontSize: '10.5px',
                  color: active ? 'var(--ink-600)' : 'var(--ink-500)',
                  lineHeight: 1.4,
                  letterSpacing: '-0.005em',
                }}
              >
                {shortDesc}
              </span>
            </button>
          )
        })}
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Primitives
// ═══════════════════════════════════════════════════════════════════════════

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p
      style={{
        fontSize: '10.5px',
        fontWeight: 600,
        letterSpacing: '0.14em',
        color: 'var(--ink-500)',
        textTransform: 'uppercase',
      }}
    >
      {children}
    </p>
  )
}

function DateField({
  label, value, min, max, onChange,
}: {
  label: string
  value: string
  min?: string
  max?: string
  onChange: (v: string) => void
}) {
  return (
    <div>
      <label
        className="block mb-1.5"
        style={{
          fontSize: '10.5px',
          fontWeight: 600,
          letterSpacing: '0.12em',
          color: 'var(--ink-500)',
          textTransform: 'uppercase',
        }}
      >
        {label}
      </label>
      <div className="relative">
        <CalendarDays
          size={12}
          className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
          style={{ color: 'var(--ink-400)' }}
        />
        <input
          type="date"
          value={value}
          min={min}
          max={max}
          onChange={(e) => onChange(e.target.value)}
          className="w-full rounded-lg pl-8 pr-3 py-2 text-[13px] transition-shadow duration-considered"
          style={{
            background: 'white',
            border: '1px solid var(--linen-300)',
            color: 'var(--ink-900)',
            fontFamily: 'var(--font-mono)',
            letterSpacing: '0.02em',
          }}
          onFocus={focusRing}
          onBlur={blurRing}
        />
      </div>
    </div>
  )
}

function focusRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--mon-500)'
  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
}

function blurRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--linen-300)'
  e.currentTarget.style.boxShadow = 'none'
}
