/**
 * CustomerInvoicesPagePhase2A — Crest enterprise edition.
 *
 * Shows invoices with expandable detail: line items, tax breakdown, balance
 * progress, and PDF download.
 *
 * Data layer unchanged byte-for-byte:
 *   - Same /invoices list endpoint with page + page_size
 *   - Same /invoices/:id detail endpoint, lazy-fetched on expand
 *   - Same refresh-token retry on 401
 *   - Same React Query staleTime tuning (60s list, 120s detail)
 *
 * Visual layer rebuilt: Inter throughout, Crest blue accents, mono invoice
 * numbers, slate hairlines.
 */

import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Receipt, ChevronDown, Download, AlertCircle,
} from 'lucide-react'

import { Button, EmptyState } from '@/customer/components/ui'
import { useStrings } from '@/lib/strings'
import { customerStorage } from '@/customer/lib/customerStorage'

/* ─── Constants + API helpers (unchanged) ────────────────────────────────── */
const BASE = '/api/v1/customer'

function buildHeaders(token: string | null): HeadersInit {
  return { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }
}
async function tryRefresh(): Promise<string | null> {
  const rt = customerStorage.loadRefreshToken()
  if (!rt) return null
  try {
    const r = await fetch(`${BASE}/auth/refresh`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: rt }),
    })
    if (!r.ok) return null
    const d = await r.json()
    customerStorage.saveTokens(d.access_token, d.refresh_token)
    return d.access_token as string
  } catch { return null }
}
async function apiFetch<T>(path: string): Promise<T> {
  let token = customerStorage.loadAccessToken()
  let res = await fetch(`${BASE}${path}`, { headers: buildHeaders(token) })
  if (res.status === 401) {
    const nt = await tryRefresh()
    if (nt) res = await fetch(`${BASE}${path}`, { headers: buildHeaders(nt) })
    else {
      customerStorage.clear()
      window.location.href = '/customer/login'
      throw new Error('Session expired')
    }
  }
  if (!res.ok) {
    const d = await res.json().catch(() => ({}))
    throw new Error(d?.detail ?? `HTTP ${res.status}`)
  }
  return res.json() as Promise<T>
}

/* ─── Types (unchanged) ──────────────────────────────────────────────────── */
interface InvoiceLineItem {
  id: string; description: string; quantity: number
  unit_price: number; amount: number; item_type: string
}
interface InvoiceSummary {
  id: string; invoice_number: string; invoice_date: string
  due_date: string | null
  total_amount: number; amount_paid: number; balance_due: number
  status: string; pdf_url: string | null
}
interface InvoiceDetail extends InvoiceSummary {
  subtotal: number; discount_amount: number
  cgst_amount: number; sgst_amount: number; igst_amount: number
  total_tax: number; notes: string | null; items: InvoiceLineItem[]
}
interface InvoiceListResponse {
  items: InvoiceSummary[]; total: number; page: number
  page_size: number; pages: number
}

const fetchInvoices      = (page: number) => apiFetch<InvoiceListResponse>(`/invoices?page=${page}&page_size=10`)
const fetchInvoiceDetail = (id: string)   => apiFetch<InvoiceDetail>(`/invoices/${id}`)

/* ─── Formatters ─────────────────────────────────────────────────────────── */
const fmt = (n: number) =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(n)
const fmtDate = (d: string) =>
  new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })

/* ─── Status mapping ─────────────────────────────────────────────────────── */
type StatusTone = 'success' | 'caution' | 'info' | 'neutral'

