/**
 * AutomationPage — Step 13
 * Build and manage IFTTT-style automation rules:
 *   Trigger → Conditions (optional) → Action
 */
import { useState } from 'react'
import { format, parseISO } from 'date-fns'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Zap, Plus, Trash2, ToggleLeft, ToggleRight,
  CheckCircle2, XCircle, ChevronDown, ChevronRight,
  Loader2, Settings2,
} from 'lucide-react'
import axios from '@/lib/axios'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Badge } from '@/components/ui/badge'
import { Textarea } from '@/components/ui/textarea'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select'
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

// ── Types ─────────────────────────────────────────────────────────────────────

interface TriggerDef { event: string; label: string; description: string; fields: {field:string;label:string;type:string}[] }
interface ActionDef  { type: string; label: string; description: string; config_schema: Record<string, {type:string;label:string;placeholder?:string}> }
interface Condition  { field: string; op: string; value: string }
interface RuleExecution { id: string; patient_name: string; status: string; created_at: string; action_result: Record<string,any>; error?: string }
interface Rule {
  id: string; name: string; description?: string; is_active: boolean
  trigger_event: string; conditions: Condition[]; action_type: string
  action_config: Record<string, any>; cooldown_hours: number
  execution_count: number; last_executed_at?: string
  recent_executions: RuleExecution[]
}

const OPS = ['eq','neq','gt','lt','gte','lte','contains','starts_with'] as const

const TRIGGER_COLOR: Record<string, string> = {
  APPOINTMENT_NO_SHOW:  'bg-red-100    text-red-800',
  APPOINTMENT_COMPLETED:'bg-green-100  text-green-800',
  PACKAGE_EXPIRING:     'bg-amber-100  text-amber-800',
  LOW_STOCK:            'bg-orange-100 text-orange-800',
  PATIENT_BIRTHDAY:     'bg-pink-100   text-pink-800',
  DAILY_SCHEDULE:       'bg-blue-100   text-blue-800',
}

// ── Hooks ─────────────────────────────────────────────────────────────────────

function useRules() {
  return useQuery<Rule[]>({
    queryKey: ['automation-rules'],
    queryFn:  () => axios.get('/automation/rules').then(r => r.data),
  })
}
function useCatalogue() {
  const triggers = useQuery<TriggerDef[]>({ queryKey: ['auto-triggers'], queryFn: () => axios.get('/automation/catalogue/triggers').then(r => r.data) })
  const actions  = useQuery<ActionDef[]>({  queryKey: ['auto-actions'],  queryFn: () => axios.get('/automation/catalogue/actions').then(r => r.data) })
  return { triggers: triggers.data ?? [], actions: actions.data ?? [] }
}

// ── Rule card ──────────────────────────────────────────────────────────────────

