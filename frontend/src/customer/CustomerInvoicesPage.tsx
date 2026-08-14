/**
 * CustomerInvoicesPage — redesigned.
 *
 * Same data model as before, refitted to the unified design system. The
 * expand/collapse detail block reads cleaner with the warm off-white surface,
 * and the payment progress bar now has a proper legend.
 */
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { customerStorage } from '@/customer/lib/customerStorage'
import { Page } from '@/customer/components/CustomerLayout'
import {
  IconReceipt, IconChevronDown, IconDownload, IconAlert,
} from '@/customer/components/icons'

/* ─── API helpers ─────────────────────────────────────────────────────────── */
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

/* ─── Types ────────────────────────────────────────────────────────────────── */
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

const fetchInvoices     = (page: number)  => apiFetch<InvoiceListResponse>(`/invoices?page=${page}&page_size=10`)
const fetchInvoiceDetail = (id: string)   => apiFetch<InvoiceDetail>(`/invoices/${id}`)

/* ─── Formatters ──────────────────────────────────────────────────────────── */
const fmt = (n: number) =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(n)
const fmtDate = (d: string) =>
  new Date(d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })

/* ─── Status visuals ──────────────────────────────────────────────────────── */
const STATUS: Record<string, { label: string; bg: string; fg: string }> = {
  PAID:           { label: 'Paid',      bg: 'var(--c-emerald-ghost)', fg: 'var(--c-emerald)'  },
  PARTIALLY_PAID: { label: 'Partial',   bg: 'var(--c-amber-ghost)',   fg: 'var(--c-amber)'    },
  SENT:           { label: 'Due',       bg: 'var(--c-teal-ghost)',    fg: 'var(--c-teal-ink)' },
  DRAFT:          { label: 'Draft',     bg: 'var(--c-bg-sunken)',     fg: 'var(--c-ink-muted)' },
  CANCELLED:      { label: 'Cancelled', bg: 'var(--c-bg-sunken)',     fg: 'var(--c-ink-muted)' },
}

/* ─── Main ────────────────────────────────────────────────────────────────── */
export default function CustomerInvoicesPage() {
  const [page, setPage] = useState(1)
  const [expandedId, setExpandedId] = useState<string | null>(null)

  const { data, isLoading, isError } = useQuery({
    queryKey: ['customer-invoices', page],
    queryFn:  () => fetchInvoices(page),
    staleTime: 60_000,
  })

  const totalDue = (data?.items ?? [])
    .filter(i => i.status !== 'CANCELLED')
    .reduce((s, i) => s + (i.balance_due || 0), 0)

  return (
    <Page title="Billing" subtitle="Every receipt, invoice, and payment in one place.">
      {/* Summary strip */}
      {!isLoading && data && data.items.length > 0 && (
        <section
          className="rounded-[16px] border px-5 py-4 mb-5 flex items-center gap-6 flex-wrap"
          style={{ background: 'var(--c-bg-elev)', borderColor: 'var(--c-line)' }}
        >
          <SummaryStat
            label="Invoices"
            value={String(data.total)}
          />
          <div
            className="h-8 w-px hidden sm:block"
            style={{ background: 'var(--c-line)' }}
          />
          <SummaryStat
            label="Total paid"
            value={fmt((data.items ?? []).reduce((s, i) => s + (i.amount_paid || 0), 0))}
          />
          <div
            className="h-8 w-px hidden sm:block"
            style={{ background: 'var(--c-line)' }}
          />
          <SummaryStat
            label="Outstanding"
            value={fmt(totalDue)}
            tone={totalDue > 0 ? 'amber' : 'neutral'}
          />
        </section>
      )}

      {/* Content */}
      {isLoading ? (
        <div className="space-y-3">
          {[1,2,3].map(i => (
            <div
              key={i}
              className="rounded-[16px] p-5 animate-pulse border"
              style={{ background: 'var(--c-bg-elev)', borderColor: 'var(--c-line)' }}
            >
              <div className="flex justify-between mb-3">
                <div className="h-4 w-1/3 rounded" style={{ background: 'var(--c-bg-sunken)' }} />
                <div className="h-5 w-16 rounded-full" style={{ background: 'var(--c-bg-sunken)' }} />
              </div>
              <div className="h-3 w-1/2 rounded mb-3" style={{ background: 'var(--c-bg-sunken)' }} />
              <div className="h-5 w-1/4 rounded" style={{ background: 'var(--c-bg-sunken)' }} />
            </div>
          ))}
        </div>
      ) : isError ? (
        <div
          className="rounded-[16px] p-5 flex items-start gap-3"
          style={{ background: 'var(--c-rose-ghost)', color: 'var(--c-rose)' }}
        >
          <IconAlert size={18} className="shrink-0 mt-0.5" />
          <p className="text-[13.5px]">Could not load your invoices. Please try again.</p>
        </div>
      ) : !data?.items?.length ? (
        <div
          className="rounded-[18px] p-12 text-center border"
          style={{ background: 'var(--c-bg-elev)', borderColor: 'var(--c-line)' }}
        >
          <div
            className="w-14 h-14 rounded-full mx-auto mb-4 flex items-center justify-center"
            style={{ background: 'var(--c-teal-ghost)', color: 'var(--c-teal)' }}
          >
            <IconReceipt size={22} />
          </div>
          <p className="font-display text-[20px]" style={{ color: 'var(--c-ink)', fontWeight: 400 }}>
            No invoices yet
          </p>
          <p className="text-[13.5px] mt-1" style={{ color: 'var(--c-ink-muted)' }}>
            Your invoices will appear here after your first visit.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {data.items.map(inv => (
            <InvoiceCard
              key={inv.id}
              summary={inv}
              isExpanded={expandedId === inv.id}
              onToggle={() => setExpandedId(prev => prev === inv.id ? null : inv.id)}
            />
          ))}
        </div>
      )}

      {/* Pagination */}
      {data && data.pages > 1 && (
        <div
          className="flex items-center justify-between pt-4 mt-4 text-[13px] border-t"
          style={{ borderColor: 'var(--c-line)', color: 'var(--c-ink-muted)' }}
        >
          <span>Page {data.page} of {data.pages}</span>
          <div className="flex gap-2">
            <button
              disabled={page === 1}
              onClick={() => setPage(p => p - 1)}
              className="px-3 py-1.5 rounded-lg border disabled:opacity-40"
              style={{ borderColor: 'var(--c-line)', background: 'var(--c-bg-elev)' }}
            >
              Previous
            </button>
            <button
              disabled={page === data.pages}
              onClick={() => setPage(p => p + 1)}
              className="px-3 py-1.5 rounded-lg border disabled:opacity-40"
              style={{ borderColor: 'var(--c-line)', background: 'var(--c-bg-elev)' }}
            >
              Next
            </button>
          </div>
        </div>
      )}
    </Page>
  )
}

