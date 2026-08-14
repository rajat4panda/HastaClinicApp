/**
 * api/quotes.ts — Axios calls + TanStack Query hooks for the quote
 * engine (S7).
 *
 * Backend endpoints (mounted on /api/v1):
 *   STAFF
 *     GET    /quotes
 *     POST   /quotes
 *     GET    /quotes/{id}
 *     PATCH  /quotes/{id}
 *     POST   /quotes/{id}/send
 *     POST   /quotes/{id}/cancel
 *     GET    /quotes/{id}/share-link
 *     POST   /quotes/{id}/regenerate-pdf
 *     POST   /quotes/{id}/convert-to-invoice
 *
 *   PUBLIC (no auth, by token — used by QuoteAcceptPage)
 *     GET    /public/quotes/{token}
 *     POST   /public/quotes/{token}/accept
 *     POST   /public/quotes/{token}/decline
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import apiClient from '@/lib/axios'

// ── Types ────────────────────────────────────────────────────────────────────

export type QuoteStatus =
  | 'DRAFT' | 'SENT' | 'VIEWED' | 'ACCEPTED'
  | 'DECLINED' | 'EXPIRED' | 'CANCELLED'

export const QUOTE_STATUSES: QuoteStatus[] = [
  'DRAFT', 'SENT', 'VIEWED', 'ACCEPTED',
  'DECLINED', 'EXPIRED', 'CANCELLED',
]

export type QuoteEventType =
  | 'CREATED' | 'UPDATED' | 'SENT' | 'VIEWED' | 'ACCEPTED'
  | 'DECLINED' | 'EXPIRED' | 'CANCELLED' | 'CONVERTED' | 'NOTE'

export interface QuoteLineItem {
  id:               number
  sort_order:       number
  description:      string
  service_id:       string | null
  package_id:       string | null
  inventory_item_id: string | null
  hsn_sac_code:     string | null
  quantity:         string   // Decimal serialised as string
  unit_price:       string
  discount_pct:     string
  tax_pct:          string
  line_total:       string
}

export interface QuoteLineItemIn {
  description:   string
  service_id?:   string | null
  package_id?:   string | null
  inventory_item_id?: string | null
  hsn_sac_code?: string | null
  quantity:      number | string
  unit_price:    number | string
  discount_pct:  number | string
  tax_pct:       number | string
  sort_order?:   number
}

export interface QuoteEvent {
  id:           string
  quote_id:     string
  user_id:      string | null
  event_type:   QuoteEventType
  actor_label:  string
  notes:        string | null
  occurred_at:  string
}

export interface Quote {
  id:                  string
  branch_id:           string
  patient_id:          string | null
  lead_id:             string | null
  doctor_id:           string | null
  treatment_plan_id:   string | null
  quote_number:        string
  title:               string
  notes:               string | null
  terms:               string | null
  status:              QuoteStatus
  subtotal:            string
  discount_amount:     string
  tax_amount:          string
  total:               string
  currency:            string
  valid_until:         string   // YYYY-MM-DD
  sent_at:             string | null
  viewed_at:           string | null
  accepted_at:         string | null
  declined_at:         string | null
  expired_at:          string | null
  cancelled_at:        string | null
  pdf_url:             string | null
  converted_invoice_id: string | null
  // ── S8: payment policy + captured timestamps ───────────────────────────
  deposit_pct:          string | null
  deposit_amount:       string | null
  deposit_collected_at: string | null
  paid_at:              string | null
  allow_emi:            boolean
  created_at:          string
  updated_at:          string
}

export interface QuoteDetail extends Quote {
  items:  QuoteLineItem[]
  events: QuoteEvent[]
}

export interface QuoteCreatePayload {
  patient_id?:       string | null
  lead_id?:          string | null
  doctor_id?:        string | null
  treatment_plan_id?: string | null
  title:             string
  notes?:            string | null
  terms?:            string | null
  valid_days?:       number
  items:             QuoteLineItemIn[]
  // S8
  deposit_pct?:      number | null
  allow_emi?:        boolean
}

export interface QuoteUpdatePayload {
  title?:       string
  notes?:       string | null
  terms?:       string | null
  valid_until?: string
  items?:       QuoteLineItemIn[]
}

export interface QuoteShareInfo {
  accept_token: string
  public_url:   string
  pdf_url:      string | null
}

// Public — what the customer sees
export interface QuotePublic {
  quote_number:    string
  title:           string
  notes:           string | null
  terms:           string | null
  status:          QuoteStatus
  subtotal:        string
  discount_amount: string
  tax_amount:      string
  total:           string
  currency:        string
  valid_until:     string
  items:           QuoteLineItem[]
  clinic_name:     string
  customer_name:   string | null
  // S8
  deposit_pct:          string | null
  deposit_amount:       string | null
  deposit_collected_at: string | null
  paid_at:              string | null
  allow_emi:            boolean
}

// ── S8: EMI option as returned by /emi-options ───────────────────────────────

export interface EmiOption {
  plan_id:        string
  provider_name:  string
  provider_type:  'card_emi' | 'bnpl' | 'cardless_emi' | string
  tenure_months:  number
  interest_pct:   string
  monthly_amount: string
  total_payable:  string
  extra_cost:     string
  min_amount:     string
  max_amount:     string
}

export interface EmiOptionsResponse {
  enabled:  boolean
  reason?:  string
  scope?:   'full' | 'deposit'
  amount?:  string
  options:  EmiOption[]
}

// ── S8: pay-intent response (Razorpay Checkout config) ───────────────────────

export interface QuotePayIntent {
  intent_id:           string
  razorpay_order_id:   string
  razorpay_key_id:     string
  amount:              string
  amount_paise:        number
  currency:            string
  purpose:             'QUOTE_DEPOSIT' | 'QUOTE_FULL'
  is_emi:              boolean
  emi_tenure_months:   number | null
  emi_monthly_amount:  string | null
  emi_provider_plan_id: string | null
}

export interface QuotePayIntentRequest {
  scope:           'full' | 'deposit'
  is_emi?:         boolean
  emi_plan_id?:    string | null
  idempotency_key?: string | null
}

// ── Query key factory ────────────────────────────────────────────────────────

export interface QuoteListFilters {
  branch_id?:  string
  status?:     QuoteStatus
  patient_id?: string
  lead_id?:    string
  limit?:      number
  offset?:     number
}

export const quoteKeys = {
  all:       ['quotes'] as const,
  lists:     () => [...quoteKeys.all, 'list'] as const,
  list:      (f: QuoteListFilters) => [...quoteKeys.lists(), f] as const,
  detail:    (id: string) => [...quoteKeys.all, 'detail', id] as const,
  share:     (id: string) => [...quoteKeys.all, 'share', id] as const,
  public:    (token: string) => [...quoteKeys.all, 'public', token] as const,
}

// ── Raw API ──────────────────────────────────────────────────────────────────

export const quotesApi = {
  list(f: QuoteListFilters = {}): Promise<Quote[]> {
    const params: Record<string, string | number> = {}
    if (f.branch_id)  params.branch_id  = f.branch_id
    if (f.status)     params.status     = f.status
    if (f.patient_id) params.patient_id = f.patient_id
    if (f.lead_id)    params.lead_id    = f.lead_id
    if (f.limit  != null) params.limit  = f.limit
    if (f.offset != null) params.offset = f.offset
    return apiClient.get('/quotes', { params }).then(r => r.data)
  },
  get(id: string): Promise<QuoteDetail> {
    return apiClient.get(`/quotes/${id}`).then(r => r.data)
  },
  create(body: QuoteCreatePayload): Promise<QuoteDetail> {
    return apiClient.post('/quotes', body).then(r => r.data)
  },
  update(id: string, body: QuoteUpdatePayload): Promise<QuoteDetail> {
    return apiClient.patch(`/quotes/${id}`, body).then(r => r.data)
  },
  send(id: string, message_override?: string): Promise<QuoteDetail> {
    return apiClient.post(`/quotes/${id}/send`,
      { message_override: message_override || null }).then(r => r.data)
  },
  cancel(id: string, reason?: string): Promise<QuoteDetail> {
    return apiClient.post(`/quotes/${id}/cancel`,
      { reason: reason || null }).then(r => r.data)
  },
  shareLink(id: string): Promise<QuoteShareInfo> {
    return apiClient.get(`/quotes/${id}/share-link`).then(r => r.data)
  },
  regeneratePdf(id: string): Promise<{ enqueued: boolean }> {
    return apiClient.post(`/quotes/${id}/regenerate-pdf`).then(r => r.data)
  },
  convertToInvoice(id: string): Promise<{
    quote_id: string; invoice_id: string; invoice_number: string
  }> {
    return apiClient.post(`/quotes/${id}/convert-to-invoice`,
      {}).then(r => r.data)
  },

  // Public (no auth — used by QuoteAcceptPage)
  publicView(token: string): Promise<QuotePublic> {
    return apiClient.get(`/public/quotes/${token}`).then(r => r.data)
  },
  publicAccept(token: string, customer_note?: string): Promise<QuotePublic> {
    return apiClient.post(`/public/quotes/${token}/accept`,
      { customer_note: customer_note || null }).then(r => r.data)
  },
  publicDecline(token: string, reason?: string): Promise<QuotePublic> {
    return apiClient.post(`/public/quotes/${token}/decline`,
      { reason: reason || null }).then(r => r.data)
  },

  // S8 — Public EMI options
  publicEmiOptions(token: string, scope: 'full' | 'deposit' = 'full'):
      Promise<EmiOptionsResponse> {
    return apiClient.get(`/public/quotes/${token}/emi-options`,
      { params: { scope } }).then(r => r.data)
  },
  publicPayIntent(token: string, body: QuotePayIntentRequest):
      Promise<QuotePayIntent> {
    return apiClient.post(`/public/quotes/${token}/pay-intent`,
      body).then(r => r.data)
  },
}

// ── Hooks ────────────────────────────────────────────────────────────────────

export function useQuotes(f: QuoteListFilters = {}) {
  return useQuery({
    queryKey: quoteKeys.list(f),
    queryFn:  () => quotesApi.list(f),
    placeholderData: prev => prev,
  })
}

export function useQuote(id: string) {
  return useQuery({
    queryKey: quoteKeys.detail(id),
    queryFn:  () => quotesApi.get(id),
    enabled:  !!id,
  })
}

export function useQuoteShareLink(id: string, enabled: boolean = false) {
  return useQuery({
    queryKey: quoteKeys.share(id),
    queryFn:  () => quotesApi.shareLink(id),
    enabled,
    staleTime: 60 * 1000,
  })
}

export function useCreateQuote() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: quotesApi.create,
    onSuccess: () => qc.invalidateQueries({ queryKey: quoteKeys.lists() }),
  })
}

export function useUpdateQuote(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: QuoteUpdatePayload) => quotesApi.update(id, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: quoteKeys.lists() })
      qc.invalidateQueries({ queryKey: quoteKeys.detail(id) })
    },
  })
}

export function useSendQuote(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (msg?: string) => quotesApi.send(id, msg),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: quoteKeys.lists() })
      qc.invalidateQueries({ queryKey: quoteKeys.detail(id) })
    },
  })
}

export function useCancelQuote(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (reason?: string) => quotesApi.cancel(id, reason),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: quoteKeys.lists() })
      qc.invalidateQueries({ queryKey: quoteKeys.detail(id) })
    },
  })
}

export function useRegenerateQuotePdf(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => quotesApi.regeneratePdf(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: quoteKeys.detail(id) }),
  })
}

export function useConvertQuoteToInvoice(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => quotesApi.convertToInvoice(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: quoteKeys.lists() })
      qc.invalidateQueries({ queryKey: quoteKeys.detail(id) })
    },
  })
}

// Public hooks
export function usePublicQuote(token: string) {
  return useQuery({
    queryKey: quoteKeys.public(token),
    queryFn:  () => quotesApi.publicView(token),
    enabled:  !!token,
    retry:    false,    // bad tokens shouldn't spam the backend
  })
}

export function usePublicAcceptQuote(token: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (note?: string) => quotesApi.publicAccept(token, note),
    onSuccess:  () => qc.invalidateQueries({ queryKey: quoteKeys.public(token) }),
  })
}

export function usePublicDeclineQuote(token: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (reason?: string) => quotesApi.publicDecline(token, reason),
    onSuccess:  () => qc.invalidateQueries({ queryKey: quoteKeys.public(token) }),
  })
}

// ── S8 — EMI options + pay-intent hooks ──────────────────────────────────────

export function usePublicEmiOptions(
  token: string,
  scope: 'full' | 'deposit' = 'full',
  enabled: boolean = true,
) {
  return useQuery({
    queryKey: [...quoteKeys.public(token), 'emi', scope] as const,
    queryFn:  () => quotesApi.publicEmiOptions(token, scope),
    enabled:  enabled && !!token,
    staleTime: 60 * 1000,
  })
}

export function usePublicPayIntent(token: string) {
  return useMutation({
    mutationFn: (body: QuotePayIntentRequest) =>
      quotesApi.publicPayIntent(token, body),
  })
}
