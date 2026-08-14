/**
 * CommsPage — Communications settings
 * Channel health · Test send · Message log.  Branch Manager / Super Admin only.
 *
 * S30 redesign: restructured the test-send panel (recipient + message body now
 * have full-width fields — the message field was previously declared in state
 * but never rendered), made the .env setup block collapsible with copy-to-
 * clipboard, and tightened the status cards + send log to platform standards.
 */
import { useState } from 'react'
import { useQuery, useMutation } from '@tanstack/react-query'
import { format, parseISO } from 'date-fns'
import {
  MessageSquare, Mail, Phone, CheckCircle2, XCircle,
  Send, Loader2, RefreshCw, ChevronDown, Copy, Check, AlertTriangle,
} from 'lucide-react'
import axios from '@/lib/axios'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Label } from '@/components/ui/label'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select'
import {
  Collapsible, CollapsibleContent, CollapsibleTrigger,
} from '@/components/ui/collapsible'
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

// ── Types ─────────────────────────────────────────────────────────────────────

interface ChannelStatus {
  configured:       boolean
  phone_number_id?: string | null
  from_number?:     string | null
  from_email?:      string | null
}
interface CommsHealth {
  whatsapp: ChannelStatus
  sms:      ChannelStatus
  email:    ChannelStatus
}
interface LogEntry {
  ts:      string
  event:   string
  channel: string
  success: boolean
  to:      string | null
  msg_id:  string | null
  error:   string | null
}
type ChannelKey = 'whatsapp' | 'sms' | 'email'

const CHANNEL_META: Record<ChannelKey, { label: string; icon: React.ReactNode }> = {
  whatsapp: { label: 'WhatsApp', icon: <MessageSquare className="h-5 w-5" /> },
  sms:      { label: 'SMS',      icon: <Phone className="h-5 w-5" /> },
  email:    { label: 'Email',    icon: <Mail className="h-5 w-5" /> },
}

const ENV_TEMPLATE = `# WhatsApp Business Cloud API (Meta)
WABA_TOKEN=your_permanent_access_token
WABA_PHONE_NUMBER_ID=your_phone_number_id
WABA_VERIFY_TOKEN=your_random_webhook_secret

# Twilio SMS (optional fallback)
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=your_auth_token
TWILIO_FROM_NUMBER=+1XXXXXXXXXX

# SendGrid email
SENDGRID_API_KEY=SG.xxxxxxxxxxxxx
SENDGRID_FROM_EMAIL=noreply@yourclinic.com`

// ── Channel status card ───────────────────────────────────────────────────────