function RuleCard({
  rule, triggers, onToggle, onDelete,
}: {
  rule: Rule
  triggers: TriggerDef[]
  onToggle: (id: string) => void
  onDelete: (id: string) => void
}) {
  const [expanded, setExpanded] = useState(false)
  const triggerDef = triggers.find(t => t.event === rule.trigger_event)

  return (
    <Card className={cn('transition-all', !rule.is_active && 'opacity-60')}>
      <CardContent className="pt-4">
        <div className="flex items-start gap-3">
          {/* Toggle */}
          <button
            onClick={() => onToggle(rule.id)}
            className={cn(
              'mt-0.5 shrink-0 transition-colors',
              rule.is_active ? 'text-teal-600 hover:text-teal-700' : 'text-slate-300 hover:text-slate-500',
            )}
            title={rule.is_active ? 'Disable rule' : 'Enable rule'}
          >
            {rule.is_active
              ? <ToggleRight className="h-6 w-6" />
              : <ToggleLeft  className="h-6 w-6" />}
          </button>

          {/* Main content */}
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="font-medium text-sm">{rule.name}</span>
              <Badge className={cn('text-[10px]', TRIGGER_COLOR[rule.trigger_event] ?? '')}>
                {triggerDef?.label ?? rule.trigger_event}
              </Badge>
              <Badge variant="outline" className="text-[10px]">
                → {rule.action_type.replace(/_/g, ' ')}
              </Badge>
              {rule.cooldown_hours > 0 && (
                <span className="text-[10px] text-muted-foreground">
                  {rule.cooldown_hours}h cooldown
                </span>
              )}
            </div>

            {rule.description && (
              <p className="text-xs text-muted-foreground mt-0.5">{rule.description}</p>
            )}

            <div className="flex items-center gap-4 mt-2 text-[11px] text-muted-foreground">
              <span>Fired {rule.execution_count}×</span>
              {rule.last_executed_at && (
                <span>Last: {format(parseISO(rule.last_executed_at), 'dd MMM HH:mm')}</span>
              )}
              {rule.conditions.length > 0 && (
                <span>{rule.conditions.length} condition{rule.conditions.length !== 1 ? 's' : ''}</span>
              )}
            </div>

            {/* Expandable executions */}
            {rule.execution_count > 0 && (
              <button
                onClick={() => setExpanded(e => !e)}
                className="flex items-center gap-1 mt-2 text-[11px] text-teal-700 hover:underline"
              >
                {expanded ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                {expanded ? 'Hide' : 'Show'} recent executions
              </button>
            )}

            {expanded && rule.recent_executions.length > 0 && (
              <div className="mt-2 space-y-1">
                {rule.recent_executions.slice(0, 5).map(ex => (
                  <div key={ex.id}
                    className="flex items-center gap-2 text-[11px] bg-slate-50 rounded px-2 py-1">
                    {ex.status === 'SUCCESS'
                      ? <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
                      : <XCircle      className="h-3.5 w-3.5 text-red-500 shrink-0" />}
                    <span className="text-muted-foreground">{format(parseISO(ex.created_at), 'dd MMM HH:mm')}</span>
                    <span>{ex.patient_name || '—'}</span>
                    {ex.error && <span className="text-red-500 truncate">{ex.error.slice(0, 50)}</span>}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Delete */}
          <button onClick={() => onDelete(rule.id)}
            className="text-muted-foreground hover:text-red-500 shrink-0">
            <Trash2 className="h-4 w-4" />
          </button>
        </div>
      </CardContent>
    </Card>
  )
}

// ── Rule builder dialog ────────────────────────────────────────────────────────

function RuleBuilderDialog({
  open, onClose, triggers, actions,
}: {
  open:     boolean
  onClose:  () => void
  triggers: TriggerDef[]
  actions:  ActionDef[]
}) {
  const qc = useQueryClient()

  const [name,          setName]          = useState('')
  const [description,   setDescription]   = useState('')
  const [triggerEvent,  setTriggerEvent]  = useState('')
  const [conditions,    setConditions]    = useState<Condition[]>([])
  const [actionType,    setActionType]    = useState('')
  const [actionConfig,  setActionConfig]  = useState<Record<string, string>>({})
  const [cooldownHours, setCooldownHours] = useState('24')

  const triggerDef = triggers.find(t => t.event === triggerEvent)
  const actionDef  = actions.find(a => a.type  === actionType)

  function reset() {
    setName(''); setDescription(''); setTriggerEvent(''); setConditions([])
    setActionType(''); setActionConfig({}); setCooldownHours('24')
  }

  function addCondition() {
    const field = triggerDef?.fields[0]?.field ?? ''
    setConditions(cs => [...cs, { field, op: 'eq', value: '' }])
  }

  function updateCond(i: number, field: keyof Condition, value: string) {
    setConditions(cs => cs.map((c, j) => j === i ? { ...c, [field]: value } : c))
  }

  const createRule = useMutation({
    mutationFn: () => axios.post('/automation/rules', {
      name, description: description || undefined,
      trigger_event: triggerEvent,
      conditions: conditions.filter(c => c.field && c.value),
      action_type: actionType,
      action_config: actionConfig,
      cooldown_hours: Number(cooldownHours),
      is_active: true,
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['automation-rules'] })
      toast({ title: 'Rule created' })
      reset()
      onClose()
    },
    onError: (e: any) =>
      toast({ title: e?.response?.data?.detail ?? 'Failed to create rule', variant: 'destructive' }),
  })

  const canCreate = name && triggerEvent && actionType

  return (
    <Dialog open={open} onOpenChange={v => { if (!v) { reset(); onClose() } }}>
      <DialogContent className="sm:max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Zap className="h-5 w-5 text-amber-500" />
            Create Automation Rule
          </DialogTitle>
        </DialogHeader>

        <div className="space-y-5 py-2">
          {/* Name + description */}
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label className="text-xs">Rule name *</Label>
              <Input value={name} onChange={e => setName(e.target.value)}
                placeholder="e.g. No-show fee charger" />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Description</Label>
              <Input value={description} onChange={e => setDescription(e.target.value)}
                placeholder="Optional description" />
            </div>
          </div>

          {/* Step 1 — Trigger */}
          <div className="rounded-lg border p-4 space-y-3">
            <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide flex items-center gap-1.5">
              <span className="bg-teal-600 text-white rounded-full w-4 h-4 text-[10px] flex items-center justify-center">1</span>
              When this happens (Trigger)
            </h3>
            <Select value={triggerEvent} onValueChange={v => { setTriggerEvent(v); setConditions([]) }}>
              <SelectTrigger><SelectValue placeholder="Select a trigger event…" /></SelectTrigger>
              <SelectContent>
                {triggers.map(t => (
                  <SelectItem key={t.event} value={t.event}>
                    <div>
                      <div className="font-medium text-sm">{t.label}</div>
                      <div className="text-[11px] text-muted-foreground">{t.description}</div>
                    </div>
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {/* Step 2 — Conditions */}
          {triggerDef && (
            <div className="rounded-lg border p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide flex items-center gap-1.5">
                  <span className="bg-slate-400 text-white rounded-full w-4 h-4 text-[10px] flex items-center justify-center">2</span>
                  Only if (Conditions)
                  <span className="text-[10px] font-normal normal-case text-muted-foreground">— optional, all must match</span>
                </h3>
                {triggerDef.fields.length > 0 && (
                  <Button size="sm" variant="outline" className="h-6 text-xs" onClick={addCondition}>
                    <Plus className="h-3 w-3 mr-1" /> Add
                  </Button>
                )}
              </div>

              {conditions.length === 0 && (
                <p className="text-xs text-muted-foreground">No conditions — rule fires on every trigger.</p>
              )}

              {conditions.map((cond, i) => (
                <div key={i} className="grid grid-cols-[1fr_80px_1fr_24px] gap-2 items-center">
                  <Select value={cond.field} onValueChange={v => updateCond(i, 'field', v)}>
                    <SelectTrigger className="h-8 text-xs"><SelectValue placeholder="Field" /></SelectTrigger>
                    <SelectContent>
                      {triggerDef.fields.map(f => (
                        <SelectItem key={f.field} value={f.field} className="text-xs">{f.label}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <Select value={cond.op} onValueChange={v => updateCond(i, 'op', v)}>
                    <SelectTrigger className="h-8 text-xs"><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {OPS.map(op => (
                        <SelectItem key={op} value={op} className="text-xs font-mono">{op}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <Input value={cond.value} onChange={e => updateCond(i, 'value', e.target.value)}
                    placeholder="Value" className="h-8 text-xs" />
                  <button onClick={() => setConditions(cs => cs.filter((_, j) => j !== i))}
                    className="text-muted-foreground hover:text-red-500">
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* Step 3 — Action */}
          {triggerEvent && (
            <div className="rounded-lg border p-4 space-y-3">
              <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wide flex items-center gap-1.5">
                <span className="bg-teal-600 text-white rounded-full w-4 h-4 text-[10px] flex items-center justify-center">3</span>
                Do this (Action)
              </h3>
              <Select value={actionType} onValueChange={v => { setActionType(v); setActionConfig({}) }}>
                <SelectTrigger><SelectValue placeholder="Select an action…" /></SelectTrigger>
                <SelectContent>
                  {actions.map(a => (
                    <SelectItem key={a.type} value={a.type}>
                      <div>
                        <div className="font-medium text-sm">{a.label}</div>
                        <div className="text-[11px] text-muted-foreground">{a.description}</div>
                      </div>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>

              {/* Action config fields */}
              {actionDef && Object.entries(actionDef.config_schema).map(([key, schema]) => (
                <div key={key} className="space-y-1">
                  <Label className="text-xs">{schema.label}</Label>
                  {schema.type === 'textarea'
                    ? <Textarea
                        value={actionConfig[key] ?? ''}
                        onChange={e => setActionConfig(c => ({ ...c, [key]: e.target.value }))}
                        placeholder={schema.placeholder}
                        rows={3}
                        className="text-sm resize-none"
                      />
                    : <Input
                        type={schema.type === 'number' ? 'number' : 'text'}
                        value={actionConfig[key] ?? ''}
                        onChange={e => setActionConfig(c => ({ ...c, [key]: e.target.value }))}
                        placeholder={schema.placeholder}
                        className="h-8 text-sm"
                      />
                  }
                </div>
              ))}

              {actionType && (
                <p className="text-[11px] text-muted-foreground">
                  Tip: use <code className="bg-muted px-0.5 rounded">{'{{patient_name}}'}</code>,{' '}
                  <code className="bg-muted px-0.5 rounded">{'{{clinic_name}}'}</code>,{' '}
                  <code className="bg-muted px-0.5 rounded">{'{{date}}'}</code>,{' '}
                  <code className="bg-muted px-0.5 rounded">{'{{package_name}}'}</code> in messages.
                </p>
              )}
            </div>
          )}

          {/* Cooldown */}
          {triggerEvent && actionType && (
            <div className="flex items-center gap-3">
              <Label className="text-xs shrink-0">Cooldown per patient</Label>
              <Input
                type="number" min={0} max={8760}
                value={cooldownHours}
                onChange={e => setCooldownHours(e.target.value)}
                className="h-8 w-24 text-sm"
              />
              <span className="text-xs text-muted-foreground">hours (0 = no limit)</span>
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => { reset(); onClose() }}>Cancel</Button>
          <Button
            onClick={() => createRule.mutate()}
            disabled={!canCreate || createRule.isPending}
            className="bg-teal-600 hover:bg-teal-700 text-white gap-2"
          >
            {createRule.isPending
              ? <><Loader2 className="h-4 w-4 animate-spin" /> Creating…</>
              : <><Zap className="h-4 w-4" /> Create Rule</>}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function AutomationPage() {
  const qc      = useQueryClient()
  const rules   = useRules()
  const { triggers, actions } = useCatalogue()
  const [dialog, setDialog] = useState(false)

  const toggleRule = useMutation({
    mutationFn: (id: string) => axios.post(`/automation/rules/${id}/toggle`),
    onSuccess:  () => qc.invalidateQueries({ queryKey: ['automation-rules'] }),
  })

  const deleteRule = useMutation({
    mutationFn: (id: string) => axios.delete(`/automation/rules/${id}`),
    onSuccess:  () => {
      qc.invalidateQueries({ queryKey: ['automation-rules'] })
      toast({ title: 'Rule deleted' })
    },
  })

  const activeCount   = (rules.data ?? []).filter(r => r.is_active).length
  const inactiveCount = (rules.data ?? []).length - activeCount
  const totalFired    = (rules.data ?? []).reduce((s, r) => s + r.execution_count, 0)

  return (
    <div className="flex flex-col h-full gap-4 p-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
            <Zap className="h-6 w-6 text-amber-500" />
            Automation
          </h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            IFTTT-style rules that fire automatically — every 5 minutes
          </p>
        </div>
        <Button onClick={() => setDialog(true)}
          className="bg-teal-600 hover:bg-teal-700 text-white gap-2">
          <Plus className="h-4 w-4" /> New Rule
        </Button>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-3 gap-3">
        {[
          { label: 'Active rules',    value: activeCount,   color: 'text-teal-700'  },
          { label: 'Inactive rules',  value: inactiveCount, color: 'text-slate-500' },
          { label: 'Total firings',   value: totalFired,    color: 'text-amber-700' },
        ].map(s => (
          <Card key={s.label} className="text-center">
            <CardContent className="pt-4 pb-3">
              <div className={cn('text-2xl font-bold', s.color)}>{s.value}</div>
              <div className="text-xs text-muted-foreground mt-0.5">{s.label}</div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Rules list */}
      {rules.isLoading ? (
        <div className="flex items-center justify-center py-12 text-muted-foreground gap-2">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading rules…
        </div>
      ) : rules.data?.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-16 gap-3 text-center">
          <div className="p-4 rounded-full bg-amber-50">
            <Zap className="h-8 w-8 text-amber-400" />
          </div>
          <h3 className="font-medium">No automation rules yet</h3>
          <p className="text-sm text-muted-foreground max-w-xs">
            Create your first rule to automate no-show fees, package renewal nudges,
            birthday messages, and more.
          </p>
          <Button onClick={() => setDialog(true)}
            className="bg-teal-600 hover:bg-teal-700 text-white gap-2 mt-2">
            <Plus className="h-4 w-4" /> Create First Rule
          </Button>
        </div>
      ) : (
        <div className="space-y-3 overflow-y-auto flex-1">
          {(rules.data ?? []).map(rule => (
            <RuleCard
              key={rule.id}
              rule={rule}
              triggers={triggers}
              onToggle={id => toggleRule.mutate(id)}
              onDelete={id => deleteRule.mutate(id)}
            />
          ))}
        </div>
      )}

      {/* Builder dialog */}
      <RuleBuilderDialog
        open={dialog}
        onClose={() => setDialog(false)}
        triggers={triggers}
        actions={actions}
      />
    </div>
  )
}
