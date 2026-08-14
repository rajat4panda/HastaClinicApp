/**
 * BranchesPage — Super Admin branch management.
 *
 * Closes the gap noted in v1.0 TDD §5.1 (`BranchesPage.tsx — Branch config`).
 * Pairs with backend admin_branches router and the api/branches.ts client.
 *
 * Layout follows StaffPage / RoomsPage conventions:
 *   • Header with count + primary action
 *   • Inactive toggle
 *   • Table list
 *   • Dialog for create + dialog for edit (policy knobs only on edit)
 *   • Confirm dialog for deactivate
 *
 * Route guard: SUPER_ADMIN only (also enforced server-side).
 */
import { useState } from 'react'
import { Building2, Plus, Pencil, Power, RotateCcw, Loader2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogDescription,
} from '@/components/ui/dialog'
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/components/ui/table'
import { toast } from '@/hooks/use-toast'
import {
  useBranches, useCreateBranch, useUpdateBranch,
  useDeactivateBranch, useReactivateBranch,
  type Branch, type BranchCreatePayload, type BranchUpdatePayload,
} from '@/api/branches'

// ── Form state shape (string-only; we coerce on submit) ─────────────────────

interface FormState {
  name:    string
  code:    string
  city:    string
  state:   string
  pincode: string
  address: string
  phone:   string
  email:   string
  gstin:   string
  deposit_forfeiture_pct: string   // edit-only
  rec_whatsapp_enabled:   boolean  // edit-only
}

const EMPTY_FORM: FormState = {
  name: '', code: '', city: '', state: '', pincode: '', address: '',
  phone: '', email: '', gstin: '',
  deposit_forfeiture_pct: '50',
  rec_whatsapp_enabled:   true,
}

function branchToForm(b: Branch): FormState {
  return {
    name:    b.name,
    code:    b.code,
    city:    b.city ?? '',
    state:   b.state ?? '',
    pincode: b.pincode ?? '',
    address: b.address ?? '',
    phone:   b.phone ?? '',
    email:   b.email ?? '',
    gstin:   b.gstin ?? '',
    deposit_forfeiture_pct: String(b.deposit_forfeiture_pct ?? '50'),
    rec_whatsapp_enabled:   b.rec_whatsapp_enabled,
  }
}

// Convert form → API create payload (empty strings → undefined so server uses defaults).
function formToCreate(f: FormState): BranchCreatePayload {
  const opt = (v: string) => (v.trim() === '' ? undefined : v.trim())
  return {
    name: f.name.trim(),
    code: f.code.trim().toUpperCase(),
    city: opt(f.city),
    state: opt(f.state),
    pincode: opt(f.pincode),
    address: opt(f.address),
    phone:   opt(f.phone),
    email:   opt(f.email),
    gstin:   opt(f.gstin),
  }
}

// PATCH payload — same plus the two policy knobs.
function formToUpdate(f: FormState): BranchUpdatePayload {
  return {
    ...formToCreate(f),
    deposit_forfeiture_pct:
      f.deposit_forfeiture_pct.trim() === '' ? undefined : f.deposit_forfeiture_pct,
    rec_whatsapp_enabled: f.rec_whatsapp_enabled,
  }
}

// ─── Component ───────────────────────────────────────────────────────────────