function ChannelCard({
  name, icon, status, detail,
}: {
  name: string
  icon: React.ReactNode
  status: ChannelStatus
  detail: string | null | undefined
}) {
  const ok = status.configured
  return (
    <Card className={cn(
      'border transition-colors',
      ok ? 'border-emerald-200 bg-emerald-50/50' : 'border-slate-200',
    )}>
      <CardContent className="p-4 flex items-start gap-3">
        <div className={cn(
          'p-2.5 rounded-xl shrink-0',
          ok ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500',
        )}>
          {icon}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium text-sm text-slate-900 truncate">{name}</span>
            <span className={cn(
              'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium shrink-0',
              ok ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500',
            )}>
              {ok
                ? <><CheckCircle2 className="h-3 w-3" /> Active</>
                : <><XCircle className="h-3 w-3" /> Not set up</>}
            </span>
          </div>
          <div className="text-xs text-muted-foreground mt-1 truncate">
            {ok ? (detail ?? 'Configured') : 'Add credentials to your .env file'}
          </div>
        </div>
      </CardContent>
    </Card>
  )
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function CommsPage() {
  const [testChannel, setTestChannel] = useState<ChannelKey>('whatsapp')
  const [testTo,      setTestTo]      = useState('')
  const [testMsg,     setTestMsg]     = useState('This is a test message from HASTA Clinic.')
  const [copied,      setCopied]      = useState(false)

  const health = useQuery<CommsHealth>({
    queryKey: ['comms-health'],
    queryFn:  () => axios.get('/comms/health').then(r => r.data),
    refetchInterval: 30_000,
  })

  const log = useQuery<LogEntry[]>({
    queryKey: ['comms-log'],
    queryFn:  () => axios.get('/comms/log', { params: { limit: 50 } }).then(r => r.data),
  })

  const testSend = useMutation({
    mutationFn: () =>
      axios.post('/comms/test', {
        channel: testChannel,
        to:      testTo.trim(),
        message: testMsg,
      }).then(r => r.data),
    onSuccess: (result) => {
      if (result.success) {
        toast({ title: `Test ${CHANNEL_META[testChannel].label} message sent` })
      } else {
        toast({ title: `Send failed: ${result.error}`, variant: 'destructive' })
      }
      log.refetch()
    },
    onError: () => toast({ title: 'Request failed', variant: 'destructive' }),
  })

  const h = health.data
  const nothingConfigured =
    !!h && !h.whatsapp.configured && !h.sms.configured && !h.email.configured
  const selectedConfigured = h ? h[testChannel].configured : true
  const isEmail = testChannel === 'email'

  const copyEnv = async () => {
    try {
      await navigator.clipboard.writeText(ENV_TEMPLATE)
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {
      toast({ title: 'Could not copy to clipboard', variant: 'destructive' })
    }
  }

  return (
    <div className="flex flex-col h-full gap-6 p-6">
      {/* ── Header ───────────────────────────────────────────────────────── */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Communications</h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            Channel health · Test send · Message log
          </p>
        </div>
        <Button
          variant="outline" size="sm"
          onClick={() => { health.refetch(); log.refetch() }}
          className="gap-1.5"
        >
          <RefreshCw className="h-4 w-4" /> Refresh
        </Button>
      </div>

      {/* ── Channel status ───────────────────────────────────────────────── */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <ChannelCard
          name="WhatsApp (WABA)"
          icon={CHANNEL_META.whatsapp.icon}
          status={h?.whatsapp ?? { configured: false }}
          detail={h?.whatsapp.phone_number_id ? `Phone ID · ${h.whatsapp.phone_number_id}` : null}
        />
        <ChannelCard
          name="SMS (Twilio)"
          icon={CHANNEL_META.sms.icon}
          status={h?.sms ?? { configured: false }}
          detail={h?.sms.from_number ? `From · ${h.sms.from_number}` : null}
        />
        <ChannelCard
          name="Email (SendGrid)"
          icon={CHANNEL_META.email.icon}
          status={h?.email ?? { configured: false }}
          detail={h?.email.from_email ? `From · ${h.email.from_email}` : null}
        />
      </div>

      {/* ── Setup instructions (only when nothing configured) ────────────── */}
      {nothingConfigured && (
        <Collapsible defaultOpen>
          <Card className="border-amber-200 bg-amber-50/60">
            <CollapsibleTrigger className="w-full text-left">
              <CardContent className="p-4 flex items-center gap-3">
                <div className="p-2 rounded-lg bg-amber-100 text-amber-700 shrink-0">
                  <AlertTriangle className="h-4 w-4" />
                </div>
                <div className="flex-1">
                  <p className="text-sm font-medium text-amber-900">No channels configured yet</p>
                  <p className="text-xs text-amber-700 mt-0.5">
                    Add credentials to your <code className="bg-amber-100 px-1 rounded">.env</code> file, then restart the backend.
                  </p>
                </div>
                <ChevronDown className="h-4 w-4 text-amber-700 shrink-0" />
              </CardContent>
            </CollapsibleTrigger>
            <CollapsibleContent>
              <div className="px-4 pb-4">
                <div className="relative">
                  <Button
                    type="button" variant="outline" size="sm"
                    onClick={copyEnv}
                    className="absolute right-2 top-2 h-7 gap-1.5 bg-white text-xs"
                  >
                    {copied
                      ? <><Check className="h-3 w-3 text-emerald-600" /> Copied</>
                      : <><Copy className="h-3 w-3" /> Copy</>}
                  </Button>
                  <pre className="text-xs bg-white border border-amber-200 rounded-lg p-3 pr-20 overflow-x-auto max-h-72 overflow-y-auto text-slate-700 leading-relaxed">
                    {ENV_TEMPLATE}
                  </pre>
                </div>
              </div>
            </CollapsibleContent>
          </Card>
        </Collapsible>
      )}

      {/* ── Test send ────────────────────────────────────────────────────── */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm font-medium flex items-center gap-2">
            <Send className="h-4 w-4 text-teal-600" />
            Send a test message
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="space-y-1.5">
              <Label className="text-xs font-medium">Channel</Label>
              <Select value={testChannel} onValueChange={(v) => setTestChannel(v as ChannelKey)}>
                <SelectTrigger className="h-10"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="whatsapp">WhatsApp</SelectItem>
                  <SelectItem value="sms">SMS</SelectItem>
                  <SelectItem value="email">Email</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5 sm:col-span-2">
              <Label className="text-xs font-medium">
                {isEmail ? 'Email address' : 'Phone number (with country code)'}
              </Label>
              <Input
                className="h-10"
                value={testTo}
                onChange={e => setTestTo(e.target.value)}
                placeholder={isEmail ? 'test@example.com' : '+91 98765 43210'}
                type={isEmail ? 'email' : 'tel'}
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label className="text-xs font-medium">Message</Label>
            <Textarea
              value={testMsg}
              onChange={e => setTestMsg(e.target.value)}
              rows={3}
              placeholder="Type the message to send…"
              className="resize-none"
            />
            {isEmail && (
              <p className="text-[11px] text-muted-foreground">
                Sent with the subject “HASTA — Test Message”.
              </p>
            )}
          </div>

          <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-between gap-3 pt-1">
            <p className="text-xs text-muted-foreground">
              {!selectedConfigured ? (
                <span className="inline-flex items-center gap-1.5 text-amber-700">
                  <AlertTriangle className="h-3.5 w-3.5" />
                  {CHANNEL_META[testChannel].label} isn’t configured — the send will fail until credentials are added.
                </span>
              ) : (
                'A real message will be sent to the recipient above.'
              )}
            </p>
            <Button
              onClick={() => testSend.mutate()}
              disabled={!testTo.trim() || !testMsg.trim() || testSend.isPending}
              className="bg-teal-600 hover:bg-teal-700 text-white gap-2 sm:w-auto w-full shrink-0"
            >
              {testSend.isPending
                ? <><Loader2 className="h-4 w-4 animate-spin" /> Sending…</>
                : <><Send className="h-4 w-4" /> Send test</>}
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* ── Recent log ───────────────────────────────────────────────────── */}
      <div className="flex-1 min-h-0">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-sm font-medium">Recent send log</h2>
          <Button variant="ghost" size="sm" onClick={() => log.refetch()} className="h-7 text-xs gap-1">
            <RefreshCw className="h-3 w-3" /> Refresh
          </Button>
        </div>
        <div className="rounded-lg border overflow-hidden">
          <Table>
            <TableHeader>
              <TableRow className="bg-slate-50/60">
                <TableHead className="w-[140px]">Time</TableHead>
                <TableHead>Event</TableHead>
                <TableHead className="w-[110px]">Channel</TableHead>
                <TableHead>To</TableHead>
                <TableHead className="w-[90px]">Status</TableHead>
                <TableHead>Message ID</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {log.isLoading && (
                <TableRow>
                  <TableCell colSpan={6} className="text-center text-muted-foreground py-10">
                    <Loader2 className="h-4 w-4 animate-spin inline mr-2" /> Loading…
                  </TableCell>
                </TableRow>
              )}
              {(log.data ?? []).map((entry, i) => (
                <TableRow key={i}>
                  <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                    {format(parseISO(entry.ts), 'dd MMM HH:mm:ss')}
                  </TableCell>
                  <TableCell className="text-xs font-mono">{entry.event}</TableCell>
                  <TableCell>
                    <Badge className={cn('text-[10px] font-medium border-transparent',
                      entry.channel === 'whatsapp' ? 'bg-green-100 text-green-800' :
                      entry.channel === 'sms'      ? 'bg-blue-100 text-blue-800' :
                      entry.channel === 'email'    ? 'bg-purple-100 text-purple-800' :
                      'bg-slate-100 text-slate-600')}>
                      {entry.channel}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-xs font-mono">{entry.to ?? '—'}</TableCell>
                  <TableCell>
                    {entry.success ? (
                      <span className="inline-flex items-center gap-1 text-xs text-emerald-700">
                        <CheckCircle2 className="h-3.5 w-3.5" /> Sent
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-xs text-red-600" title={entry.error ?? ''}>
                        <XCircle className="h-3.5 w-3.5" /> Failed
                      </span>
                    )}
                  </TableCell>
                  <TableCell className="text-[10px] font-mono text-muted-foreground max-w-[160px] truncate">
                    {entry.msg_id ?? (entry.error ? `⚠ ${entry.error.slice(0, 40)}` : '—')}
                  </TableCell>
                </TableRow>
              ))}
              {!log.isLoading && !log.data?.length && (
                <TableRow>
                  <TableCell colSpan={6} className="text-center text-muted-foreground py-10">
                    No messages sent yet — use the test panel above to verify your channels.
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
