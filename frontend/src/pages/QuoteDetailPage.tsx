/**
 * HASTA — Quote Detail · Editorial Wellness
 *
 * Full view of one quote. Sections:
 *   • Header (number, title, status pill, customer ref, totals)
 *   • Action bar (Send / Cancel / Regenerate PDF / Convert to invoice / Share link)
 *   • Line items table
 *   • Event timeline
 */
import { format, formatDistanceToNow } from 'date-fns'
import {
  ArrowLeft, Check, Copy, ExternalLink, FileText, RefreshCw,
  Send, Trash2, X,
} from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'

import {
  useQuote, useSendQuote, useCancelQuote, useRegenerateQuotePdf,
  useConvertQuoteToInvoice, useQuoteShareLink,
  type QuoteStatus,
} from '@/api/quotes'
import { cn } from '@/lib/utils'


// ── Status pill colours ─────────────────────────────────────────────────────

const STATUS_CLASS: Record<QuoteStatus, string> = {
  DRAFT:     'border-amber-200  bg-amber-50  text-amber-700',
  SENT:      'border-blue-200   bg-blue-50   text-blue-700',
  VIEWED:    'border-indigo-200 bg-indigo-50 text-indigo-700',
  ACCEPTED:  'border-emerald-200 bg-emerald-50 text-emerald-700',
  DECLINED:  'border-rose-200   bg-rose-50   text-rose-700',
  EXPIRED:   'border-amber-200  bg-amber-50  text-amber-800',
  CANCELLED: 'border-stone-200  bg-stone-100 text-stone-500',
}

