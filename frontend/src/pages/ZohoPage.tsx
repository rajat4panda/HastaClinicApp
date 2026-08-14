/**
 * ZohoPage — Step 15
 * Zoho Books integration settings:
 *   - Connection status card
 *   - Setup instructions (if not connected)
 *   - Manual sync controls (contact / invoice / payment by ID)
 *   - Sync log table with status badges
 *   - Retry failed button
 */
import { useState } from 'react'
import { format, parseISO } from 'date-fns'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  RefreshCw, CheckCircle2, XCircle, AlertCircle,
  Loader2, Send, RotateCcw, ExternalLink,
} from 'lucide-react'
import axios from '@/lib/axios'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

// ── Types ─────────────────────────────────────────────────────────────────────

interface ZohoStatus {
  configured:         boolean
  connected:          boolean
  message?:           string
  organization_name?: string
  organization_id?:   string
  country?:           string
  currency?:          string
}

interface SyncLog {
  id:            number
  entity_type:   string
  entity_id:     string
  zoho_id?:      string
  status:        string
  attempt_count: number
  last_error?:   string
  synced_at?:    string
  updated_at?:   string
}

const STATUS_STYLES: Record<string, string> = {
  SUCCESS: 'bg-emerald-100 text-emerald-800',
  FAILED:  'bg-red-100    text-red-800',
  RETRY:   'bg-amber-100  text-amber-800',
  PENDING: 'bg-slate-100  text-slate-600',
  SKIPPED: 'bg-blue-100   text-blue-700',
}

