/**
 * HASTA — Ad Accounts · Editorial Wellness
 *
 * S6 admin page. SUPER_ADMIN only.
 *
 *   - Lists every ad_account (Meta, Google, Fixture).
 *   - "Connect new" opens a modal that takes provider + external ID +
 *     credentials. Credentials are encrypted at rest; the response never
 *     contains them.
 *   - Per-row "Sync now" runs yesterday's spend inline.
 *   - Per-row status pill (ACTIVE / AUTH_FAILED / DISABLED / FIXTURE).
 *   - last_error surfaces on AUTH_FAILED rows so the operator knows what
 *     to fix.
 *
 * Two simplifications worth flagging:
 *   1. There is no "edit credentials" inline — to change creds, use the
 *      Connect form again for the same provider+external_id; the backend
 *      returns 409 (we treat the 409 as a hint to fall into the existing
 *      record by id, in a future iteration). For S6, the path is:
 *      DISABLE the row, then CONNECT a fresh one. Crude but unambiguous.
 *   2. There is no backfill UI for arbitrary date ranges — the trigger-sync
 *      always pulls yesterday. A future iteration adds a date picker.
 */
import { format } from 'date-fns'
import {
  AlertTriangle, CheckCircle2, Plus, RefreshCw, Trash2,
} from 'lucide-react'
import { useState } from 'react'

import {
  useAdAccounts,
  useCreateAdAccount,
  useDisableAdAccount,
  useTriggerSync,
} from '@/api/ads'
import type {
  AdAccount, AdAccountCreate, AdAccountStatus, AdProvider,
} from '@/api/ads'
import { cn } from '@/lib/utils'


// ── Status pill colours ─────────────────────────────────────────────────────

const STATUS_CLASS: Record<AdAccountStatus, string> = {
  ACTIVE:      'border-emerald-200 bg-emerald-50 text-emerald-700',
  FIXTURE:     'border-sky-200 bg-sky-50 text-sky-700',
  DISABLED:    'border-stone-200 bg-stone-100 text-stone-500',
  AUTH_FAILED: 'border-rose-200 bg-rose-50 text-rose-700',
}


// ── Page ────────────────────────────────────────────────────────────────────

export default function AdAccountsPage() {
  const { data: accounts, isLoading } = useAdAccounts()
  const [modalOpen, setModalOpen] = useState(false)

  return (
    <div className="flex h-full flex-col bg-stone-50">
      {/* ── Header ────────────────────────────────────────────────────────── */}
      <div className="flex items-center justify-between border-b border-stone-200 bg-white px-6 py-4">
        <div>
          <div className="font-display font-semibold tracking-tight text-2xl text-stone-900">
            Ad Accounts
          </div>
          <div className="mt-0.5 text-[12px] text-stone-500">
            Meta and Google ad-account connections. Daily sync runs at 02:30 IST.
          </div>
        </div>
        <button
          onClick={() => setModalOpen(true)}
          className="inline-flex items-center gap-1.5 rounded-md bg-stone-800 px-3 py-1.5 text-[13px] font-medium text-white hover:bg-stone-900"
        >
          <Plus size={14} strokeWidth={1.75} />
          Connect account
        </button>
      </div>

      {/* ── Body ──────────────────────────────────────────────────────────── */}
      <div className="flex-1 overflow-y-auto p-6">
        {isLoading ? (
          <div className="grid h-40 place-items-center rounded-lg border border-stone-200 bg-white text-stone-400">
            Loading…
          </div>
        ) : !accounts || accounts.length === 0 ? (
          <EmptyState onConnect={() => setModalOpen(true)} />
        ) : (
          <div className="overflow-hidden rounded-lg border border-stone-200 bg-white">
            <table className="w-full text-[13px]">
              <thead>
                <tr className="border-b border-stone-200 bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
                  <th className="px-4 py-2.5 font-medium">Provider</th>
                  <th className="px-4 py-2.5 font-medium">Account</th>
                  <th className="px-4 py-2.5 font-medium">Status</th>
                  <th className="px-4 py-2.5 font-medium">Last sync</th>
                  <th className="px-4 py-2.5 text-right font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {accounts.map(a => <AccountRow key={a.id} account={a} />)}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {modalOpen && (
        <ConnectModal
          onClose={() => setModalOpen(false)}
        />
      )}
    </div>
  )
}


// ── Empty state ─────────────────────────────────────────────────────────────