function statusConfig(status: string, t: (k: string) => string): {
  label: string
  tone:  StatusTone
  bg:    string
  fg:    string
} {
  switch (status) {
    case 'PAID':
      return {
        label: t('customer.billing.statusPaid'),
        tone:  'success',
        bg:    'var(--color-primary-lt)',
        fg:    'var(--color-primary-dk)',
      }
    case 'PARTIALLY_PAID':
      return {
        label: t('customer.billing.statusPartial'),
        tone:  'caution',
        bg:    'var(--color-amber-lt)',
        fg:    'var(--color-amber)',
      }
    case 'SENT':
      return {
        label: t('customer.billing.statusDue'),
        tone:  'info',
        bg:    'var(--linen-100)',
        fg:    'var(--ink-700)',
      }
    case 'CANCELLED':
      return {
        label: t('customer.billing.statusCancelled'),
        tone:  'neutral',
        bg:    'var(--linen-100)',
        fg:    'var(--ink-500)',
      }
    case 'DRAFT':
    default:
      return {
        label: status === 'DRAFT' ? t('customer.billing.statusDraft') : status,
        tone:  'neutral',
        bg:    'var(--linen-100)',
        fg:    'var(--ink-500)',
      }
  }
}

/* ─── Summary stat ───────────────────────────────────────────────────────── */
function SummaryStat({
  label, value, tone = 'neutral',
}: {
  label: string
  value: string
  tone?: 'neutral' | 'caution'
}) {
  return (
    <div>
      <div
        style={{
          fontSize:      10.5,
          fontWeight:    500,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
          color:         'var(--ink-400)',
          marginBottom:  4,
        }}
      >
        {label}
      </div>
      <div
        style={{
          fontFamily:    'var(--font-sans)',
          fontSize:      20,
          lineHeight:    1,
          fontWeight:    600,
          letterSpacing: '-0.015em',
          color:         tone === 'caution' ? 'var(--color-amber)' : 'var(--ink-900)',
        }}
      >
        {value}
      </div>
    </div>
  )
}

/* ─── Tax row ────────────────────────────────────────────────────────────── */
function TaxRow({
  label, value, tone = 'neutral', bold,
}: {
  label: string
  value: string
  tone?: 'neutral' | 'discount' | 'paid' | 'due'
  bold?: boolean
}) {
  const color = {
    neutral:  'var(--ink-700)',
    discount: 'var(--mon-700)',
    paid:     'var(--mon-700)',
    due:      'var(--color-amber)',
  }[tone]

  return (
    <div
      style={{
        display:        'flex',
        justifyContent: 'space-between',
        alignItems:     'baseline',
        fontSize:       13,
        color,
        fontWeight:     bold ? 600 : 400,
      }}
    >
      <span>{label}</span>
      <span style={{ fontFamily: 'var(--font-mono)' }}>{value}</span>
    </div>
  )
}

/* ─── Progress bar ───────────────────────────────────────────────────────── */
function ProgressBar({ pct }: { pct: number }) {
  return (
    <div
      style={{
        height:       6,
        borderRadius: 'var(--radius-full)',
        background:   'var(--linen-100)',
        overflow:     'hidden',
      }}
    >
      <div
        style={{
          height:     '100%',
          width:      `${pct}%`,
          background: 'var(--mon-700)',
          transition: 'width var(--transition-fast)',
        }}
      />
    </div>
  )
}

