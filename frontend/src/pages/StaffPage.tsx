/**
 * StaffPage — Step 7
 * Lists all staff for current branch. Clicking a row shows their
 * weekly schedule and today's availability / booked slots.
 */
import { useState } from 'react'
import { format } from 'date-fns'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Users, Clock, CalendarCheck, ChevronRight, Save, Plus, Pencil, KeyRound, Power } from 'lucide-react'
import axios from '@/lib/axios'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogDescription,
} from '@/components/ui/dialog'
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { useUpdateStaff, useResetStaffPassword } from '@/hooks/useStaffAdmin'
import StaffFormDialog, { type StaffFormValue } from '@/components/staff/StaffFormDialog'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

const ROLE_COLORS: Record<string, string> = {
  DOCTOR:        'bg-teal-100 text-teal-800',
  FRONT_DESK:    'bg-blue-100 text-blue-800',
  CASHIER:       'bg-purple-100 text-purple-800',
  BRANCH_MGR:    'bg-amber-100 text-amber-800',
  INVENTORY_MGR: 'bg-slate-100 text-slate-700',
  SUPER_ADMIN:   'bg-red-100 text-red-700',
}

interface StaffMember {
  id: string
  full_name: string
  email: string
  phone: string | null
  role: string
  is_active: boolean
  schedules: { day_of_week: number; start_time: string; end_time: string; is_active: boolean }[]
}

interface Availability {
  is_working_day: boolean
  schedule_start: string | null
  schedule_end: string | null
  is_on_leave: boolean
  leave_reason: string | null
  booked_slots: { start: string; end: string; appointment_id: string }[]
}

function useStaff() {
  return useQuery<StaffMember[]>({
    queryKey: ['staff'],
    queryFn: () => axios.get('/staff').then(r => r.data),
  })
}

function useAvailability(userId: string | null, date: string) {
  return useQuery<Availability>({
    queryKey: ['staff-availability', userId, date],
    queryFn: () => axios.get(`/staff/${userId}/availability?date=${date}`).then(r => r.data),
    enabled: !!userId,
  })
}

