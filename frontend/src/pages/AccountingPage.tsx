/**
 * AccountingPage — Step 14
 * Four tabs: DSR (daily), P&L, GST Summary, Journal Entries.
 */
import { useState, useMemo } from 'react'
import { format, subMonths, startOfMonth, endOfMonth } from 'date-fns'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  BarChart3, FileText, Receipt, BookOpen, Download,
  Plus, X, Loader2, TrendingUp, TrendingDown, CheckCircle, XCircle,
} from 'lucide-react'
import axios from '@/lib/axios'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Badge } from '@/components/ui/badge'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

// ── Types ─────────────────────────────────────────────────────────────────────

interface DSRData {
  report_date: string
  total_collected: number
  collections: Record<string, number>
  invoices: { count: number; subtotal: number; discount: number; total_gst: number; cgst: number; sgst: number; igst: number; grand_total: number; outstanding: number }
  gst_by_rate: Record<string, { taxable: number; cgst: number; sgst: number; igst: number }>
  appointments: { total: number; completed: number; no_show: number }
  new_patients: number
}
interface PLData {
  from_date: string; to_date: string; invoice_count: number
  total_revenue: number; total_discount: number; total_gst: number
  net_revenue: number; cogs: number; gross_profit: number
  gross_margin_pct: number
  monthly: Record<string, { revenue: number; gst: number; invoices: number }>
}
interface GSTData {
  period: string; invoice_count: number
  by_rate: { rate: number; taxable: number; cgst: number; sgst: number; igst: number }[]
  totals: { taxable: number; cgst: number; sgst: number; igst: number; total_gst: number }
}
interface JournalLine { account_code: string; account_name: string; account_type: string; debit: number; credit: number; description?: string }
interface Journal { id: string; entry_number: string; entry_date: string; description: string; entry_type: string; total_debit: number; is_balanced: boolean; lines: JournalLine[] }
interface COAEntry { code: string; name: string; type: string }