/* ─── Summary stat ────────────────────────────────────────────────────────── */
function SummaryStat({
  label, value, tone = 'neutral',
}: { label: string; value: string; tone?: 'neutral' | 'amber' }) {
  return (
    <div>
      <p
        className="text-[11px] tracking-[0.16em] uppercase"
        style={{ color: 'var(--c-ink-muted)' }}
      >
        {label}
      </p>
      <p
        className="font-display text-[22px] mt-1 leading-none"
        style={{
          color: tone === 'amber' ? 'var(--c-amber)' : 'var(--c-ink)',
          fontWeight: 500,
        }}
      >
        {value}
      </p>
    </div>
  )
}

/* ─── Invoice card ────────────────────────────────────────────────────────── */
function InvoiceCard({
  summary, isExpanded, onToggle,
}: { summary: InvoiceSummary; isExpanded: boolean; onToggle: () => void }) {
  const { data: detail, isLoading } = useQuery({
    queryKey: ['customer-invoice-detail', summary.id],
    queryFn:  () => fetchInvoiceDetail(summary.id),
    enabled:  isExpanded,
    staleTime: 120_000,
  })

  const s = STATUS[summary.status] ?? { label: summary.status, bg: 'var(--c-bg-sunken)', fg: 'var(--c-ink-muted)' }
  const progressPct = summary.total_amount > 0
    ? Math.min(100, (summary.amount_paid / summary.total_amount) * 100)
    : 0

  return (
    <div
      className="rounded-[16px] border overflow-hidden transition-shadow hover:shadow-md"
      style={{
        background: 'var(--c-bg-elev)',
        borderColor: 'var(--c-line)',
        boxShadow: 'var(--c-shadow-sm)',
      }}
    >
      <button onClick={onToggle} className="w-full p-5 text-left">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2 mb-1.5">
              <span
                className="text-[13px] font-semibold tracking-wide"
                style={{ color: 'var(--c-ink)', fontFamily: 'ui-monospace, SFMono-Regular, monospace' }}
              >
                {summary.invoice_number}
              </span>
              <span
                className="text-[11px] font-medium px-2 py-0.5 rounded-full"
                style={{ background: s.bg, color: s.fg }}
              >
                {s.label}
              </span>
            </div>
            <p className="text-[12.5px]" style={{ color: 'var(--c-ink-muted)' }}>
              {fmtDate(summary.invoice_date)}
            </p>
          </div>
          <div className="text-right shrink-0">
            <p
              className="font-display text-[20px] leading-none"
              style={{ color: 'var(--c-ink)', fontWeight: 500 }}
            >
              {fmt(summary.total_amount)}
            </p>
            {summary.balance_due > 0 && (
              <p className="text-[12px] mt-1" style={{ color: 'var(--c-amber)' }}>
                Due: {fmt(summary.balance_due)}
              </p>
            )}
          </div>
        </div>

        {summary.status === 'PARTIALLY_PAID' && summary.total_amount > 0 && (
          <div className="mt-4">
            <div
              className="h-1.5 rounded-full overflow-hidden"
              style={{ background: 'var(--c-bg-sunken)' }}
            >
              <div
                className="h-full rounded-full transition-all"
                style={{ background: 'var(--c-teal)', width: `${progressPct}%` }}
              />
            </div>
            <div
              className="flex justify-between text-[11.5px] mt-1.5"
              style={{ color: 'var(--c-ink-muted)' }}
            >
              <span>Paid {fmt(summary.amount_paid)}</span>
              <span>Balance {fmt(summary.balance_due)}</span>
            </div>
          </div>
        )}

        <div
          className="flex items-center justify-end gap-1 mt-3 text-[12px]"
          style={{ color: 'var(--c-ink-muted)' }}
        >
          <span>{isExpanded ? 'Hide details' : 'View details'}</span>
          <IconChevronDown
            size={14}
            className={`transition-transform ${isExpanded ? 'rotate-180' : ''}`}
          />
        </div>
      </button>

      {isExpanded && (
        <div
          className="border-t px-5 pb-5"
          style={{ borderColor: 'var(--c-line)', background: 'var(--c-bg-sunken)' }}
        >
          {isLoading ? (
            <div className="py-8 flex justify-center">
              <div
                className="w-5 h-5 rounded-full border-2 animate-spin"
                style={{ borderColor: 'var(--c-line-strong)', borderTopColor: 'var(--c-teal)' }}
              />
            </div>
          ) : detail ? (
            <div className="pt-5 space-y-5">
              {detail.items.length > 0 && (
                <div>
                  <p
                    className="text-[11px] tracking-[0.14em] uppercase mb-2.5"
                    style={{ color: 'var(--c-ink-muted)' }}
                  >
                    Services
                  </p>
                  <div className="space-y-2">
                    {detail.items.map(item => (
                      <div key={item.id} className="flex items-start justify-between gap-3 text-[13.5px]">
                        <div className="min-w-0">
                          <p style={{ color: 'var(--c-ink)' }}>{item.description}</p>
                          {item.quantity !== 1 && (
                            <p className="text-[11.5px] mt-0.5" style={{ color: 'var(--c-ink-muted)' }}>
                              {item.quantity} × {fmt(item.unit_price)}
                            </p>
                          )}
                        </div>
                        <span
                          className="font-medium shrink-0"
                          style={{ color: 'var(--c-ink)' }}
                        >
                          {fmt(item.amount)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div
                className="rounded-[12px] p-4 space-y-2 text-[13px]"
                style={{ background: 'var(--c-bg-elev)' }}
              >
                <TaxRow label="Subtotal" value={detail.subtotal} />
                {detail.discount_amount > 0 && (
                  <TaxRow label="Discount" value={-detail.discount_amount} isDiscount />
                )}
                {detail.cgst_amount > 0 && <TaxRow label="CGST" value={detail.cgst_amount} />}
                {detail.sgst_amount > 0 && <TaxRow label="SGST" value={detail.sgst_amount} />}
                {detail.igst_amount > 0 && <TaxRow label="IGST" value={detail.igst_amount} />}
                <div
                  className="pt-2 mt-2 flex justify-between font-medium border-t"
                  style={{ color: 'var(--c-ink)', borderColor: 'var(--c-line)' }}
                >
                  <span>Total</span>
                  <span>{fmt(detail.total_amount)}</span>
                </div>
                {detail.amount_paid > 0 && (
                  <div
                    className="flex justify-between text-[12px]"
                    style={{ color: 'var(--c-emerald)' }}
                  >
                    <span>Amount paid</span>
                    <span>− {fmt(detail.amount_paid)}</span>
                  </div>
                )}
                {detail.balance_due > 0 && (
                  <div
                    className="flex justify-between font-medium"
                    style={{ color: 'var(--c-amber)' }}
                  >
                    <span>Balance due</span>
                    <span>{fmt(detail.balance_due)}</span>
                  </div>
                )}
              </div>

              {detail.notes && (
                <p className="text-[12.5px] italic" style={{ color: 'var(--c-ink-muted)' }}>
                  {detail.notes}
                </p>
              )}

              {detail.pdf_url && (
                <a
                  href={detail.pdf_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center justify-center gap-2 w-full py-3 rounded-full text-[13px] font-medium border transition-colors"
                  style={{
                    background: 'var(--c-bg-elev)',
                    borderColor: 'var(--c-teal)',
                    color: 'var(--c-teal)',
                  }}
                >
                  <IconDownload size={14} />
                  Download PDF receipt
                </a>
              )}
            </div>
          ) : null}
        </div>
      )}
    </div>
  )
}

function TaxRow({
  label, value, isDiscount = false,
}: { label: string; value: number; isDiscount?: boolean }) {
  return (
    <div
      className="flex justify-between text-[12.5px]"
      style={{ color: isDiscount ? 'var(--c-teal)' : 'var(--c-ink-soft)' }}
    >
      <span>{label}</span>
      <span>{isDiscount ? `− ${fmt(Math.abs(value))}` : fmt(value)}</span>
    </div>
  )
}