function EmptyState({ onConnect }: { onConnect: () => void }) {
  return (
    <div className="grid h-64 place-items-center rounded-lg border border-stone-200 bg-white">
      <div className="text-center">
        <div className="font-display font-semibold tracking-tight text-lg text-stone-700">No ad accounts yet</div>
        <div className="mt-1 max-w-md text-[13px] text-stone-500">
          Connect a Meta or Google ad account to start pulling daily spend
          and reconciling against your lead pipeline.
        </div>
        <button
          onClick={onConnect}
          className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-stone-800 px-3 py-1.5 text-[13px] font-medium text-white hover:bg-stone-900"
        >
          <Plus size={14} strokeWidth={1.75} />
          Connect your first account
        </button>
      </div>
    </div>
  )
}


// ── Row ─────────────────────────────────────────────────────────────────────

function AccountRow({ account }: { account: AdAccount }) {
  const sync    = useTriggerSync()
  const disable = useDisableAdAccount()

  return (
    <tr className="border-b border-stone-100 last:border-0 hover:bg-stone-50">
      <td className="px-4 py-3">
        <div className="font-medium text-stone-800">{account.provider}</div>
      </td>
      <td className="px-4 py-3">
        <div className="text-stone-800">{account.display_name}</div>
        <div className="font-mono text-[11px] text-stone-500">
          {account.external_account_id}
        </div>
      </td>
      <td className="px-4 py-3">
        <span className={cn(
          'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wide',
          STATUS_CLASS[account.status],
        )}>
          {account.status === 'AUTH_FAILED' && <AlertTriangle size={10} strokeWidth={2} />}
          {account.status === 'ACTIVE'      && <CheckCircle2  size={10} strokeWidth={2} />}
          {account.status}
        </span>
        {account.status === 'AUTH_FAILED' && account.last_error && (
          <div className="mt-1 max-w-xs truncate text-[10px] text-rose-600" title={account.last_error}>
            {account.last_error}
          </div>
        )}
      </td>
      <td className="px-4 py-3 text-[12px] text-stone-600">
        {account.last_synced_at
          ? format(new Date(account.last_synced_at), 'd MMM, HH:mm')
          : <span className="text-stone-400">never</span>}
      </td>
      <td className="px-4 py-3 text-right">
        <div className="flex justify-end gap-1.5">
          <button
            onClick={() => sync.mutate(account.id)}
            disabled={sync.isPending || account.status === 'DISABLED'}
            className="inline-flex items-center gap-1 rounded-md border border-stone-200 bg-white px-2 py-1 text-[12px] text-stone-700 hover:bg-stone-50 disabled:opacity-50"
          >
            <RefreshCw size={11} strokeWidth={1.75}
                       className={sync.isPending ? 'animate-spin' : ''} />
            Sync
          </button>
          <button
            onClick={() => {
              if (confirm(`Disable ${account.display_name}? It will stop syncing.`)) {
                disable.mutate(account.id)
              }
            }}
            disabled={disable.isPending || account.status === 'DISABLED'}
            className="inline-flex items-center gap-1 rounded-md border border-stone-200 bg-white px-2 py-1 text-[12px] text-stone-700 hover:bg-rose-50 hover:text-rose-700 disabled:opacity-50"
          >
            <Trash2 size={11} strokeWidth={1.75} />
            Disable
          </button>
        </div>
      </td>
    </tr>
  )
}


// ── Connect modal ───────────────────────────────────────────────────────────

const EMPTY_FORM: AdAccountCreate = {
  provider:            'META',
  external_account_id: '',
  display_name:        '',
  status:              'ACTIVE',
}