/* ─── Invoice card ───────────────────────────────────────────────────────── */
function InvoiceCard({
  summary, isExpanded, onToggle, labels,
}: {
  summary: InvoiceSummary
  isExpanded: boolean
  onToggle: () => void
  labels: {
    view: string; hide: string; due: string
    paid: string; balance: string
    services: string; lineQtyPrice: (qty: number, price: string) => string
    taxSubtotal: string; taxDiscount: string
    taxCgst: string; taxSgst: string; taxIgst: string
    taxTotal: string; taxAmountPaid: string; taxBalanceDue: string
    downloadPdf: string
    statusLabel: string
    statusBg: string; statusFg: string
  }
}) {
  const { data: detail, isLoading } = useQuery({
    queryKey: ['customer-invoice-detail', summary.id],
    queryFn:  () => fetchInvoiceDetail(summary.id),
    enabled:  isExpanded,
    staleTime: 120_000,
  })

  const progressPct = summary.total_amount > 0
    ? Math.min(100, (summary.amount_paid / summary.total_amount) * 100)
    : 0

  return (
    <div
      style={{
        background:   '#fff',
        border:       '1px solid var(--color-border)',
        borderRadius: 'var(--radius-lg)',
        overflow:     'hidden',
        boxShadow:    'var(--shadow-card)',
        fontFamily:   'var(--font-sans)',
      }}
    >
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={isExpanded}
        style={{
          width:      '100%',
          textAlign:  'left',
          padding:    18,
          background: 'transparent',
          border:     'none',
          cursor:     'pointer',
          fontFamily: 'inherit',
        }}
      >
        {/* Top row */}
        <div
          style={{
            display:        'flex',
            alignItems:     'flex-start',
            justifyContent: 'space-between',
            gap:            16,
          }}
        >
          <div style={{ minWidth: 0, flex: 1 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6, flexWrap: 'wrap' }}>
              <span
                style={{
                  fontFamily:    'var(--font-mono)',
                  fontSize:      13,
                  fontWeight:    600,
                  color:         'var(--ink-900)',
                  letterSpacing: '0.02em',
                }}
              >
                {summary.invoice_number}
              </span>
              <span
                style={{
                  fontSize:      10.5,
                  fontWeight:    600,
                  letterSpacing: '0.04em',
                  padding:       '2px 8px',
                  borderRadius:  'var(--radius-full)',
                  background:    labels.statusBg,
                  color:         labels.statusFg,
                  textTransform: 'uppercase',
                }}
              >
                {labels.statusLabel}
              </span>
            </div>
            <div
              style={{
                fontSize: 12.5,
                color:    'var(--ink-500)',
              }}
            >
              {fmtDate(summary.invoice_date)}
            </div>
          </div>
          <div style={{ textAlign: 'right', flexShrink: 0 }}>
            <div
              style={{
                fontSize:      19,
                lineHeight:    1,
                color:         'var(--ink-900)',
                fontWeight:    600,
                letterSpacing: '-0.015em',
              }}
            >
              {fmt(summary.total_amount)}
            </div>
            {summary.balance_due > 0 && (
              <div
                style={{
                  fontSize:    11.5,
                  color:       'var(--color-amber)',
                  fontWeight:  500,
                  marginTop:   4,
                }}
              >
                {labels.due}
              </div>
            )}
          </div>
        </div>

        {/* Progress bar */}
        {summary.status === 'PARTIALLY_PAID' && summary.total_amount > 0 && (
          <div style={{ marginTop: 14 }}>
            <ProgressBar pct={progressPct} />
            <div
              style={{
                display:        'flex',
                justifyContent: 'space-between',
                marginTop:      6,
                fontSize:       11.5,
                color:          'var(--ink-500)',
              }}
            >
              <span>{labels.paid}</span>
              <span>{labels.balance}</span>
            </div>
          </div>
        )}

        {/* Expand indicator */}
        <div
          style={{
            display:        'flex',
            alignItems:     'center',
            justifyContent: 'flex-end',
            gap:            4,
            marginTop:      12,
            fontSize:       11.5,
            color:          'var(--ink-500)',
          }}
        >
          <span>{isExpanded ? labels.hide : labels.view}</span>
          <ChevronDown
            size={13}
            strokeWidth={2}
            style={{
              transform:  isExpanded ? 'rotate(180deg)' : 'rotate(0)',
              transition: 'transform var(--transition-fast)',
            }}
          />
        </div>
      </button>

      {/* Expanded detail */}
      {isExpanded && (
        <div
          style={{
            borderTop:  '1px solid var(--color-border)',
            background: 'var(--linen-50)',
            padding:    18,
          }}
        >
          {isLoading ? (
            <div
              aria-busy
              style={{
                display:         'flex',
                justifyContent:  'center',
                padding:         '20px 0',
              }}
            >
              <div
                style={{
                  width:           20,
                  height:          20,
                  borderRadius:    '50%',
                  border:          '2px solid var(--color-border)',
                  borderTopColor:  'var(--mon-700)',
                  animation:       'invoice-spin 0.6s linear infinite',
                }}
              />
              <style>{`
                @keyframes invoice-spin { to { transform: rotate(360deg); } }
              `}</style>
            </div>
          ) : detail ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
              {/* Line items */}
              {detail.items.length > 0 && (
                <div>
                  <div
                    style={{
                      fontSize:      10.5,
                      fontWeight:    500,
                      letterSpacing: '0.14em',
                      textTransform: 'uppercase',
                      color:         'var(--ink-400)',
                      marginBottom:  10,
                    }}
                  >
                    {labels.services}
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {detail.items.map(item => (
                      <div
                        key={item.id}
                        style={{
                          display:        'flex',
                          justifyContent: 'space-between',
                          alignItems:     'flex-start',
                          gap:            12,
                          fontSize:       13,
                        }}
                      >
                        <div style={{ minWidth: 0, flex: 1 }}>
                          <div style={{ color: 'var(--ink-900)' }}>
                            {item.description}
                          </div>
                          {item.quantity !== 1 && (
                            <div
                              style={{
                                fontSize:    11.5,
                                color:       'var(--ink-500)',
                                marginTop:   2,
                                fontFamily:  'var(--font-mono)',
                              }}
                            >
                              {labels.lineQtyPrice(item.quantity, fmt(item.unit_price))}
                            </div>
                          )}
                        </div>
                        <span
                          style={{
                            fontWeight: 500,
                            color:      'var(--ink-900)',
                            flexShrink: 0,
                            fontFamily: 'var(--font-mono)',
                          }}
                        >
                          {fmt(item.amount)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Tax breakdown card */}
              <div
                style={{
                  background:    '#fff',
                  border:        '1px solid var(--color-border)',
                  borderRadius:  'var(--radius-md)',
                  padding:       14,
                  display:       'flex',
                  flexDirection: 'column',
                  gap:           6,
                }}
              >
                <TaxRow label={labels.taxSubtotal} value={fmt(detail.subtotal)} />
                {detail.discount_amount > 0 && (
                  <TaxRow
                    label={labels.taxDiscount}
                    value={`− ${fmt(detail.discount_amount)}`}
                    tone="discount"
                  />
                )}
                {detail.cgst_amount > 0 && (
                  <TaxRow label={labels.taxCgst} value={fmt(detail.cgst_amount)} />
                )}
                {detail.sgst_amount > 0 && (
                  <TaxRow label={labels.taxSgst} value={fmt(detail.sgst_amount)} />
                )}
                {detail.igst_amount > 0 && (
                  <TaxRow label={labels.taxIgst} value={fmt(detail.igst_amount)} />
                )}
                <div
                  style={{
                    borderTop:  '1px solid var(--color-border)',
                    paddingTop: 8,
                    marginTop:  4,
                  }}
                >
                  <TaxRow
                    label={labels.taxTotal}
                    value={fmt(detail.total_amount)}
                    bold
                  />
                </div>
                {detail.amount_paid > 0 && (
                  <TaxRow
                    label={labels.taxAmountPaid}
                    value={`− ${fmt(detail.amount_paid)}`}
                    tone="paid"
                  />
                )}
                {detail.balance_due > 0 && (
                  <TaxRow
                    label={labels.taxBalanceDue}
                    value={fmt(detail.balance_due)}
                    tone="due"
                    bold
                  />
                )}
              </div>

              {detail.notes && (
                <div
                  style={{
                    fontSize:    13,
                    color:       'var(--ink-600)',
                    lineHeight:  1.5,
                    padding:     '12px 14px',
                    background:  '#fff',
                    borderRadius: 'var(--radius-md)',
                    border:      '1px solid var(--color-border)',
                  }}
                >
                  {detail.notes}
                </div>
              )}

              {/* PDF download */}
              {detail.pdf_url && (
                <a
                  href={detail.pdf_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{
                    display:        'flex',
                    alignItems:     'center',
                    justifyContent: 'center',
                    gap:            8,
                    width:          '100%',
                    padding:        '10px 20px',
                    borderRadius:   'var(--radius-md)',
                    border:         '1px solid var(--mon-700)',
                    background:     '#fff',
                    color:          'var(--mon-700)',
                    fontSize:       13,
                    fontWeight:     500,
                    textDecoration: 'none',
                    fontFamily:     'inherit',
                    transition:     'background var(--transition-fast)',
                  }}
                  onMouseEnter={e => { e.currentTarget.style.background = 'var(--color-primary-lt)' }}
                  onMouseLeave={e => { e.currentTarget.style.background = '#fff' }}
                >
                  <Download size={14} strokeWidth={1.75} />
                  {labels.downloadPdf}
                </a>
              )}
            </div>
          ) : null}
        </div>
      )}
    </div>
  )
}

/* ─── Screen ─────────────────────────────────────────────────────────────── */

export default function CustomerInvoicesPagePhase2A() {
  const { t } = useStrings()
  const [page, setPage] = useState(1)
  const [expandedId, setExpandedId] = useState<string | null>(null)

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['customer-invoices', page],
    queryFn:  () => fetchInvoices(page),
    staleTime: 60_000,
  })

  const totalDue = (data?.items ?? [])
    .filter(i => i.status !== 'CANCELLED')
    .reduce((s, i) => s + (i.balance_due || 0), 0)
  const totalPaid = (data?.items ?? [])
    .reduce((s, i) => s + (i.amount_paid || 0), 0)

  return (
    <div
      style={{
        maxWidth:   'var(--content-max-width, 1024px)',
        margin:     '0 auto',
        padding:    '24px 20px 80px',
        fontFamily: 'var(--font-sans)',
      }}
    >
      {/* ─── Hero ─────────────────────────────────────────────────────── */}
      <header style={{ marginBottom: 24 }}>
        <h1
          style={{
            fontFamily:    'var(--font-sans)',
            fontWeight:    600,
            fontSize:      28,
            lineHeight:    1.15,
            letterSpacing: '-0.02em',
            color:         'var(--ink-900)',
            margin:        0,
            marginBottom:  6,
          }}
        >
          {t('customer.billing.heroTitle')}
        </h1>
        <p
          style={{
            fontSize:    13.5,
            lineHeight:  1.55,
            color:       'var(--ink-500)',
            margin:      0,
            maxWidth:    480,
          }}
        >
          {t('customer.billing.heroSub')}
        </p>
      </header>

      {/* ─── Summary strip ───────────────────────────────────────────── */}
      {!isLoading && data && data.items.length > 0 && (
        <section
          style={{
            display:      'flex',
            alignItems:   'center',
            gap:          24,
            flexWrap:     'wrap',
            padding:      '14px 18px',
            marginBottom: 20,
            background:   '#fff',
            border:       '1px solid var(--color-border)',
            borderRadius: 'var(--radius-lg)',
            boxShadow:    'var(--shadow-card)',
          }}
        >
          <SummaryStat
            label={t('customer.billing.statInvoicesLabel')}
            value={String(data.total)}
          />
          <div style={{ width: 1, height: 32, background: 'var(--color-border)' }} aria-hidden />
          <SummaryStat
            label={t('customer.billing.statPaidLabel')}
            value={fmt(totalPaid)}
          />
          <div style={{ width: 1, height: 32, background: 'var(--color-border)' }} aria-hidden />
          <SummaryStat
            label={t('customer.billing.statOutstandingLabel')}
            value={fmt(totalDue)}
            tone={totalDue > 0 ? 'caution' : 'neutral'}
          />
        </section>
      )}

      {/* ─── Content ─────────────────────────────────────────────────── */}
      {isLoading ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {Array.from({ length: 3 }).map((_, i) => (
            <div
              key={i}
              aria-busy
              style={{
                height:       108,
                background:   '#fff',
                border:       '1px solid var(--color-border)',
                borderRadius: 'var(--radius-lg)',
                boxShadow:    'var(--shadow-card)',
                opacity:      0.6,
              }}
            />
          ))}
        </div>
      ) : isError ? (
        <EmptyState
          icon={<AlertCircle size={20} strokeWidth={1.75} />}
          title={t('customer.billing.loadErrorTitle')}
          body={t('customer.billing.loadErrorSub')}
          cta={{
            label: t('customer.billing.retryCta'),
            onClick: () => refetch(),
          }}
          tone="neutral"
        />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          icon={<Receipt size={20} strokeWidth={1.75} />}
          title={t('customer.billing.emptyTitle')}
          body={t('customer.billing.emptySub')}
          tone="neutral"
        />
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {data.items.map(inv => {
            const cfg = statusConfig(inv.status, t)
            return (
              <InvoiceCard
                key={inv.id}
                summary={inv}
                isExpanded={expandedId === inv.id}
                onToggle={() => setExpandedId(prev => prev === inv.id ? null : inv.id)}
                labels={{
                  view: t('customer.billing.viewDetails'),
                  hide: t('customer.billing.hideDetails'),
                  due:  t('customer.billing.dueSuffix',  { amount: fmt(inv.balance_due) }),
                  paid: t('customer.billing.paidLabel',  { amount: fmt(inv.amount_paid) }),
                  balance: t('customer.billing.balanceLabel', { amount: fmt(inv.balance_due) }),
                  services:      t('customer.billing.servicesLabel'),
                  lineQtyPrice:  (q, p) => t('customer.billing.lineQtyPrice', { qty: q, price: p }),
                  taxSubtotal:   t('customer.billing.taxSubtotal'),
                  taxDiscount:   t('customer.billing.taxDiscount'),
                  taxCgst:       t('customer.billing.taxCgst'),
                  taxSgst:       t('customer.billing.taxSgst'),
                  taxIgst:       t('customer.billing.taxIgst'),
                  taxTotal:      t('customer.billing.taxTotal'),
                  taxAmountPaid: t('customer.billing.taxAmountPaid'),
                  taxBalanceDue: t('customer.billing.taxBalanceDue'),
                  downloadPdf:   t('customer.billing.downloadPdf'),
                  statusLabel:   cfg.label,
                  statusBg:      cfg.bg,
                  statusFg:      cfg.fg,
                }}
              />
            )
          })}
        </div>
      )}

      {/* ─── Pagination ──────────────────────────────────────────────── */}
      {data && data.pages > 1 && (
        <div
          style={{
            display:        'flex',
            alignItems:     'center',
            justifyContent: 'space-between',
            marginTop:      20,
            paddingTop:     16,
            borderTop:      '1px solid var(--color-border)',
            fontSize:       13,
            color:          'var(--ink-500)',
          }}
        >
          <span style={{ fontFamily: 'var(--font-mono)' }}>
            {t('customer.billing.pageOf', { current: data.page, total: data.pages })}
          </span>
          <div style={{ display: 'flex', gap: 8 }}>
            <Button
              variant="tertiary"
              size="sm"
              disabled={page === 1}
              onClick={() => setPage(p => p - 1)}
            >
              {t('customer.billing.pagePrev')}
            </Button>
            <Button
              variant="tertiary"
              size="sm"
              disabled={page === data.pages}
              onClick={() => setPage(p => p + 1)}
            >
              {t('customer.billing.pageNext')}
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