function fmtINR(v: string | number | null | undefined): string {
  if (v == null || v === '') return '—'
  const n = typeof v === 'string' ? parseFloat(v) : v
  if (!Number.isFinite(n)) return '—'
  return `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}


export default function QuoteDetailPage() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()

  const { data: quote, isLoading, error } = useQuote(id || '')

  // Mutations — declared upfront so the Action Bar has stable refs.
  const send       = useSendQuote(id || '')
  const cancel     = useCancelQuote(id || '')
  const regen      = useRegenerateQuotePdf(id || '')
  const convert    = useConvertQuoteToInvoice(id || '')

  const [showShare, setShowShare] = useState(false)
  const share = useQuoteShareLink(id || '', showShare && !!quote && !!quote.sent_at)

  if (isLoading) {
    return (
      <div className="grid h-full place-items-center bg-stone-50 text-stone-400">
        Loading…
      </div>
    )
  }
  if (error || !quote) {
    return (
      <div className="grid h-full place-items-center bg-stone-50">
        <div className="text-center">
          <div className="text-stone-700">Quote not found</div>
          <button
            onClick={() => navigate('/quotes')}
            className="mt-3 inline-flex items-center gap-1.5 rounded-md bg-stone-800 px-3 py-1.5 text-[13px] text-white hover:bg-stone-900"
          >
            <ArrowLeft size={13} strokeWidth={1.75} />
            Back to quotes
          </button>
        </div>
      </div>
    )
  }

  // ── Action helpers ────────────────────────────────────────────────────────
  const onSend = async () => {
    if (!confirm('Send this quote to the customer via WhatsApp?')) return
    try { await send.mutateAsync(undefined) } catch (e: any) {
      alert(e?.response?.data?.detail ?? 'Failed to send')
    }
  }
  const onCancel = async () => {
    const reason = prompt('Cancel reason (optional)') ?? undefined
    try { await cancel.mutateAsync(reason) } catch (e: any) {
      alert(e?.response?.data?.detail ?? 'Failed to cancel')
    }
  }
  const onRegenerate = async () => {
    try { await regen.mutateAsync(); alert('PDF regeneration enqueued.') }
    catch (e: any) { alert(e?.response?.data?.detail ?? 'Failed') }
  }
  const onConvert = async () => {
    if (!confirm('Create an invoice from this quote?')) return
    try {
      const result = await convert.mutateAsync()
      alert(`Invoice ${result.invoice_number} created.`)
    } catch (e: any) {
      alert(e?.response?.data?.detail ?? 'Failed to convert')
    }
  }

  // ── State-derived action enable flags ─────────────────────────────────────
  const canSend     = quote.status === 'DRAFT'
  const canCancel   = ['DRAFT', 'SENT', 'VIEWED', 'ACCEPTED'].includes(quote.status)
                       && !quote.converted_invoice_id
  const canConvert  = quote.status === 'ACCEPTED' && !quote.converted_invoice_id
  const canShare    = !!quote.sent_at && quote.status !== 'CANCELLED'
  const canRegen    = quote.status !== 'CANCELLED'

  return (
    <div className="flex h-full flex-col bg-stone-50">
      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <div className="border-b border-stone-200 bg-white px-6 py-4">
        <div className="flex items-start justify-between">
          <div>
            <button
              onClick={() => navigate('/quotes')}
              className="mb-2 inline-flex items-center gap-1 text-[12px] text-stone-500 hover:text-stone-800"
            >
              <ArrowLeft size={12} strokeWidth={1.75} />
              All quotes
            </button>
            <div className="flex items-center gap-3">
              <span className="font-mono text-[12px] text-stone-500">{quote.quote_number}</span>
              <span className={cn(
                'inline-block rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wide',
                STATUS_CLASS[quote.status],
              )}>
                {quote.status}
              </span>
            </div>
            <div className="mt-1 font-display font-semibold tracking-tight text-2xl text-stone-900">
              {quote.title}
            </div>
            <div className="mt-1 text-[12px] text-stone-500">
              Valid until {format(new Date(quote.valid_until), 'd MMM yyyy')} ·
              {' '}Updated {formatDistanceToNow(new Date(quote.updated_at), { addSuffix: true })}
            </div>
          </div>
          <div className="text-right">
            <div className="text-[11px] uppercase tracking-wide text-stone-500">Total</div>
            <div className="font-display font-semibold tracking-tight text-3xl text-stone-900">
              {fmtINR(quote.total)}
            </div>
            <div className="mt-0.5 text-[11px] text-stone-500">
              {quote.currency}
            </div>
          </div>
        </div>

        {/* ── Action bar ───────────────────────────────────────────────────── */}
        <div className="mt-4 flex flex-wrap gap-2">
          <ActionBtn
            disabled={!canSend || send.isPending}
            icon={<Send size={13} strokeWidth={1.75} />}
            label={send.isPending ? 'Sending…' : 'Send to customer'}
            onClick={onSend}
            primary
          />
          <ActionBtn
            disabled={!canShare}
            icon={<ExternalLink size={13} strokeWidth={1.75} />}
            label="Share link"
            onClick={() => setShowShare(true)}
          />
          <ActionBtn
            disabled={!canRegen || regen.isPending}
            icon={<RefreshCw size={13} strokeWidth={1.75}
                              className={regen.isPending ? 'animate-spin' : ''} />}
            label="Regenerate PDF"
            onClick={onRegenerate}
          />
          {quote.pdf_url && (
            <a
              href={quote.pdf_url}
              target="_blank" rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded-md border border-stone-200 bg-white px-3 py-1.5 text-[12px] text-stone-700 hover:bg-stone-50"
            >
              <FileText size={13} strokeWidth={1.75} />
              Open PDF
            </a>
          )}
          <ActionBtn
            disabled={!canConvert || convert.isPending}
            icon={<Check size={13} strokeWidth={1.75} />}
            label={convert.isPending ? 'Converting…' : 'Convert to invoice'}
            onClick={onConvert}
          />
          <div className="ml-auto" />
          <ActionBtn
            disabled={!canCancel || cancel.isPending}
            icon={<Trash2 size={13} strokeWidth={1.75} />}
            label="Cancel quote"
            onClick={onCancel}
            danger
          />
        </div>
      </div>

      {/* ── Body ───────────────────────────────────────────────────────────── */}
      <div className="flex-1 space-y-5 overflow-y-auto p-6">

        {quote.converted_invoice_id && (
          <div className="rounded-md border border-emerald-200 bg-emerald-50 p-3 text-[12px] text-emerald-800">
            <Check size={13} strokeWidth={1.75} className="mr-1 inline" />
            Converted to invoice. The quote is now read-only.
          </div>
        )}

        {/* Line items */}
        <section>
          <h3 className="mb-2 font-display font-semibold tracking-tight text-lg text-stone-800">Line items</h3>
          <div className="overflow-hidden rounded-lg border border-stone-200 bg-white">
            <table className="w-full text-[13px]">
              <thead>
                <tr className="border-b border-stone-200 bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
                  <th className="px-4 py-2.5 font-medium">Description</th>
                  <th className="px-4 py-2.5 text-right font-medium">Qty</th>
                  <th className="px-4 py-2.5 text-right font-medium">Unit price</th>
                  <th className="px-4 py-2.5 text-right font-medium">Disc %</th>
                  <th className="px-4 py-2.5 text-right font-medium">GST %</th>
                  <th className="px-4 py-2.5 text-right font-medium">Line total</th>
                </tr>
              </thead>
              <tbody>
                {quote.items.map(it => (
                  <tr key={it.id} className="border-b border-stone-100 last:border-0">
                    <td className="px-4 py-2.5">
                      <div className="text-stone-800">{it.description}</div>
                      {it.hsn_sac_code && (
                        <div className="font-mono text-[10px] text-stone-400">HSN: {it.hsn_sac_code}</div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-stone-700">{it.quantity}</td>
                    <td className="px-4 py-2.5 text-right font-mono text-stone-700">{fmtINR(it.unit_price)}</td>
                    <td className="px-4 py-2.5 text-right font-mono text-stone-600">{it.discount_pct}%</td>
                    <td className="px-4 py-2.5 text-right font-mono text-stone-600">{it.tax_pct}%</td>
                    <td className="px-4 py-2.5 text-right font-mono text-stone-800">{fmtINR(it.line_total)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="border-t-2 border-stone-200 bg-stone-50">
                  <td colSpan={5} className="px-4 py-2 text-right text-[12px] text-stone-600">Subtotal</td>
                  <td className="px-4 py-2 text-right font-mono text-stone-700">{fmtINR(quote.subtotal)}</td>
                </tr>
                <tr className="bg-stone-50">
                  <td colSpan={5} className="px-4 py-2 text-right text-[12px] text-stone-600">Discount</td>
                  <td className="px-4 py-2 text-right font-mono text-stone-700">– {fmtINR(quote.discount_amount)}</td>
                </tr>
                <tr className="bg-stone-50">
                  <td colSpan={5} className="px-4 py-2 text-right text-[12px] text-stone-600">Tax</td>
                  <td className="px-4 py-2 text-right font-mono text-stone-700">{fmtINR(quote.tax_amount)}</td>
                </tr>
                <tr className="border-t border-stone-200 bg-stone-100">
                  <td colSpan={5} className="px-4 py-2.5 text-right text-[13px] font-semibold text-stone-900">Total</td>
                  <td className="px-4 py-2.5 text-right font-mono text-[14px] font-semibold text-stone-900">{fmtINR(quote.total)}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </section>

        {/* Notes / Terms */}
        {(quote.notes || quote.terms) && (
          <section className="grid gap-3 sm:grid-cols-2">
            {quote.notes && (
              <Panel title="Notes">{quote.notes}</Panel>
            )}
            {quote.terms && (
              <Panel title="Terms">{quote.terms}</Panel>
            )}
          </section>
        )}

        {/* Event timeline */}
        <section>
          <h3 className="mb-2 font-display font-semibold tracking-tight text-lg text-stone-800">History</h3>
          <div className="overflow-hidden rounded-lg border border-stone-200 bg-white">
            <ol className="divide-y divide-stone-100">
              {quote.events.map(ev => (
                <li key={ev.id} className="flex items-baseline justify-between px-4 py-2.5 text-[12px]">
                  <span className="flex items-baseline gap-2">
                    <span className="font-medium text-stone-800">{ev.event_type}</span>
                    <span className="text-stone-400">·</span>
                    <span className="text-stone-500">{ev.actor_label}</span>
                    {ev.notes && (
                      <>
                        <span className="text-stone-400">·</span>
                        <span className="text-stone-600">{ev.notes}</span>
                      </>
                    )}
                  </span>
                  <span className="text-stone-400">
                    {formatDistanceToNow(new Date(ev.occurred_at), { addSuffix: true })}
                  </span>
                </li>
              ))}
            </ol>
          </div>
        </section>
      </div>

      {/* ── Share link modal ───────────────────────────────────────────────── */}
      {showShare && (
        <ShareLinkModal
          publicUrl={share.data?.public_url}
          isLoading={share.isLoading}
          onClose={() => setShowShare(false)}
        />
      )}
    </div>
  )
}


// ── Subcomponents ───────────────────────────────────────────────────────────

function ActionBtn(props: {
  disabled?: boolean
  icon: React.ReactNode
  label: string
  onClick: () => void
  primary?: boolean
  danger?: boolean
}) {
  return (
    <button
      onClick={props.onClick}
      disabled={props.disabled}
      className={cn(
        'inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-[12px] disabled:opacity-40',
        props.primary
          ? 'bg-stone-800 text-white hover:bg-stone-900'
          : props.danger
          ? 'border border-stone-200 bg-white text-stone-700 hover:bg-rose-50 hover:text-rose-700'
          : 'border border-stone-200 bg-white text-stone-700 hover:bg-stone-50',
      )}
    >
      {props.icon}
      {props.label}
    </button>
  )
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-md border border-stone-200 bg-white p-3">
      <div className="mb-1 text-[11px] uppercase tracking-wide text-stone-500">{title}</div>
      <div className="text-[12px] text-stone-700 whitespace-pre-wrap">{children}</div>
    </div>
  )
}

function ShareLinkModal({ publicUrl, isLoading, onClose }: {
  publicUrl?: string
  isLoading: boolean
  onClose: () => void
}) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    if (!publicUrl) return
    await navigator.clipboard.writeText(publicUrl)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-stone-900/40 p-4">
      <div className="w-full max-w-lg rounded-lg bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-stone-200 px-5 py-3">
          <div className="font-display font-semibold tracking-tight text-lg text-stone-900">Share link</div>
          <button onClick={onClose} className="rounded-md p-1.5 text-stone-500 hover:bg-stone-100">
            <X size={16} strokeWidth={1.75} />
          </button>
        </div>
        <div className="p-5">
          <div className="text-[12px] text-stone-600">
            Anyone with this link can view and accept the quote.
          </div>
          <div className="mt-3 flex items-center gap-2 rounded-md border border-stone-200 bg-stone-50 px-2 py-1.5">
            <input
              readOnly
              value={isLoading ? 'Loading…' : (publicUrl ?? '')}
              className="flex-1 bg-transparent font-mono text-[12px] outline-none"
            />
            <button
              onClick={copy}
              disabled={!publicUrl}
              className="inline-flex items-center gap-1 rounded-md bg-stone-800 px-2 py-1 text-[12px] text-white hover:bg-stone-900 disabled:opacity-50"
            >
              {copied ? <Check size={12} strokeWidth={1.75} /> : <Copy size={12} strokeWidth={1.75} />}
              {copied ? 'Copied' : 'Copy'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
