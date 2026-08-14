// src/types/reports.ts
// P4-09 — Report types, aligned with backend ReportResult schema

export type ExportFormat = 'pdf' | 'csv' | 'xlsx'

export type ReportName =
  | 'dsr'
  | 'gst_summary'
  | 'ar_ageing'
  | 'tender_recon'
  | 'gp_service'
  | 'inv_valuation'
  | 'expiring_stock'
  | 'emi_ageing'
  // S17-B — CRM
  | 'lead_funnel'
  | 'lead_source'
  | 'agent_performance'
  | 'lost_reasons'
  | 'followup_activity'
  | 'campaign_performance'

export interface ReportMeta {
  name: ReportName
  title: string
  description: string
  category: 'finance' | 'inventory' | 'clinical' | 'crm'
  formats: ExportFormat[]
  requiresDateRange: boolean
}

export interface ScheduledDelivery {
  id:          string
  report_name: ReportName
  branch_id:   string
  format:      ExportFormat
  frequency:   'daily' | 'weekly' | 'monthly'
  send_time:   string        // HH:MM 24h IST
  recipients:  string[]      // email addresses
  is_active:   boolean
  created_at:  string
}

export interface ScheduledDeliveryCreate {
  report_name: ReportName
  format:      ExportFormat
  frequency:   'daily' | 'weekly' | 'monthly'
  send_time:   string
  recipients:  string[]
}

export const REPORT_CATALOGUE: ReportMeta[] = [
  {
    name:              'dsr',
    title:             'Daily Sales Report',
    description:       'Tender breakdown, refunds, discounts — balances to POS to the rupee',
    category:          'finance',
    formats:           ['pdf', 'csv', 'xlsx'],
    requiresDateRange: true,
  },
  {
    name:              'gst_summary',
    title:             'GST Summary',
    description:       'CGST / SGST / IGST by HSN code — GSTR-1 compatible XLSX export',
    category:          'finance',
    formats:           ['xlsx', 'pdf', 'csv'],
    requiresDateRange: true,
  },
  {
    name:              'ar_ageing',
    title:             'AR Ageing',
    description:       'Outstanding invoices in 0–30 / 31–60 / 61–90 / 90+ day buckets',
    category:          'finance',
    formats:           ['pdf', 'xlsx', 'csv'],
    requiresDateRange: true,
  },
  {
    name:              'tender_recon',
    title:             'Tender Reconciliation',
    description:       'Cash / card / UPI / BNPL expected vs actual variance',
    category:          'finance',
    formats:           ['pdf', 'xlsx'],
    requiresDateRange: true,
  },
  {
    name:              'gp_service',
    title:             'GP by Service',
    description:       'Revenue minus COGS per service — loss-making services surface first',
    category:          'finance',
    formats:           ['pdf', 'xlsx', 'csv'],
    requiresDateRange: true,
  },
  {
    name:              'inv_valuation',
    title:             'Inventory Valuation',
    description:       'Stock on hand × unit cost per batch; slow / fast movers; days cover',
    category:          'inventory',
    formats:           ['xlsx', 'pdf', 'csv'],
    requiresDateRange: false,
  },
  {
    name:              'expiring_stock',
    title:             'Expiring Stock',
    description:       'Items expiring in 0–30 / 31–60 / 61–90 days with suggested PO qty',
    category:          'inventory',
    formats:           ['pdf', 'xlsx'],
    requiresDateRange: false,
  },
  {
    name:              'emi_ageing',
    title:             'EMI Cash-Flow Projection',
    description:       'Captured EMI intents — customer paid-down vs outstanding by tenure',
    category:          'finance',
    formats:           ['pdf', 'xlsx', 'csv'],
    requiresDateRange: true,
  },
  // ── S17-B — CRM ─────────────────────────────────────────────────────────
  {
    name:              'lead_funnel',
    title:             'Lead Conversion Funnel',
    description:       'Created → Contacted → Qualified → Consulted → Won, with stage-over-stage drop-off',
    category:          'crm',
    formats:           ['pdf', 'xlsx', 'csv'],
    requiresDateRange: true,
  },
  {
    name:              'lead_source',
    title:             'Leads by Source',
    description:       'Source → outcome breakdown — which channels bring leads that actually convert',
    category:          'crm',
    formats:           ['pdf', 'xlsx', 'csv'],
    requiresDateRange: true,
  },
  {
    name:              'agent_performance',
    title:             'Agent Performance',
    description:       'Per-agent leads, touches, conversion % and average first-response hours',
    category:          'crm',
    formats:           ['pdf', 'xlsx', 'csv'],
    requiresDateRange: true,
  },
  {
    name:              'lost_reasons',
    title:             'Lost Lead Analysis',
    description:       'Why leads were lost, share of losses, and the top source per reason',
    category:          'crm',
    formats:           ['pdf', 'xlsx', 'csv'],
    requiresDateRange: true,
  },
  {
    name:              'followup_activity',
    title:             'Follow-up Activity by User',
    description:       'Contacted / notes / stage changes / assignments per user — touch volume at a glance',
    category:          'crm',
    formats:           ['pdf', 'xlsx', 'csv'],
    requiresDateRange: true,
  },
  {
    name:              'campaign_performance',
    title:             'Campaign Performance',
    description:       'Per-campaign enrolments, sends, engagement, conversions and attributed revenue',
    category:          'crm',
    formats:           ['pdf', 'xlsx', 'csv'],
    requiresDateRange: true,
  },
]