export default function BranchesPage() {
  const [includeInactive, setIncludeInactive] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const [editing, setEditing] = useState<Branch | null>(null)
  const [deactivating, setDeactivating] = useState<Branch | null>(null)
  const [form, setForm] = useState<FormState>(EMPTY_FORM)

  const { data: branches = [], isLoading } = useBranches(includeInactive)
  const createMut     = useCreateBranch()
  const updateMut     = useUpdateBranch()
  const deactivateMut = useDeactivateBranch()
  const reactivateMut = useReactivateBranch()

  // ── Handlers ──────────────────────────────────────────────────────────────

  function openCreate() {
    setForm(EMPTY_FORM)
    setCreateOpen(true)
  }

  function openEdit(branch: Branch) {
    setForm(branchToForm(branch))
    setEditing(branch)
  }

  function closeAll() {
    setCreateOpen(false)
    setEditing(null)
    setForm(EMPTY_FORM)
  }

  async function submitCreate() {
    if (!form.name.trim() || !form.code.trim()) {
      toast({ title: 'Name and code are required', variant: 'destructive' })
      return
    }
    try {
      const branch = await createMut.mutateAsync(formToCreate(form))
      toast({ title: `Branch ${branch.code} created` })
      closeAll()
    } catch (err: any) {
      toast({
        title: 'Could not create branch',
        description: err?.response?.data?.detail ?? 'Unexpected error',
        variant: 'destructive',
      })
    }
  }

  async function submitEdit() {
    if (!editing) return
    try {
      await updateMut.mutateAsync({ id: editing.id, payload: formToUpdate(form) })
      toast({ title: 'Branch updated' })
      closeAll()
    } catch (err: any) {
      toast({
        title: 'Could not update branch',
        description: err?.response?.data?.detail ?? 'Unexpected error',
        variant: 'destructive',
      })
    }
  }

  async function confirmDeactivate() {
    if (!deactivating) return
    try {
      await deactivateMut.mutateAsync(deactivating.id)
      toast({ title: `Branch ${deactivating.code} deactivated` })
      setDeactivating(null)
    } catch (err: any) {
      toast({
        title: 'Could not deactivate',
        description: err?.response?.data?.detail ?? 'Unexpected error',
        variant: 'destructive',
      })
      setDeactivating(null)
    }
  }

  async function handleReactivate(branch: Branch) {
    try {
      await reactivateMut.mutateAsync(branch.id)
      toast({ title: `Branch ${branch.code} reactivated` })
    } catch (err: any) {
      toast({
        title: 'Could not reactivate',
        description: err?.response?.data?.detail ?? 'Unexpected error',
        variant: 'destructive',
      })
    }
  }

  // ── Render ────────────────────────────────────────────────────────────────

  const activeCount = branches.filter(b => b.is_active).length

  return (
    <div className="p-6 space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h1 className="text-2xl font-semibold flex items-center gap-2">
            <Building2 size={22} className="text-slate-500" />
            Branches
          </h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            {activeCount} active{includeInactive ? ` · ${branches.length - activeCount} inactive` : ''}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <label className="text-xs flex items-center gap-1.5 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={includeInactive}
              onChange={(e) => setIncludeInactive(e.target.checked)}
              className="h-3.5 w-3.5"
            />
            Show inactive
          </label>
          <Button onClick={openCreate} size="sm">
            <Plus size={14} className="mr-1.5" /> New branch
          </Button>
        </div>
      </div>

      {/* Table */}
      <div className="rounded-md border bg-white">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-[110px]">Code</TableHead>
              <TableHead>Name</TableHead>
              <TableHead>City</TableHead>
              <TableHead>State</TableHead>
              <TableHead>Phone</TableHead>
              <TableHead>GSTIN</TableHead>
              <TableHead className="w-[100px]">Status</TableHead>
              <TableHead className="w-[140px] text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && (
              <TableRow>
                <TableCell colSpan={8} className="text-center py-10 text-muted-foreground">
                  <Loader2 className="inline animate-spin mr-2" size={14} /> Loading branches…
                </TableCell>
              </TableRow>
            )}
            {!isLoading && branches.length === 0 && (
              <TableRow>
                <TableCell colSpan={8} className="text-center py-10 text-muted-foreground text-sm">
                  No branches yet. Click <strong>+ New branch</strong> to add the first one.
                </TableCell>
              </TableRow>
            )}
            {branches.map((b) => (
              <TableRow key={b.id} className={!b.is_active ? 'opacity-60' : ''}>
                <TableCell className="font-mono text-xs">{b.code}</TableCell>
                <TableCell className="font-medium">{b.name}</TableCell>
                <TableCell>{b.city || '—'}</TableCell>
                <TableCell>{b.state || '—'}</TableCell>
                <TableCell>{b.phone || '—'}</TableCell>
                <TableCell className="font-mono text-xs">{b.gstin || '—'}</TableCell>
                <TableCell>
                  {b.is_active
                    ? <Badge variant="default" className="bg-emerald-100 text-emerald-700 hover:bg-emerald-100">Active</Badge>
                    : <Badge variant="secondary">Inactive</Badge>}
                </TableCell>
                <TableCell className="text-right">
                  <Button variant="ghost" size="icon" onClick={() => openEdit(b)} title="Edit">
                    <Pencil size={14} />
                  </Button>
                  {b.is_active ? (
                    <Button
                      variant="ghost" size="icon"
                      onClick={() => setDeactivating(b)}
                      title="Deactivate"
                      className="text-red-500 hover:text-red-700"
                    >
                      <Power size={14} />
                    </Button>
                  ) : (
                    <Button
                      variant="ghost" size="icon"
                      onClick={() => handleReactivate(b)}
                      title="Reactivate"
                      className="text-emerald-600 hover:text-emerald-800"
                      disabled={reactivateMut.isPending}
                    >
                      <RotateCcw size={14} />
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      {/* ── Create dialog ─────────────────────────────────────────────────── */}
      <Dialog open={createOpen} onOpenChange={(o) => !o && closeAll()}>
        <DialogContent className="sm:max-w-[640px]">
          <DialogHeader>
            <DialogTitle>New branch</DialogTitle>
            <DialogDescription>
              Code is a short uppercase identifier used in patient codes. It must be unique.
            </DialogDescription>
          </DialogHeader>
          <BranchForm form={form} setForm={setForm} showPolicyKnobs={false} />
          <DialogFooter>
            <Button variant="outline" onClick={closeAll}>Cancel</Button>
            <Button onClick={submitCreate} disabled={createMut.isPending}>
              {createMut.isPending && <Loader2 size={14} className="animate-spin mr-2" />}
              Create branch
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* ── Edit dialog ───────────────────────────────────────────────────── */}
      <Dialog open={!!editing} onOpenChange={(o) => !o && closeAll()}>
        <DialogContent className="sm:max-w-[640px]">
          <DialogHeader>
            <DialogTitle>Edit branch — {editing?.code}</DialogTitle>
            <DialogDescription>
              Changes apply to every record scoped to this branch.
            </DialogDescription>
          </DialogHeader>
          <BranchForm form={form} setForm={setForm} showPolicyKnobs={true} />
          <DialogFooter>
            <Button variant="outline" onClick={closeAll}>Cancel</Button>
            <Button onClick={submitEdit} disabled={updateMut.isPending}>
              {updateMut.isPending && <Loader2 size={14} className="animate-spin mr-2" />}
              Save changes
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* ── Deactivate confirm ────────────────────────────────────────────── */}
      <AlertDialog
        open={!!deactivating}
        onOpenChange={(o) => !o && setDeactivating(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Deactivate {deactivating?.name}?</AlertDialogTitle>
            <AlertDialogDescription>
              This branch ({deactivating?.code}) will be hidden from active operations,
              but every historical patient, invoice, and appointment record is preserved.
              You can reactivate it at any time.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={confirmDeactivate}
              className="bg-red-600 hover:bg-red-700"
            >
              Deactivate
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

// ─── Form sub-component ──────────────────────────────────────────────────────

function BranchForm({
  form, setForm, showPolicyKnobs,
}: {
  form: FormState
  setForm: (next: FormState) => void
  showPolicyKnobs: boolean
}) {
  const upd = <K extends keyof FormState>(k: K, v: FormState[K]) =>
    setForm({ ...form, [k]: v })

  return (
    <div className="grid grid-cols-2 gap-3 py-2">
      <div className="col-span-2">
        <Label htmlFor="name">Name *</Label>
        <Input
          id="name" value={form.name}
          onChange={(e) => upd('name', e.target.value)}
          placeholder="HASTA - Mumbai (Andheri)"
        />
      </div>

      <div>
        <Label htmlFor="code">Code *</Label>
        <Input
          id="code" value={form.code}
          onChange={(e) => upd('code', e.target.value.toUpperCase())}
          placeholder="MUM01"
          maxLength={20}
          className="font-mono uppercase"
        />
      </div>
      <div>
        <Label htmlFor="phone">Phone</Label>
        <Input
          id="phone" value={form.phone}
          onChange={(e) => upd('phone', e.target.value)}
          placeholder="+91 22 1234 5678"
        />
      </div>

      <div>
        <Label htmlFor="city">City</Label>
        <Input id="city" value={form.city} onChange={(e) => upd('city', e.target.value)} />
      </div>
      <div>
        <Label htmlFor="state">State</Label>
        <Input id="state" value={form.state} onChange={(e) => upd('state', e.target.value)} />
      </div>

      <div>
        <Label htmlFor="pincode">Pincode</Label>
        <Input
          id="pincode" value={form.pincode}
          onChange={(e) => upd('pincode', e.target.value)}
          maxLength={10}
        />
      </div>
      <div>
        <Label htmlFor="email">Email</Label>
        <Input
          id="email" type="email" value={form.email}
          onChange={(e) => upd('email', e.target.value)}
        />
      </div>

      <div className="col-span-2">
        <Label htmlFor="gstin">GSTIN</Label>
        <Input
          id="gstin" value={form.gstin}
          onChange={(e) => upd('gstin', e.target.value.toUpperCase())}
          placeholder="27ABCDE1234F1Z5"
          className="font-mono uppercase"
          maxLength={20}
        />
      </div>

      <div className="col-span-2">
        <Label htmlFor="address">Address</Label>
        <Input
          id="address" value={form.address}
          onChange={(e) => upd('address', e.target.value)}
          placeholder="Street, locality"
        />
      </div>

      {showPolicyKnobs && (
        <>
          <div className="col-span-2 mt-2 pt-3 border-t">
            <p className="text-xs uppercase tracking-wide text-muted-foreground font-medium">
              Branch policies
            </p>
          </div>
          <div>
            <Label htmlFor="deposit_pct">Deposit forfeiture %</Label>
            <Input
              id="deposit_pct" type="number" min={0} max={100} step="0.01"
              value={form.deposit_forfeiture_pct}
              onChange={(e) => upd('deposit_forfeiture_pct', e.target.value)}
            />
            <p className="text-[10px] text-muted-foreground mt-1">
              % of deposit retained on no-show. Remainder credited to patient wallet.
            </p>
          </div>
          <div className="flex items-end gap-2 pb-2">
            <label className="flex items-center gap-2 text-sm cursor-pointer">
              <input
                type="checkbox"
                checked={form.rec_whatsapp_enabled}
                onChange={(e) => upd('rec_whatsapp_enabled', e.target.checked)}
              />
              Send recommendation WhatsApps
            </label>
          </div>
        </>
      )}
    </div>
  )
}