function fmt(n: number) {
  return `₹${Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function AccountingPage() {
  const qc = useQueryClient()
  const today = format(new Date(), 'yyyy-MM-dd')

  // DSR state
  const [dsrDate, setDsrDate] = useState(today)

  // P&L state
  const prev3m = format(startOfMonth(subMonths(new Date(), 2)), 'yyyy-MM-dd')
  const [plFrom, setPlFrom] = useState(prev3m)
  const [plTo,   setPlTo]   = useState(format(endOfMonth(new Date()), 'yyyy-MM-dd'))

  // GST state
  const [gstYear,  setGstYear]  = useState(new Date().getFullYear())
  const [gstMonth, setGstMonth] = useState(new Date().getMonth() + 1)

  // Journal dialog
  const [journalDialog, setJournalDialog] = useState(false)
  const [jDate, setJDate]   = useState(today)
  const [jDesc, setJDesc]   = useState('')
  const [jLines, setJLines] = useState([
    { account_code: '1001', debit: '', credit: '', description: '' },
    { account_code: '4001', debit: '', credit: '', description: '' },
  ])

  // Queries
  const dsr = useQuery<DSRData>({
    queryKey: ['dsr', dsrDate],
    queryFn:  () => axios.get('/accounting/dsr', { params: { date: dsrDate } }).then(r => r.data),
  })
  const pl = useQuery<PLData>({
    queryKey: ['pl', plFrom, plTo],
    queryFn:  () => axios.get('/accounting/pl', { params: { from: plFrom, to: plTo } }).then(r => r.data),
  })
  const gst = useQuery<GSTData>({
    queryKey: ['gst-summary', gstYear, gstMonth],
    queryFn:  () => axios.get('/accounting/gst-summary', { params: { year: gstYear, month: gstMonth } }).then(r => r.data),
  })
  const journals = useQuery<Journal[]>({
    queryKey: ['journals'],
    queryFn:  () => axios.get('/accounting/journals', { params: { limit: 50 } }).then(r => r.data),
  })
  const coa = useQuery<COAEntry[]>({
    queryKey: ['coa'],
    queryFn:  () => axios.get('/accounting/chart-of-accounts').then(r => r.data),
  })

  // Mutations
  const createJournal = useMutation({
    mutationFn: () => axios.post('/accounting/journals', {
      entry_date:  jDate,
      description: jDesc,
      lines: jLines.filter(l => l.account_code).map(l => ({
        account_code: l.account_code,
        debit:   parseFloat(l.debit  || '0'),
        credit:  parseFloat(l.credit || '0'),
        description: l.description || undefined,
      })),
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['journals'] })
      setJournalDialog(false)
      toast({ title: 'Journal entry created' })
    },
    onError: (e: any) => toast({ title: e?.response?.data?.detail ?? 'Failed', variant: 'destructive' }),
  })

  function downloadDSRPdf() {
    window.open(`/api/v1/accounting/dsr/pdf?date=${dsrDate}`, '_blank')
  }

  const totalDebit  = jLines.reduce((s, l) => s + (parseFloat(l.debit  || '0')), 0)
  const totalCredit = jLines.reduce((s, l) => s + (parseFloat(l.credit || '0')), 0)
  const isBalanced  = Math.abs(totalDebit - totalCredit) < 0.01

  return (
    <div className="flex flex-col h-full gap-4 p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Accounting</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          DSR · P&L · GST Summary · Journal Entries
        </p>
      </div>

      <Tabs defaultValue="dsr" className="flex-1">
        <TabsList>
          <TabsTrigger value="dsr"      className="gap-1.5"><Receipt  className="h-4 w-4" /> Daily Sales</TabsTrigger>
          <TabsTrigger value="pl"       className="gap-1.5"><BarChart3 className="h-4 w-4" /> P&L</TabsTrigger>
          <TabsTrigger value="gst"      className="gap-1.5"><FileText  className="h-4 w-4" /> GST</TabsTrigger>
          <TabsTrigger value="journals" className="gap-1.5"><BookOpen  className="h-4 w-4" /> Journals</TabsTrigger>
        </TabsList>

        {/* ── DSR tab ────────────────────────────────────────────────────── */}
        <TabsContent value="dsr" className="mt-4 space-y-4">
          <div className="flex items-center gap-3">
            <Label className="text-xs shrink-0">Date</Label>
            <Input type="date" value={dsrDate} onChange={e => setDsrDate(e.target.value)} className="w-44 h-8" />
            <Button size="sm" variant="outline" onClick={downloadDSRPdf} className="gap-1.5 ml-auto">
              <Download className="h-4 w-4" /> Download PDF
            </Button>
          </div>

          {dsr.isLoading ? (
            <div className="flex items-center justify-center py-12 gap-2 text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" /> Loading DSR…
            </div>
          ) : dsr.data ? (
            <>
              {/* KPI row */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                {[
                  { label: 'Total Collected',  value: fmt(dsr.data.total_collected),          color: 'text-teal-700'   },
                  { label: 'GST Collected',    value: fmt(dsr.data.invoices.total_gst),        color: 'text-slate-700'  },
                  { label: 'Appointments',     value: String(dsr.data.appointments.total),     color: 'text-blue-700'   },
                  { label: 'New Patients',     value: String(dsr.data.new_patients),           color: 'text-purple-700' },
                ].map(k => (
                  <Card key={k.label}>
                    <CardContent className="pt-4 pb-3 text-center">
                      <div className={cn('text-xl font-bold', k.color)}>{k.value}</div>
                      <div className="text-xs text-muted-foreground mt-0.5">{k.label}</div>
                    </CardContent>
                  </Card>
                ))}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {/* Collections */}
                <div>
                  <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-2">Collections by Mode</h3>
                  <div className="rounded-lg border overflow-hidden">
                    <Table>
                      <TableHeader><TableRow>
                        <TableHead>Mode</TableHead>
                        <TableHead className="text-right">Amount</TableHead>
                      </TableRow></TableHeader>
                      <TableBody>
                        {Object.entries(dsr.data.collections)
                          .filter(([, v]) => v > 0)
                          .map(([mode, amount]) => (
                            <TableRow key={mode}>
                              <TableCell className="text-sm">{mode.replace(/_/g, ' ')}</TableCell>
                              <TableCell className="text-right text-sm font-medium">{fmt(amount)}</TableCell>
                            </TableRow>
                          ))}
                        <TableRow className="bg-muted/50 font-semibold">
                          <TableCell>Total</TableCell>
                          <TableCell className="text-right text-teal-700">{fmt(dsr.data.total_collected)}</TableCell>
                        </TableRow>
                      </TableBody>
                    </Table>
                  </div>
                </div>

                {/* Invoice summary */}
                <div>
                  <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-2">Invoice Summary</h3>
                  <div className="rounded-lg border overflow-hidden">
                    <Table>
                      <TableBody>
                        {[
                          ['Subtotal',    fmt(dsr.data.invoices.subtotal)],
                          ['Discount',    fmt(dsr.data.invoices.discount)],
                          ['CGST',        fmt(dsr.data.invoices.cgst)],
                          ['SGST',        fmt(dsr.data.invoices.sgst)],
                          ['Grand Total', fmt(dsr.data.invoices.grand_total)],
                          ['Outstanding', fmt(dsr.data.invoices.outstanding)],
                        ].map(([label, val]) => (
                          <TableRow key={label as string}>
                            <TableCell className="text-sm">{label}</TableCell>
                            <TableCell className={cn('text-right text-sm',
                              label === 'Grand Total' ? 'font-bold' :
                              label === 'Outstanding' ? 'text-amber-700' : ''
                            )}>{val}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                </div>
              </div>

              {/* GST rate breakdown */}
              {Object.keys(dsr.data.gst_by_rate).length > 0 && (
                <div>
                  <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-2">GST Rate-wise Breakdown</h3>
                  <div className="rounded-lg border overflow-hidden">
                    <Table>
                      <TableHeader><TableRow>
                        <TableHead>Rate</TableHead>
                        <TableHead className="text-right">Taxable</TableHead>
                        <TableHead className="text-right">CGST</TableHead>
                        <TableHead className="text-right">SGST</TableHead>
                      </TableRow></TableHeader>
                      <TableBody>
                        {Object.entries(dsr.data.gst_by_rate).map(([rate, vals]) => (
                          <TableRow key={rate}>
                            <TableCell className="text-sm">{parseFloat(rate).toFixed(0)}%</TableCell>
                            <TableCell className="text-right text-sm">{fmt(vals.taxable)}</TableCell>
                            <TableCell className="text-right text-sm">{fmt(vals.cgst)}</TableCell>
                            <TableCell className="text-right text-sm">{fmt(vals.sgst)}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                </div>
              )}
            </>
          ) : null}
        </TabsContent>

        {/* ── P&L tab ────────────────────────────────────────────────────── */}
        <TabsContent value="pl" className="mt-4 space-y-4">
          <div className="flex items-center gap-3 flex-wrap">
            <div className="flex items-center gap-2">
              <Label className="text-xs">From</Label>
              <Input type="date" value={plFrom} onChange={e => setPlFrom(e.target.value)} className="w-36 h-8" />
            </div>
            <div className="flex items-center gap-2">
              <Label className="text-xs">To</Label>
              <Input type="date" value={plTo} onChange={e => setPlTo(e.target.value)} className="w-36 h-8" />
            </div>
          </div>

          {pl.data && (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                {[
                  { label: 'Net Revenue (ex-GST)', value: fmt(pl.data.net_revenue),    color: 'text-teal-700'  },
                  { label: 'COGS (GRN value)',      value: fmt(pl.data.cogs),           color: 'text-slate-700' },
                  { label: 'Gross Profit',          value: fmt(pl.data.gross_profit),   color: pl.data.gross_profit >= 0 ? 'text-emerald-700' : 'text-red-700' },
                  { label: 'Gross Margin',          value: `${pl.data.gross_margin_pct}%`, color: 'text-blue-700' },
                ].map(k => (
                  <Card key={k.label}>
                    <CardContent className="pt-4 pb-3 text-center">
                      <div className={cn('text-xl font-bold', k.color)}>{k.value}</div>
                      <div className="text-xs text-muted-foreground mt-0.5">{k.label}</div>
                    </CardContent>
                  </Card>
                ))}
              </div>

              {/* Waterfall */}
              <Card>
                <CardContent className="pt-4">
                  <div className="space-y-2">
                    {[
                      { label: 'Gross Revenue',           value: pl.data.total_revenue,   indent: false, bold: false },
                      { label: '  Less: Discount',        value: -pl.data.total_discount, indent: true,  bold: false },
                      { label: '  Less: GST',             value: -pl.data.total_gst,      indent: true,  bold: false },
                      { label: 'Net Revenue (ex-GST)',     value: pl.data.net_revenue,     indent: false, bold: true  },
                      { label: '  Less: COGS',            value: -pl.data.cogs,           indent: true,  bold: false },
                      { label: 'Gross Profit',            value: pl.data.gross_profit,    indent: false, bold: true  },
                    ].map((row, i) => (
                      <div key={i} className={cn(
                        'flex justify-between text-sm',
                        row.indent ? 'pl-4 text-muted-foreground' : '',
                        row.bold   ? 'font-semibold border-t pt-2' : '',
                      )}>
                        <span>{row.label}</span>
                        <span className={row.value < 0 ? 'text-red-600' : row.bold ? 'text-teal-700' : ''}>
                          {row.value < 0 ? `(${fmt(-row.value)})` : fmt(row.value)}
                        </span>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>

              {/* Monthly breakdown */}
              {Object.keys(pl.data.monthly).length > 1 && (
                <div>
                  <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide mb-2">Monthly Breakdown</h3>
                  <div className="rounded-lg border overflow-hidden">
                    <Table>
                      <TableHeader><TableRow>
                        <TableHead>Month</TableHead>
                        <TableHead className="text-right">Revenue</TableHead>
                        <TableHead className="text-right">GST</TableHead>
                        <TableHead className="text-right">Invoices</TableHead>
                      </TableRow></TableHeader>
                      <TableBody>
                        {Object.entries(pl.data.monthly).map(([ym, row]) => (
                          <TableRow key={ym}>
                            <TableCell className="text-sm">{ym}</TableCell>
                            <TableCell className="text-right text-sm">{fmt(row.revenue)}</TableCell>
                            <TableCell className="text-right text-sm">{fmt(row.gst)}</TableCell>
                            <TableCell className="text-right text-sm">{row.invoices}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                </div>
              )}
            </>
          )}
        </TabsContent>

        {/* ── GST Summary tab ────────────────────────────────────────────── */}
        <TabsContent value="gst" className="mt-4 space-y-4">
          <div className="flex items-center gap-3">
            <Label className="text-xs">Year</Label>
            <Input type="number" value={gstYear} onChange={e => setGstYear(Number(e.target.value))} className="w-24 h-8" />
            <Label className="text-xs">Month</Label>
            <Select value={String(gstMonth)} onValueChange={v => setGstMonth(Number(v))}>
              <SelectTrigger className="w-36 h-8"><SelectValue /></SelectTrigger>
              <SelectContent>
                {Array.from({length:12},(_,i)=>i+1).map(m => (
                  <SelectItem key={m} value={String(m)}>
                    {new Date(2024, m-1).toLocaleString('default',{month:'long'})}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {gst.data && (
            <>
              <div className="text-sm text-muted-foreground">
                {gst.data.period} · {gst.data.invoice_count} invoices
              </div>
              <div className="rounded-lg border overflow-hidden">
                <Table>
                  <TableHeader><TableRow>
                    <TableHead>GST Rate</TableHead>
                    <TableHead className="text-right">Taxable Value</TableHead>
                    <TableHead className="text-right">CGST</TableHead>
                    <TableHead className="text-right">SGST</TableHead>
                    <TableHead className="text-right">IGST</TableHead>
                    <TableHead className="text-right">Total GST</TableHead>
                  </TableRow></TableHeader>
                  <TableBody>
                    {gst.data.by_rate.map(row => (
                      <TableRow key={row.rate}>
                        <TableCell className="text-sm font-medium">{row.rate}%</TableCell>
                        <TableCell className="text-right text-sm">{fmt(row.taxable)}</TableCell>
                        <TableCell className="text-right text-sm">{fmt(row.cgst)}</TableCell>
                        <TableCell className="text-right text-sm">{fmt(row.sgst)}</TableCell>
                        <TableCell className="text-right text-sm">{fmt(row.igst)}</TableCell>
                        <TableCell className="text-right text-sm font-medium">{fmt(row.cgst + row.sgst + row.igst)}</TableCell>
                      </TableRow>
                    ))}
                    <TableRow className="bg-muted/50 font-semibold">
                      <TableCell>Total</TableCell>
                      <TableCell className="text-right">{fmt(gst.data.totals.taxable)}</TableCell>
                      <TableCell className="text-right">{fmt(gst.data.totals.cgst)}</TableCell>
                      <TableCell className="text-right">{fmt(gst.data.totals.sgst)}</TableCell>
                      <TableCell className="text-right">{fmt(gst.data.totals.igst)}</TableCell>
                      <TableCell className="text-right text-teal-700">{fmt(gst.data.totals.total_gst)}</TableCell>
                    </TableRow>
                  </TableBody>
                </Table>
              </div>
            </>
          )}
        </TabsContent>

        {/* ── Journals tab ───────────────────────────────────────────────── */}
        <TabsContent value="journals" className="mt-4 space-y-3">
          <div className="flex justify-end">
            <Button size="sm" onClick={() => setJournalDialog(true)}
              className="bg-teal-600 hover:bg-teal-700 text-white gap-1.5">
              <Plus className="h-4 w-4" /> New Journal Entry
            </Button>
          </div>
          <div className="rounded-lg border overflow-hidden">
            <Table>
              <TableHeader><TableRow>
                <TableHead>Entry #</TableHead>
                <TableHead>Date</TableHead>
                <TableHead>Description</TableHead>
                <TableHead>Type</TableHead>
                <TableHead className="text-right">Amount</TableHead>
                <TableHead>Balanced</TableHead>
              </TableRow></TableHeader>
              <TableBody>
                {(journals.data ?? []).map(je => (
                  <TableRow key={je.id}>
                    <TableCell className="font-mono text-xs">{je.entry_number}</TableCell>
                    <TableCell className="text-xs">{je.entry_date}</TableCell>
                    <TableCell className="text-sm">{je.description}</TableCell>
                    <TableCell>
                      <Badge className="text-[10px] bg-slate-100 text-slate-700">
                        {je.entry_type}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-right text-sm">{fmt(je.total_debit)}</TableCell>
                    <TableCell>
                      {je.is_balanced
                        ? <CheckCircle className="h-4 w-4 text-emerald-600" />
                        : <XCircle     className="h-4 w-4 text-red-500" />}
                    </TableCell>
                  </TableRow>
                ))}
                {!journals.data?.length && (
                  <TableRow><TableCell colSpan={6} className="text-center text-muted-foreground py-8">
                    No journal entries yet
                  </TableCell></TableRow>
                )}
              </TableBody>
            </Table>
          </div>
        </TabsContent>
      </Tabs>

      {/* ── Journal Entry Dialog ─────────────────────────────────────────── */}
      <Dialog open={journalDialog} onOpenChange={setJournalDialog}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader><DialogTitle>New Journal Entry</DialogTitle></DialogHeader>
          <div className="space-y-3 py-2">
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label className="text-xs">Date *</Label>
                <Input type="date" value={jDate} onChange={e => setJDate(e.target.value)} className="h-8" />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Description *</Label>
                <Input value={jDesc} onChange={e => setJDesc(e.target.value)} placeholder="e.g. Monthly closing entry" />
              </div>
            </div>

            {/* Lines */}
            <div className="space-y-2">
              <div className="grid grid-cols-[1fr_90px_90px_1fr_24px] gap-1.5 text-[10px] text-muted-foreground uppercase px-1">
                <span>Account</span><span>Debit</span><span>Credit</span><span>Note</span><span />
              </div>
              {jLines.map((line, i) => (
                <div key={i} className="grid grid-cols-[1fr_90px_90px_1fr_24px] gap-1.5">
                  <Select value={line.account_code} onValueChange={v => {
                    const l = [...jLines]; l[i] = { ...l[i], account_code: v }; setJLines(l)
                  }}>
                    <SelectTrigger className="h-8 text-xs"><SelectValue placeholder="Account" /></SelectTrigger>
                    <SelectContent>
                      {(coa.data ?? []).map(a => (
                        <SelectItem key={a.code} value={a.code} className="text-xs">
                          {a.code} — {a.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <Input type="number" min={0} placeholder="0.00" value={line.debit}
                    onChange={e => { const l = [...jLines]; l[i] = { ...l[i], debit: e.target.value, credit: '' }; setJLines(l) }}
                    className="h-8 text-xs" />
                  <Input type="number" min={0} placeholder="0.00" value={line.credit}
                    onChange={e => { const l = [...jLines]; l[i] = { ...l[i], credit: e.target.value, debit: '' }; setJLines(l) }}
                    className="h-8 text-xs" />
                  <Input placeholder="Note" value={line.description}
                    onChange={e => { const l = [...jLines]; l[i] = { ...l[i], description: e.target.value }; setJLines(l) }}
                    className="h-8 text-xs" />
                  <button onClick={() => setJLines(l => l.filter((_, j) => j !== i))}
                    className="text-muted-foreground hover:text-red-500">
                    <X className="h-4 w-4" />
                  </button>
                </div>
              ))}
              <Button size="sm" variant="ghost" className="text-xs gap-1"
                onClick={() => setJLines(l => [...l, { account_code: '', debit: '', credit: '', description: '' }])}>
                <Plus className="h-3 w-3" /> Add Line
              </Button>
            </div>

            {/* Balance check */}
            <div className={cn('text-xs font-medium', isBalanced ? 'text-emerald-700' : 'text-amber-700')}>
              Dr {fmt(totalDebit)} = Cr {fmt(totalCredit)}{' '}
              {isBalanced ? '✓ Balanced' : `— difference: ${fmt(Math.abs(totalDebit - totalCredit))}`}
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setJournalDialog(false)}>Cancel</Button>
            <Button onClick={() => createJournal.mutate()}
              disabled={!jDesc || jLines.length < 2 || !isBalanced || createJournal.isPending}
              className="bg-teal-600 hover:bg-teal-700 text-white">
              {createJournal.isPending ? 'Saving…' : 'Save Entry'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
