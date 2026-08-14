import { useState, useCallback } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent } from '@/components/ui/card';
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select';
import {
  Sheet, SheetContent, SheetHeader, SheetTitle,
} from '@/components/ui/sheet';
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table';
import {
  Plus, Search, FileText, TrendingUp, Clock, AlertCircle, Loader2,
} from 'lucide-react';
import { useInvoiceList, useInvoiceDetail } from '../hooks/useInvoicing';
import {
  INVOICE_STATUS_CONFIG, formatINR, formatINRCompact,
} from '../utils/invoiceUtils';
import InvoiceDrawer from '../components/InvoiceDrawer';
import InvoiceDetailView from '../components/InvoiceDetailView';
import type { InvoiceFilters, InvoiceStatus, InvoiceSummary } from '../types/invoicing.types';
import { format } from 'date-fns';
import { useDebounce } from '@/hooks/useDebounce';

// ── Stats Card ────────────────────────────────────────────
function StatCard({ label, value, sub, icon: Icon, color }: {
  label: string; value: string; sub?: string;
  icon: React.ElementType; color: string;
}) {
  return (
    <Card className="border-0 shadow-sm">
      <CardContent className="pt-5 pb-4">
        <div className="flex items-start justify-between">
          <div>
            <p className="text-xs text-muted-foreground">{label}</p>
            <p className={`text-xl font-bold mt-0.5 ${color}`}>{value}</p>
            {sub && <p className="text-xs text-muted-foreground mt-0.5">{sub}</p>}
          </div>
          <div className={`p-2 rounded-lg bg-opacity-10 ${color.replace('text-', 'bg-')}/10`}>
            <Icon className={`h-5 w-5 ${color}`} />
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

// ── Invoice Row ───────────────────────────────────────────
function InvoiceRow({
  invoice, selected, onClick,
}: {
  invoice: InvoiceSummary; selected: boolean; onClick: () => void;
}) {
  const cfg = INVOICE_STATUS_CONFIG[invoice.status];
  const pct = invoice.grandTotal > 0
    ? Math.min(100, (invoice.amountPaid / invoice.grandTotal) * 100)
    : 0;

  return (
    <TableRow
      className={`cursor-pointer transition-colors ${selected ? 'bg-teal-50 hover:bg-teal-50' : 'hover:bg-slate-50/80'}`}
      onClick={onClick}
    >
      <TableCell className="font-mono text-xs text-[#048A81]">{invoice.invoiceNumber}</TableCell>
      <TableCell>
        <div className="font-medium text-sm">{invoice.patientName}</div>
        <div className="text-xs text-muted-foreground">{invoice.patientPhone}</div>
      </TableCell>
      <TableCell className="text-xs text-muted-foreground">
        {invoice.doctorName ? `Dr. ${invoice.doctorName}` : '—'}
      </TableCell>
      <TableCell className="text-xs">
        {format(new Date(invoice.invoiceDate), 'dd MMM yyyy')}
      </TableCell>
      <TableCell>
        <Badge className={`text-xs border-0 ${cfg.bg} ${cfg.color}`}>{cfg.label}</Badge>
      </TableCell>
      <TableCell className="text-right font-medium text-sm">
        {formatINR(invoice.grandTotal)}
      </TableCell>
      <TableCell>
        <div className="flex items-center gap-2">
          <div className="flex-1 h-1.5 bg-slate-200 rounded-full overflow-hidden">
            <div
              className={`h-full rounded-full transition-all ${pct === 100 ? 'bg-green-500' : 'bg-[#048A81]'}`}
              style={{ width: `${pct}%` }}
            />
          </div>
          <span className={`text-xs font-medium min-w-[3rem] text-right ${
            invoice.amountDue > 0 ? 'text-red-600' : 'text-green-600'
          }`}>
            {invoice.amountDue > 0 ? `₹${formatINRCompact(invoice.amountDue)}` : '✓'}
          </span>
        </div>
      </TableCell>
    </TableRow>
  );
}

// ── Main Page ─────────────────────────────────────────────
const ALL_STATUSES: { value: InvoiceStatus | 'ALL'; label: string }[] = [
  { value: 'ALL',           label: 'All Statuses' },
  { value: 'DRAFT',         label: 'Draft' },
  { value: 'FINALIZED',     label: 'Finalized' },
  { value: 'PARTIALLY_PAID',label: 'Partial' },
  { value: 'PAID',          label: 'Paid' },
  { value: 'CANCELLED',     label: 'Cancelled' },
];

export default function InvoicesPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [showCreate, setShowCreate]     = useState(false);
  const [selectedId, setSelectedId]     = useState<number | null>(
    searchParams.get('invoiceId') ? Number(searchParams.get('invoiceId')) : null
  );

  const [search,    setSearch]    = useState('');
  const [status,    setStatus]    = useState<InvoiceStatus | 'ALL'>('ALL');
  const [dateFrom,  setDateFrom]  = useState('');
  const [dateTo,    setDateTo]    = useState('');
  const [page,      setPage]      = useState(0);

  const debouncedSearch = useDebounce(search, 400);

  const filters: InvoiceFilters = {
    ...(debouncedSearch ? { search: debouncedSearch } : {}),
    ...(status !== 'ALL' ? { status } : {}),
    ...(dateFrom ? { dateFrom } : {}),
    ...(dateTo   ? { dateTo }   : {}),
    page,
    size: 20,
  };

  const { data: listData, isLoading } = useInvoiceList(filters);
  const { data: selectedInvoice, isLoading: loadingDetail } = useInvoiceDetail(
    selectedId ?? undefined
  );

  const invoices    = listData?.content ?? [];
  const totalPages  = listData?.totalPages ?? 0;
  const totalItems  = listData?.totalElements ?? 0;

  // Inline stats from page data
  const totalAmt    = invoices.reduce((s, i) => s + i.grandTotal, 0);
  const totalPaid   = invoices.reduce((s, i) => s + i.amountPaid, 0);
  const totalDue    = invoices.reduce((s, i) => s + i.amountDue, 0);
  const draftCt     = invoices.filter(i => i.status === 'DRAFT').length;

  const handleSelect = useCallback((id: number) => {
    setSelectedId(id);
    setSearchParams(p => { p.set('invoiceId', String(id)); return p; });
  }, [setSearchParams]);

  return (
    <div className="flex flex-col h-full bg-slate-50/50">
      {/* Page header */}
      <div className="flex items-center justify-between px-6 py-4 bg-white border-b">
        <div>
          <h1 className="text-xl font-bold text-[#2E4057]">Invoices</h1>
          <p className="text-xs text-muted-foreground mt-0.5">GST-compliant billing & payment collection</p>
        </div>
        <Button
          onClick={() => setShowCreate(true)}
          className="bg-[#048A81] hover:bg-[#048A81]/90"
        >
          <Plus className="h-4 w-4 mr-2" /> New Invoice
        </Button>
      </div>

      {/* Stats row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 px-6 py-4">
        <StatCard label="Total Invoiced" value={formatINRCompact(totalAmt)}
          sub={`${totalItems} invoices`} icon={FileText} color="text-[#2E4057]" />
        <StatCard label="Collected" value={formatINRCompact(totalPaid)}
          icon={TrendingUp} color="text-green-600" />
        <StatCard label="Outstanding" value={formatINRCompact(totalDue)}
          icon={AlertCircle} color="text-red-600" />
        <StatCard label="Drafts" value={String(draftCt)}
          sub="pending finalization" icon={Clock} color="text-amber-600" />
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3 px-6 pb-3">
        <div className="relative flex-1 min-w-[200px] max-w-xs">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
          <Input
            className="pl-9 h-9"
            placeholder="Invoice #, patient name…"
            value={search}
            onChange={e => { setSearch(e.target.value); setPage(0); }}
          />
        </div>
        <Select value={status} onValueChange={v => { setStatus(v as any); setPage(0); }}>
          <SelectTrigger className="h-9 w-40"><SelectValue /></SelectTrigger>
          <SelectContent>
            {ALL_STATUSES.map(s => <SelectItem key={s.value} value={s.value}>{s.label}</SelectItem>)}
          </SelectContent>
        </Select>
        <Input type="date" className="h-9 w-36" value={dateFrom}
          onChange={e => { setDateFrom(e.target.value); setPage(0); }} placeholder="From" />
        <Input type="date" className="h-9 w-36" value={dateTo}
          onChange={e => { setDateTo(e.target.value); setPage(0); }} placeholder="To" />
        {(search || status !== 'ALL' || dateFrom || dateTo) && (
          <Button variant="ghost" size="sm" className="h-9 text-muted-foreground"
            onClick={() => { setSearch(''); setStatus('ALL'); setDateFrom(''); setDateTo(''); setPage(0); }}>
            Clear
          </Button>
        )}
      </div>

      {/* Table */}
      <div className="flex-1 overflow-auto px-6 pb-4">
        <div className="rounded-lg border bg-white overflow-hidden">
          <Table>
            <TableHeader>
              <TableRow className="bg-slate-50/80">
                <TableHead className="text-xs font-semibold w-36">Invoice #</TableHead>
                <TableHead className="text-xs font-semibold">Patient</TableHead>
                <TableHead className="text-xs font-semibold">Doctor</TableHead>
                <TableHead className="text-xs font-semibold">Date</TableHead>
                <TableHead className="text-xs font-semibold">Status</TableHead>
                <TableHead className="text-xs font-semibold text-right">Amount</TableHead>
                <TableHead className="text-xs font-semibold w-40">Payment</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {isLoading && (
                <TableRow>
                  <TableCell colSpan={7} className="py-16 text-center">
                    <Loader2 className="h-6 w-6 animate-spin text-[#048A81] mx-auto" />
                  </TableCell>
                </TableRow>
              )}
              {!isLoading && invoices.length === 0 && (
                <TableRow>
                  <TableCell colSpan={7} className="py-16 text-center text-sm text-muted-foreground">
                    <FileText className="h-10 w-10 mx-auto mb-3 text-muted-foreground/30" />
                    No invoices found
                  </TableCell>
                </TableRow>
              )}
              {invoices.map(inv => (
                <InvoiceRow
                  key={inv.invoiceId}
                  invoice={inv}
                  selected={selectedId === inv.invoiceId}
                  onClick={() => handleSelect(inv.invoiceId)}
                />
              ))}
            </TableBody>
          </Table>
        </div>

        {/* Pagination */}
        {totalPages > 1 && (
          <div className="flex items-center justify-between mt-3 text-sm text-muted-foreground">
            <span>{totalItems} invoice(s)</span>
            <div className="flex items-center gap-2">
              <Button size="sm" variant="outline" disabled={page === 0}
                onClick={() => setPage(p => p - 1)}>Previous</Button>
              <span>Page {page + 1} of {totalPages}</span>
              <Button size="sm" variant="outline" disabled={page >= totalPages - 1}
                onClick={() => setPage(p => p + 1)}>Next</Button>
            </div>
          </div>
        )}
      </div>

      {/* Create Invoice Drawer */}
      <InvoiceDrawer
        open={showCreate}
        onClose={() => setShowCreate(false)}
        branchId={1} // TODO: get from auth context
        onCreated={(inv) => { setSelectedId(inv.invoiceId); setShowCreate(false); }}
      />

      {/* Invoice Detail Side Sheet */}
      <Sheet open={!!selectedId} onOpenChange={v => { if (!v) { setSelectedId(null); setSearchParams(p => { p.delete('invoiceId'); return p; }); } }}>
        <SheetContent className="w-full sm:max-w-3xl overflow-y-auto p-0" side="right">
          <SheetHeader className="px-6 py-4 border-b sticky top-0 bg-white z-10">
            <SheetTitle className="text-[#2E4057]">Invoice Detail</SheetTitle>
          </SheetHeader>
          <div className="p-4">
            {loadingDetail && (
              <div className="flex items-center justify-center py-20">
                <Loader2 className="h-8 w-8 animate-spin text-[#048A81]" />
              </div>
            )}
            {selectedInvoice && !loadingDetail && (
              <InvoiceDetailView invoice={selectedInvoice} />
            )}
          </div>
        </SheetContent>
      </Sheet>
    </div>
  );
}