function ConnectModal({ onClose }: { onClose: () => void }) {
  const [form, setForm] = useState<AdAccountCreate>(EMPTY_FORM)
  const create = useCreateAdAccount()
  const [error, setError] = useState<string | null>(null)

  const submit = async () => {
    setError(null)
    if (!form.external_account_id || !form.display_name) {
      setError('Account ID and display name are required')
      return
    }
    if (form.status !== 'FIXTURE') {
      if (form.provider === 'META' && !form.access_token) {
        setError('Meta requires an access_token')
        return
      }
      if (form.provider === 'GOOGLE' && (
        !form.developer_token || !form.refresh_token ||
        !form.client_id || !form.client_secret
      )) {
        setError('Google requires developer_token, refresh_token, client_id, client_secret')
        return
      }
    }
    try {
      await create.mutateAsync(form)
      onClose()
    } catch (e: any) {
      setError(e?.response?.data?.detail ?? 'Failed to connect account')
    }
  }

  const update = <K extends keyof AdAccountCreate>(k: K, v: AdAccountCreate[K]) =>
    setForm(f => ({ ...f, [k]: v }))

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-stone-900/40 p-4">
      <div className="w-full max-w-lg rounded-lg bg-white shadow-2xl">
        <div className="border-b border-stone-200 px-5 py-3">
          <div className="font-display font-semibold tracking-tight text-lg text-stone-900">Connect ad account</div>
          <div className="mt-0.5 text-[11px] text-stone-500">
            Credentials are encrypted at rest. Fixture mode seeds demo data without API calls.
          </div>
        </div>

        <div className="space-y-3 p-5 text-[13px]">
          <FieldRow label="Provider">
            <select
              value={form.provider}
              onChange={e => update('provider', e.target.value as AdProvider)}
              className="w-full rounded-md border border-stone-200 bg-white px-2 py-1.5 text-[13px]"
            >
              <option value="META">META</option>
              <option value="GOOGLE">GOOGLE</option>
            </select>
          </FieldRow>
          <FieldRow label="Mode">
            <select
              value={form.status}
              onChange={e => update('status', e.target.value as AdAccountStatus)}
              className="w-full rounded-md border border-stone-200 bg-white px-2 py-1.5 text-[13px]"
            >
              <option value="ACTIVE">Live (real credentials)</option>
              <option value="FIXTURE">Fixture (demo data, no API)</option>
            </select>
          </FieldRow>
          <FieldRow label="Account ID">
            <input
              value={form.external_account_id}
              onChange={e => update('external_account_id', e.target.value)}
              placeholder={form.provider === 'META' ? 'act_1234567' : '123-456-7890'}
              className="w-full rounded-md border border-stone-200 bg-white px-2 py-1.5 text-[13px] font-mono"
            />
          </FieldRow>
          <FieldRow label="Display name">
            <input
              value={form.display_name}
              onChange={e => update('display_name', e.target.value)}
              placeholder="Hasta — Kerala — Meta"
              className="w-full rounded-md border border-stone-200 bg-white px-2 py-1.5 text-[13px]"
            />
          </FieldRow>

          {form.status !== 'FIXTURE' && form.provider === 'META' && (
            <FieldRow label="Access token">
              <input
                type="password"
                value={form.access_token ?? ''}
                onChange={e => update('access_token', e.target.value)}
                placeholder="EAAB…"
                className="w-full rounded-md border border-stone-200 bg-white px-2 py-1.5 text-[13px] font-mono"
              />
            </FieldRow>
          )}

          {form.status !== 'FIXTURE' && form.provider === 'GOOGLE' && (
            <>
              <FieldRow label="Developer token">
                <input
                  type="password"
                  value={form.developer_token ?? ''}
                  onChange={e => update('developer_token', e.target.value)}
                  className="w-full rounded-md border border-stone-200 bg-white px-2 py-1.5 text-[13px] font-mono"
                />
              </FieldRow>
              <FieldRow label="Refresh token">
                <input
                  type="password"
                  value={form.refresh_token ?? ''}
                  onChange={e => update('refresh_token', e.target.value)}
                  className="w-full rounded-md border border-stone-200 bg-white px-2 py-1.5 text-[13px] font-mono"
                />
              </FieldRow>
              <FieldRow label="OAuth client ID">
                <input
                  value={form.client_id ?? ''}
                  onChange={e => update('client_id', e.target.value)}
                  className="w-full rounded-md border border-stone-200 bg-white px-2 py-1.5 text-[13px] font-mono"
                />
              </FieldRow>
              <FieldRow label="OAuth client secret">
                <input
                  type="password"
                  value={form.client_secret ?? ''}
                  onChange={e => update('client_secret', e.target.value)}
                  className="w-full rounded-md border border-stone-200 bg-white px-2 py-1.5 text-[13px] font-mono"
                />
              </FieldRow>
              <FieldRow label="MCC ID (optional)">
                <input
                  value={form.login_customer_id ?? ''}
                  onChange={e => update('login_customer_id', e.target.value)}
                  placeholder="Manager Customer ID, if any"
                  className="w-full rounded-md border border-stone-200 bg-white px-2 py-1.5 text-[13px] font-mono"
                />
              </FieldRow>
            </>
          )}

          {error && (
            <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-[12px] text-rose-700">
              {error}
            </div>
          )}
        </div>

        <div className="flex justify-end gap-2 border-t border-stone-200 bg-stone-50 px-5 py-3">
          <button
            onClick={onClose}
            className="rounded-md border border-stone-200 bg-white px-3 py-1.5 text-[13px] text-stone-700 hover:bg-stone-50"
          >
            Cancel
          </button>
          <button
            onClick={submit}
            disabled={create.isPending}
            className="rounded-md bg-stone-800 px-3 py-1.5 text-[13px] font-medium text-white hover:bg-stone-900 disabled:opacity-50"
          >
            {create.isPending ? 'Connecting…' : 'Connect'}
          </button>
        </div>
      </div>
    </div>
  )
}


function FieldRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="mb-1 text-[11px] uppercase tracking-wide text-stone-500">
        {label}
      </div>
      {children}
    </div>
  )
}