const ENTITY_STYLES: Record<string, string> = {
  CONTACT: 'bg-purple-100 text-purple-800',
  INVOICE: 'bg-teal-100   text-teal-800',
  PAYMENT: 'bg-green-100  text-green-800',
  CREDIT:  'bg-orange-100 text-orange-800',
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function ZohoPage() {
  const qc = useQueryClient()

  // Manual sync state
  const [syncType,  setSyncType]  = useState('invoice')
  const [syncId,    setSyncId]    = useState('')

  const status = useQuery<ZohoStatus>({
    queryKey: ['zoho-status'],
    queryFn:  () => axios.get('/zoho/status').then(r => r.data),
    refetchInterval: 60_000,
  })

  const logs = useQuery<SyncLog[]>({
    queryKey: ['zoho-logs'],
    queryFn:  () => axios.get('/zoho/logs', { params: { limit: 100 } }).then(r => r.data),
  })

  const manualSync = useMutation({
    mutationFn: () => {
      if (!syncId.trim()) throw new Error('ID required')
      return axios.post(`/zoho/sync/${syncType}/${syncId.trim()}`).then(r => r.data)
    },
    onSuccess: (result) => {
      qc.invalidateQueries({ queryKey: ['zoho-logs'] })
      toast({
        title: result.status === 'SUCCESS' ? 'Synced successfully' : `Sync status: ${result.status}`,
        description: result.zoho_id ? `Zoho ID: ${result.zoho_id}` : result.error,
        variant: result.status === 'SUCCESS' ? 'default' : 'destructive',
      })
    },
    onError: (e: any) => toast({ title: e?.response?.data?.detail ?? 'Sync failed', variant: 'destructive' }),
  })

  const retryAll = useMutation({
    mutationFn: () => axios.post('/zoho/sync/retry').then(r => r.data),
    onSuccess: (result) => {
      qc.invalidateQueries({ queryKey: ['zoho-logs'] })
      toast({ title: `Retry complete — ${result.succeeded} succeeded, ${result.failed} failed` })
    },
  })

  const s = status.data
  const failedCount = (logs.data ?? []).filter(l => l.status === 'RETRY' || l.status === 'FAILED').length

  return (
    <div className="flex flex-col h-full gap-6 p-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Zoho Books</h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            2-way sync with Zoho Books — contacts, invoices, payments
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => {
          status.refetch(); logs.refetch()
        }} className="gap-1.5">
          <RefreshCw className="h-4 w-4" /> Refresh
        </Button>
      </div>

      {/* ── Connection card ─────────────────────────────────────────────── */}
      <Card className={cn('border-2', s?.connected ? 'border-emerald-200 bg-emerald-50/30' : 'border-slate-200')}>
        <CardContent className="pt-5">
          {status.isLoading ? (
            <div className="flex items-center gap-2 text-muted-foreground text-sm">
              <Loader2 className="h-4 w-4 animate-spin" /> Checking connection…
            </div>
          ) : (
            <div className="flex items-start gap-4">
              <div className={cn(
                'p-2.5 rounded-xl shrink-0',
                s?.connected ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500',
              )}>
                {s?.connected
                  ? <CheckCircle2 className="h-6 w-6" />
                  : <XCircle      className="h-6 w-6" />}
              </div>
              <div className="flex-1">
                <div className="font-semibold text-sm">
                  {s?.connected ? 'Connected to Zoho Books' : 'Not connected'}
                </div>
                {s?.connected && s.organization_name && (
                  <div className="text-sm text-muted-foreground mt-0.5">
                    {s.organization_name}
                    {s.currency && ` · ${s.currency}`}
                    {s.country && ` · ${s.country}`}
                  </div>
                )}
                {s?.message && (
                  <div className="text-sm text-muted-foreground mt-0.5">{s.message}</div>
                )}
              </div>
            </div>
          )}

          {/* Setup instructions */}
          {s && !s.connected && (
            <div className="mt-4 rounded-lg bg-white border p-4 space-y-3">
              <p className="text-xs font-medium text-slate-700">
                Add the following to your <code className="bg-slate-100 px-1 rounded">.env</code> and restart the backend:
              </p>
              <pre className="text-xs bg-slate-50 border rounded p-3 overflow-x-auto text-slate-600">{`# Zoho Books (India)
ZOHO_CLIENT_ID=your_client_id
ZOHO_CLIENT_SECRET=your_client_secret
ZOHO_REFRESH_TOKEN=your_refresh_token
ZOHO_ORGANIZATION_ID=your_org_id`}</pre>
              <p className="text-xs text-muted-foreground">
                Generate credentials at{' '}
                <a href="https://api-console.zoho.in" target="_blank" rel="noreferrer"
                  className="text-teal-600 hover:underline inline-flex items-center gap-0.5">
                  api-console.zoho.in <ExternalLink className="h-3 w-3" />
                </a>
                {' '}using the Server-based Application type with scope{' '}
                <code className="bg-slate-100 px-0.5 rounded">ZohoBooks.fullaccess.all</code>.
              </p>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        {/* ── Manual sync ─────────────────────────────────────────────────── */}
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium flex items-center gap-2">
              <Send className="h-4 w-4 text-teal-600" />
              Manual Sync
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="space-y-1">
              <Label className="text-xs">Entity type</Label>
              <Select value={syncType} onValueChange={setSyncType}>
                <SelectTrigger className="h-8"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="contact">Contact (patient ID)</SelectItem>
                  <SelectItem value="invoice">Invoice (invoice ID)</SelectItem>
                  <SelectItem value="payment">Payment (payment ID)</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label className="text-xs">UUID</Label>
              <Input
                value={syncId}
                onChange={e => setSyncId(e.target.value)}
                placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
                className="font-mono text-xs h-8"
              />
            </div>
            <Button
              onClick={() => manualSync.mutate()}
              disabled={!syncId.trim() || !s?.connected || manualSync.isPending}
              className="w-full bg-teal-600 hover:bg-teal-700 text-white gap-2"
              size="sm"
            >
              {manualSync.isPending
                ? <><Loader2 className="h-3.5 w-3.5 animate-spin" /> Syncing…</>
                : <><Send className="h-3.5 w-3.5" /> Sync Now</>}
            </Button>
          </CardContent>
        </Card>

        {/* ── Retry failed ──────────────────────────────────────────────── */}
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium flex items-center gap-2">
              <RotateCcw className="h-4 w-4 text-amber-600" />
              Failed Syncs
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col justify-between h-[calc(100%-52px)]">
            <div>
              {failedCount > 0 ? (
                <div className="flex items-center gap-2">
                  <AlertCircle className="h-4 w-4 text-amber-500 shrink-0" />
                  <span className="text-sm text-amber-700 font-medium">
                    {failedCount} record{failedCount !== 1 ? 's' : ''} pending retry
                  </span>
                </div>
              ) : (
                <div className="flex items-center gap-2 text-emerald-700 text-sm">
                  <CheckCircle2 className="h-4 w-4" />
                  All records synced successfully
                </div>
              )}
              <p className="text-xs text-muted-foreground mt-1">
                Automatic retry runs every 15 minutes via Celery.
                Up to 5 attempts per record.
              </p>
            </div>
            <Button
              onClick={() => retryAll.mutate()}
              disabled={!s?.connected || retryAll.isPending || failedCount === 0}
              variant="outline"
              className="w-full gap-2 mt-4"
              size="sm"
            >
              {retryAll.isPending
                ? <><Loader2 className="h-3.5 w-3.5 animate-spin" /> Retrying…</>
                : <><RotateCcw className="h-3.5 w-3.5" /> Retry All Failed</>}
            </Button>
          </CardContent>
        </Card>
      </div>

      {/* ── Sync log ────────────────────────────────────────────────────────── */}
      <div className="flex-1">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-sm font-medium">Sync Log</h2>
          <Button variant="ghost" size="sm" onClick={() => logs.refetch()}
            className="h-7 text-xs gap-1">
            <RefreshCw className="h-3 w-3" /> Refresh
          </Button>
        </div>
        <div className="rounded-lg border overflow-hidden">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Type</TableHead>
                <TableHead>Local ID</TableHead>
                <TableHead>Zoho ID</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Attempts</TableHead>
                <TableHead>Synced at</TableHead>
                <TableHead>Error</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {logs.isLoading && (
                <TableRow>
                  <TableCell colSpan={7} className="text-center text-muted-foreground py-8">
                    Loading…
                  </TableCell>
                </TableRow>
              )}
              {(logs.data ?? []).map(log => (
                <TableRow key={log.id}>
                  <TableCell>
                    <Badge className={cn('text-[10px]', ENTITY_STYLES[log.entity_type] ?? '')}>
                      {log.entity_type}
                    </Badge>
                  </TableCell>
                  <TableCell className="font-mono text-[10px] text-muted-foreground">
                    {log.entity_id.slice(0, 8)}…
                  </TableCell>
                  <TableCell className="font-mono text-[10px]">
                    {log.zoho_id ?? '—'}
                  </TableCell>
                  <TableCell>
                    <Badge className={cn('text-[10px]', STATUS_STYLES[log.status] ?? '')}>
                      {log.status}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-sm text-center">{log.attempt_count}</TableCell>
                  <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                    {log.synced_at
                      ? format(parseISO(log.synced_at), 'dd MMM HH:mm')
                      : '—'}
                  </TableCell>
                  <TableCell className="text-xs text-red-600 max-w-[200px] truncate"
                    title={log.last_error ?? ''}>
                    {log.last_error?.slice(0, 60) ?? '—'}
                  </TableCell>
                </TableRow>
              ))}
              {!logs.isLoading && !logs.data?.length && (
                <TableRow>
                  <TableCell colSpan={7} className="text-center text-muted-foreground py-8">
                    No sync activity yet — records will appear here once syncing begins.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
      </div>
    </div>
  )
}
