/**
 * StaffFormDialog — S23.
 *
 * Create or edit a staff member. On create, the parent is handed the one-time
 * temporary password (via onCreated) to reveal. Branch picker shows only for
 * SUPER_ADMIN (a BRANCH_MGR is scoped server-side to their own branch); the
 * SUPER_ADMIN role option is hidden for non–super-admins.
 */
import { useState } from 'react'
import { Loader2 } from 'lucide-react'

import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useBranches } from '@/api/branches'
import { useCreateStaff, useUpdateStaff } from '@/hooks/useStaffAdmin'

const ALL_ROLES = ['DOCTOR', 'FRONT_DESK', 'CASHIER', 'INVENTORY_MGR', 'BRANCH_MGR', 'SUPER_ADMIN']

export interface StaffFormValue {
  id?:        string
  full_name?: string
  email?:     string
  phone?:     string | null
  role?:      string
  is_active?: boolean
}

export default function StaffFormDialog({
  mode,
  staff,
  actorRole,
  onClose,
  onCreated,
}: {
  mode: 'create' | 'edit'
  staff?: StaffFormValue
  actorRole: string
  onClose: () => void
  onCreated: (tempPassword: string, name: string) => void
}) {
  const isSuper = actorRole === 'SUPER_ADMIN'
  const roleOptions = ALL_ROLES.filter((r) => isSuper || r !== 'SUPER_ADMIN')

  const { data: branches = [] } = useBranches(false, { enabled: isSuper })

  const [fullName, setFullName] = useState(staff?.full_name ?? '')
  const [email, setEmail]       = useState(staff?.email ?? '')
  const [phone, setPhone]       = useState(staff?.phone ?? '')
  const [role, setRole]         = useState(staff?.role ?? 'FRONT_DESK')
  const [branchId, setBranchId] = useState<string>('')
  const [isActive, setIsActive] = useState(staff?.is_active ?? true)
  const [error, setError]       = useState<string | undefined>()

  const createMut = useCreateStaff()
  const updateMut = useUpdateStaff(staff?.id ?? '')
  const pending = createMut.isPending || updateMut.isPending

  const onErr = (e: any) =>
    setError(e?.response?.data?.detail ?? 'Something went wrong. Please try again.')

  const submit = () => {
    setError(undefined)
    if (!fullName.trim()) { setError('Full name is required.'); return }

    if (mode === 'create') {
      if (!email.trim() || !email.includes('@')) { setError('A valid email is required.'); return }
      if (isSuper && role !== 'SUPER_ADMIN' && !branchId) { setError('Please select a branch.'); return }
      createMut.mutate(
        {
          full_name: fullName.trim(),
          email:     email.trim(),
          phone:     phone.trim() || null,
          role,
          branch_id: isSuper && role !== 'SUPER_ADMIN' ? branchId : undefined,
        },
        {
          onSuccess: (res) => { onCreated(res.temporary_password, res.user.full_name); onClose() },
          onError:   onErr,
        },
      )
    } else {
      updateMut.mutate(
        {
          full_name: fullName.trim(),
          email:     email.trim() || undefined,
          phone:     phone.trim() || null,
          role,
          branch_id: isSuper && branchId ? branchId : undefined,
          is_active: isActive,
        },
        { onSuccess: onClose, onError: onErr },
      )
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{mode === 'create' ? 'Add staff member' : 'Edit staff member'}</DialogTitle>
        </DialogHeader>

        <div className="flex flex-col gap-3 py-1">
          <div>
            <Label>Full name</Label>
            <Input value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="e.g. Dr. Asha Rao" />
          </div>
          <div>
            <Label>Email</Label>
            <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@clinic.in" />
          </div>
          <div>
            <Label>Phone</Label>
            <Input value={phone ?? ''} onChange={(e) => setPhone(e.target.value)} placeholder="Optional" />
          </div>
          <div>
            <Label>Role</Label>
            <select
              className="mt-1 w-full rounded-md border px-3 py-2 text-sm"
              value={role}
              onChange={(e) => setRole(e.target.value)}
            >
              {roleOptions.map((r) => (
                <option key={r} value={r}>{r.replace('_', ' ')}</option>
              ))}
            </select>
          </div>

          {isSuper && role !== 'SUPER_ADMIN' && (
            <div>
              <Label>Branch</Label>
              <select
                className="mt-1 w-full rounded-md border px-3 py-2 text-sm"
                value={branchId}
                onChange={(e) => setBranchId(e.target.value)}
              >
                <option value="">{mode === 'edit' ? 'Keep current branch' : 'Select a branch…'}</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>{b.name}</option>
                ))}
              </select>
            </div>
          )}

          {mode === 'edit' && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
              Active
            </label>
          )}

          {error && <p className="text-sm text-red-600">{error}</p>}
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button onClick={submit} disabled={pending}>
            {pending ? <><Loader2 className="mr-1 h-4 w-4 animate-spin" /> Saving…</>
                     : mode === 'create' ? 'Create staff' : 'Save changes'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