export default function StaffPage() {
  const { user } = useCurrentUser()
  const isAdmin = ['SUPER_ADMIN', 'BRANCH_MGR'].includes(user?.role ?? '')
  const qc = useQueryClient()

  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [avDate, setAvDate] = useState(format(new Date(), 'yyyy-MM-dd'))
  const [editSchedule, setEditSchedule] = useState(false)
  const [scheduleSlots, setScheduleSlots] = useState<
    { day_of_week: number; start_time: string; end_time: string; is_active: boolean }[]
  >([])
  // S23 — staff CRUD
  const [formDialog, setFormDialog]   = useState<{ mode: 'create' | 'edit'; staff?: StaffFormValue } | null>(null)
  const [reveal, setReveal]           = useState<{ password: string; name: string } | null>(null)
  const [confirmReset, setConfirmReset] = useState<StaffMember | null>(null)

  const { data: staff = [], isLoading } = useStaff()
  const { data: availability } = useAvailability(selectedId, avDate)

  const selected = staff.find(s => s.id === selectedId) ?? null

  function openStaff(s: StaffMember) {
    setSelectedId(s.id)
    setEditSchedule(false)
    setScheduleSlots(
      DAYS.map((_, i) => {
        const existing = s.schedules.find(x => x.day_of_week === i)
        return {
          day_of_week: i,
          start_time:  existing?.start_time ?? '09:00',
          end_time:    existing?.end_time   ?? '18:00',
          is_active:   existing?.is_active  ?? false,
        }
      })
    )
  }

  const saveSchedule = useMutation({
    mutationFn: () =>
      axios.put(`/staff/${selectedId}/schedule`, {
        slots: scheduleSlots.filter(s => s.is_active),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['staff'] })
      setEditSchedule(false)
    },
  })

  // S23 — activate/deactivate + admin password reset
  const toggleActive = useUpdateStaff(selectedId ?? '')
  const resetPw      = useResetStaffPassword()

  function handleToggleActive() {
    if (!selected) return
    toggleActive.mutate(
      { is_active: !selected.is_active },
      {
        onSuccess: () => toast({
          title: selected.is_active ? 'Staff deactivated' : 'Staff reactivated',
          description: selected.full_name,
        }),
        onError: (e: any) => toast({
          title: 'Could not update',
          description: e?.response?.data?.detail ?? 'Please try again.',
          variant: 'destructive',
        }),
      },
    )
  }

  function handleResetPassword(s: StaffMember) {
    resetPw.mutate(s.id, {
      onSuccess: (res) => { setConfirmReset(null); setReveal({ password: res.temporary_password, name: s.full_name }) },
      onError: (e: any) => {
        setConfirmReset(null)
        toast({ title: 'Could not reset password',
                description: e?.response?.data?.detail ?? 'Please try again.',
                variant: 'destructive' })
      },
    })
  }

  return (
    <div className="flex h-full gap-4 p-6">
      {/* Left — staff list */}
      <div className="w-80 flex flex-col gap-3 shrink-0">
        <div className="flex items-center justify-between">
          <h1 className="text-xl font-semibold flex items-center gap-2">
            <Users className="h-5 w-5 text-teal-600" />
            Staff
          </h1>
          {isAdmin ? (
            <Button size="sm" onClick={() => setFormDialog({ mode: 'create' })}>
              <Plus className="h-4 w-4 mr-1" /> Add
            </Button>
          ) : (
            <span className="text-xs text-muted-foreground">{staff.length} members</span>
          )}
        </div>

        <div className="flex flex-col gap-1 overflow-y-auto">
          {isLoading && (
            <p className="text-sm text-muted-foreground text-center py-8">Loading…</p>
          )}
          {staff.map(s => (
            <button
              key={s.id}
              onClick={() => openStaff(s)}
              className={cn(
                'flex items-center gap-3 rounded-lg px-3 py-2.5 text-left transition-colors',
                selectedId === s.id
                  ? 'bg-teal-50 border border-teal-200'
                  : 'hover:bg-gray-50 border border-transparent'
              )}
            >
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-slate-100 text-sm font-medium text-slate-700">
                {s.full_name.split(' ').map(n => n[0]).join('').slice(0, 2).toUpperCase()}
              </div>
              <div className="flex-1 min-w-0">
                <div className="text-sm font-medium truncate">{s.full_name}</div>
                <div className="flex items-center gap-1.5 mt-0.5">
                  <Badge className={cn('text-[10px] px-1.5 py-0', ROLE_COLORS[s.role] ?? '')}>
                    {s.role.replace('_', ' ')}
                  </Badge>
                  {!s.is_active && (
                    <span className="text-[10px] text-red-500">Inactive</span>
                  )}
                </div>
              </div>
              <ChevronRight className="h-4 w-4 text-gray-400 shrink-0" />
            </button>
          ))}
        </div>
      </div>

      {/* Right — detail panel */}
      <div className="flex-1 min-w-0">
        {!selected ? (
          <div className="flex h-full items-center justify-center text-muted-foreground text-sm">
            Select a staff member to view their schedule
          </div>
        ) : (
          <div className="flex flex-col gap-4">
            {/* Header */}
            <div className="flex items-start justify-between">
              <div>
                <h2 className="text-lg font-semibold">{selected.full_name}</h2>
                <p className="text-sm text-muted-foreground">{selected.email}</p>
              </div>
              {isAdmin && (
                <div className="flex items-center gap-2">
                  <Button variant="outline" size="sm" onClick={() => setEditSchedule(e => !e)}>
                    {editSchedule ? 'Cancel' : 'Edit Schedule'}
                  </Button>
                  <Button
                    variant="outline" size="sm"
                    onClick={() => setFormDialog({ mode: 'edit', staff: {
                      id: selected.id, full_name: selected.full_name, email: selected.email,
                      phone: selected.phone, role: selected.role, is_active: selected.is_active,
                    } })}
                  >
                    <Pencil className="h-3.5 w-3.5 mr-1" /> Edit
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => setConfirmReset(selected)}>
                    <KeyRound className="h-3.5 w-3.5 mr-1" /> Reset password
                  </Button>
                  <Button
                    variant="outline" size="sm"
                    onClick={handleToggleActive}
                    disabled={toggleActive.isPending}
                    className={selected.is_active ? 'text-red-600' : 'text-teal-700'}
                  >
                    <Power className="h-3.5 w-3.5 mr-1" />
                    {selected.is_active ? 'Deactivate' : 'Activate'}
                  </Button>
                </div>
              )}
            </div>

            {/* Weekly schedule */}
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium flex items-center gap-2">
                  <Clock className="h-4 w-4 text-teal-600" />
                  Weekly Schedule
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="space-y-2">
                  {DAYS.map((day, i) => {
                    const slot = scheduleSlots[i]
                    const existing = selected.schedules.find(s => s.day_of_week === i)
                    return (
                      <div key={day} className="flex items-center gap-3">
                        <div className="w-24 text-sm text-muted-foreground">{day}</div>
                        {editSchedule ? (
                          <>
                            <input
                              type="checkbox"
                              checked={slot?.is_active ?? false}
                              onChange={e => {
                                const updated = [...scheduleSlots]
                                updated[i] = { ...updated[i], is_active: e.target.checked }
                                setScheduleSlots(updated)
                              }}
                              className="h-4 w-4 rounded"
                            />
                            {slot?.is_active && (
                              <>
                                <Input
                                  type="time"
                                  value={slot.start_time}
                                  onChange={e => {
                                    const updated = [...scheduleSlots]
                                    updated[i] = { ...updated[i], start_time: e.target.value }
                                    setScheduleSlots(updated)
                                  }}
                                  className="w-28 h-7 text-xs"
                                />
                                <span className="text-xs text-muted-foreground">to</span>
                                <Input
                                  type="time"
                                  value={slot.end_time}
                                  onChange={e => {
                                    const updated = [...scheduleSlots]
                                    updated[i] = { ...updated[i], end_time: e.target.value }
                                    setScheduleSlots(updated)
                                  }}
                                  className="w-28 h-7 text-xs"
                                />
                              </>
                            )}
                          </>
                        ) : existing ? (
                          <span className="text-sm text-emerald-700 font-medium">
                            {existing.start_time.slice(0, 5)} — {existing.end_time.slice(0, 5)}
                          </span>
                        ) : (
                          <span className="text-sm text-muted-foreground">Off</span>
                        )}
                      </div>
                    )
                  })}
                </div>
                {editSchedule && (
                  <Button
                    size="sm"
                    className="mt-4 bg-teal-600 hover:bg-teal-700 text-white"
                    onClick={() => saveSchedule.mutate()}
                    disabled={saveSchedule.isPending}
                  >
                    <Save className="h-3.5 w-3.5 mr-1.5" />
                    {saveSchedule.isPending ? 'Saving…' : 'Save Schedule'}
                  </Button>
                )}
              </CardContent>
            </Card>

            {/* Daily availability */}
            <Card>
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between">
                  <CardTitle className="text-sm font-medium flex items-center gap-2">
                    <CalendarCheck className="h-4 w-4 text-teal-600" />
                    Availability
                  </CardTitle>
                  <Input
                    type="date"
                    value={avDate}
                    onChange={e => setAvDate(e.target.value)}
                    className="w-36 h-7 text-xs"
                  />
                </div>
              </CardHeader>
              <CardContent>
                {!availability ? (
                  <p className="text-sm text-muted-foreground">Loading…</p>
                ) : availability.is_on_leave ? (
                  <div className="rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
                    On leave{availability.leave_reason ? ` — ${availability.leave_reason}` : ''}
                  </div>
                ) : !availability.is_working_day ? (
                  <div className="rounded-lg bg-slate-50 border border-slate-200 px-4 py-3 text-sm text-slate-600">
                    Not scheduled on this day
                  </div>
                ) : (
                  <div className="space-y-2">
                    <p className="text-xs text-muted-foreground">
                      Working hours: {availability.schedule_start?.slice(0, 5)} — {availability.schedule_end?.slice(0, 5)}
                    </p>
                    {availability.booked_slots.length === 0 ? (
                      <p className="text-sm text-emerald-700">No bookings — fully available</p>
                    ) : (
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead className="text-xs">Start</TableHead>
                            <TableHead className="text-xs">End</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {availability.booked_slots.map(slot => (
                            <TableRow key={slot.appointment_id}>
                              <TableCell className="text-xs">{slot.start}</TableCell>
                              <TableCell className="text-xs">{slot.end}</TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        )}
      </div>

      {/* S23 — Create / Edit dialog */}
      {formDialog && (
        <StaffFormDialog
          mode={formDialog.mode}
          staff={formDialog.staff}
          actorRole={user?.role ?? ''}
          onClose={() => setFormDialog(null)}
          onCreated={(password, name) => setReveal({ password, name })}
        />
      )}

      {/* S23 — Reset-password confirm */}
      <Dialog open={!!confirmReset} onOpenChange={(o) => !o && setConfirmReset(null)}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Reset password?</DialogTitle>
            <DialogDescription>
              This issues a new one-time temporary password for{' '}
              <strong>{confirmReset?.full_name}</strong> and forces them to set a new one on
              next login. Their current password stops working immediately.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setConfirmReset(null)}>Cancel</Button>
            <Button
              onClick={() => confirmReset && handleResetPassword(confirmReset)}
              disabled={resetPw.isPending}
            >
              {resetPw.isPending ? 'Resetting…' : 'Reset password'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* S23 — One-time temporary password reveal */}
      <Dialog open={!!reveal} onOpenChange={(o) => !o && setReveal(null)}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Temporary password</DialogTitle>
            <DialogDescription>
              Share this one-time password with <strong>{reveal?.name}</strong>. They&rsquo;ll be
              asked to set their own on first login. It won&rsquo;t be shown again.
            </DialogDescription>
          </DialogHeader>
          <div className="flex items-center justify-between rounded-lg border bg-gray-50 px-3 py-2.5">
            <code className="text-base font-mono tracking-wide">{reveal?.password}</code>
            <Button
              variant="outline" size="sm"
              onClick={() => {
                if (reveal?.password) {
                  navigator.clipboard?.writeText(reveal.password)
                  toast({ title: 'Copied', description: 'Temporary password copied to clipboard.' })
                }
              }}
            >
              Copy
            </Button>
          </div>
          <DialogFooter>
            <Button onClick={() => setReveal(null)}>Done</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
