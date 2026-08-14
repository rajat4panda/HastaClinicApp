/**
 * RoomsPage — Step 7
 * Manage treatment rooms and equipment for the current branch.
 */
import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { DoorOpen, Wrench, Plus, Pencil, Check, X } from 'lucide-react'
import axios from '@/lib/axios'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter,
} from '@/components/ui/dialog'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useCurrentUser } from '@/hooks/useCurrentUser'

interface Room {
  id: string
  name: string
  code: string
  floor: string | null
  capacity: number
  is_active: boolean
  notes: string | null
}

interface Equipment {
  id: string
  name: string
  code: string
  category: string | null
  is_active: boolean
  notes: string | null
}

const EMPTY_ROOM = { name: '', code: '', floor: '', capacity: 1, notes: '' }
const EMPTY_EQUIP = { name: '', code: '', category: '', notes: '' }

function useRooms() {
  return useQuery<Room[]>({
    queryKey: ['rooms'],
    queryFn: () => axios.get('/staff/rooms').then(r => r.data),
  })
}

function useEquipment() {
  return useQuery<Equipment[]>({
    queryKey: ['equipment'],
    queryFn: () => axios.get('/staff/equipment').then(r => r.data),
  })
}

export default function RoomsPage() {
  const { user } = useCurrentUser()
  const isAdmin = ['SUPER_ADMIN', 'BRANCH_MGR'].includes(user?.role ?? '')
  const qc = useQueryClient()

  // Rooms state
  const [roomDialog, setRoomDialog] = useState(false)
  const [editingRoom, setEditingRoom] = useState<Room | null>(null)
  const [roomForm, setRoomForm] = useState(EMPTY_ROOM)

  // Equipment state
  const [equipDialog, setEquipDialog] = useState(false)
  const [editingEquip, setEditingEquip] = useState<Equipment | null>(null)
  const [equipForm, setEquipForm] = useState(EMPTY_EQUIP)

  const { data: rooms = [], isLoading: roomsLoading } = useRooms()
  const { data: equipment = [], isLoading: equipLoading } = useEquipment()

  // Room mutations
  const createRoom = useMutation({
    mutationFn: (data: typeof EMPTY_ROOM) => axios.post('/staff/rooms', data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['rooms'] }); setRoomDialog(false) },
  })
  const updateRoom = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<typeof EMPTY_ROOM> }) =>
      axios.patch(`/staff/rooms/${id}`, data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['rooms'] }); setRoomDialog(false) },
  })
  const toggleRoom = useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) =>
      axios.patch(`/staff/rooms/${id}`, { is_active: active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['rooms'] }),
  })

  // Equipment mutations
  const createEquip = useMutation({
    mutationFn: (data: typeof EMPTY_EQUIP) => axios.post('/staff/equipment', data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['equipment'] }); setEquipDialog(false) },
  })
  const updateEquip = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<typeof EMPTY_EQUIP> }) =>
      axios.patch(`/staff/equipment/${id}`, data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['equipment'] }); setEquipDialog(false) },
  })
  const toggleEquip = useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) =>
      axios.patch(`/staff/equipment/${id}`, { is_active: active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['equipment'] }),
  })

  function openNewRoom() {
    setEditingRoom(null)
    setRoomForm(EMPTY_ROOM)
    setRoomDialog(true)
  }
  function openEditRoom(r: Room) {
    setEditingRoom(r)
    setRoomForm({ name: r.name, code: r.code, floor: r.floor ?? '', capacity: r.capacity, notes: r.notes ?? '' })
    setRoomDialog(true)
  }
  function submitRoom() {
    if (editingRoom) updateRoom.mutate({ id: editingRoom.id, data: roomForm })
    else createRoom.mutate(roomForm)
  }

  function openNewEquip() {
    setEditingEquip(null)
    setEquipForm(EMPTY_EQUIP)
    setEquipDialog(true)
  }
  function openEditEquip(e: Equipment) {
    setEditingEquip(e)
    setEquipForm({ name: e.name, code: e.code, category: e.category ?? '', notes: e.notes ?? '' })
    setEquipDialog(true)
  }
  function submitEquip() {
    if (editingEquip) updateEquip.mutate({ id: editingEquip.id, data: equipForm })
    else createEquip.mutate(equipForm)
  }

  return (
    <div className="flex flex-col h-full gap-4 p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Rooms & Equipment</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          Manage treatment rooms and equipment for resource conflict prevention
        </p>
      </div>

      <Tabs defaultValue="rooms" className="flex-1">
        <TabsList className="w-fit">
          <TabsTrigger value="rooms" className="flex items-center gap-1.5">
            <DoorOpen className="h-4 w-4" /> Rooms
          </TabsTrigger>
          <TabsTrigger value="equipment" className="flex items-center gap-1.5">
            <Wrench className="h-4 w-4" /> Equipment
          </TabsTrigger>
        </TabsList>

        {/* ── Rooms tab ─────────────────────────────────────────────────── */}
        <TabsContent value="rooms" className="mt-4">
          <div className="flex items-center justify-between mb-3">
            <span className="text-sm text-muted-foreground">{rooms.length} room{rooms.length !== 1 ? 's' : ''}</span>
            {isAdmin && (
              <Button size="sm" onClick={openNewRoom}
                className="bg-teal-600 hover:bg-teal-700 text-white gap-1.5">
                <Plus className="h-4 w-4" /> Add Room
              </Button>
            )}
          </div>

          <div className="rounded-lg border overflow-hidden">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Code</TableHead>
                  <TableHead>Name</TableHead>
                  <TableHead>Floor</TableHead>
                  <TableHead>Capacity</TableHead>
                  <TableHead>Status</TableHead>
                  {isAdmin && <TableHead />}
                </TableRow>
              </TableHeader>
              <TableBody>
                {roomsLoading && (
                  <TableRow><TableCell colSpan={6} className="text-center text-muted-foreground py-8">Loading…</TableCell></TableRow>
                )}
                {rooms.map(r => (
                  <TableRow key={r.id}>
                    <TableCell className="font-mono text-xs">{r.code}</TableCell>
                    <TableCell className="font-medium">{r.name}</TableCell>
                    <TableCell className="text-muted-foreground text-sm">{r.floor ?? '—'}</TableCell>
                    <TableCell className="text-sm">{r.capacity}</TableCell>
                    <TableCell>
                      <Badge className={r.is_active
                        ? 'bg-emerald-100 text-emerald-800'
                        : 'bg-slate-100 text-slate-500'}>
                        {r.is_active ? 'Active' : 'Inactive'}
                      </Badge>
                    </TableCell>
                    {isAdmin && (
                      <TableCell className="text-right">
                        <div className="flex items-center justify-end gap-2">
                          <Button variant="ghost" size="sm" onClick={() => openEditRoom(r)}>
                            <Pencil className="h-3.5 w-3.5" />
                          </Button>
                          <Button variant="ghost" size="sm"
                            onClick={() => toggleRoom.mutate({ id: r.id, active: !r.is_active })}>
                            {r.is_active
                              ? <X className="h-3.5 w-3.5 text-red-500" />
                              : <Check className="h-3.5 w-3.5 text-emerald-600" />}
                          </Button>
                        </div>
                      </TableCell>
                    )}
                  </TableRow>
                ))}
                {!roomsLoading && rooms.length === 0 && (
                  <TableRow><TableCell colSpan={6} className="text-center text-muted-foreground py-8">No rooms added yet</TableCell></TableRow>
                )}
              </TableBody>
            </Table>
          </div>
        </TabsContent>

        {/* ── Equipment tab ──────────────────────────────────────────────── */}
        <TabsContent value="equipment" className="mt-4">
          <div className="flex items-center justify-between mb-3">
            <span className="text-sm text-muted-foreground">{equipment.length} item{equipment.length !== 1 ? 's' : ''}</span>
            {isAdmin && (
              <Button size="sm" onClick={openNewEquip}
                className="bg-teal-600 hover:bg-teal-700 text-white gap-1.5">
                <Plus className="h-4 w-4" /> Add Equipment
              </Button>
            )}
          </div>

          <div className="rounded-lg border overflow-hidden">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Code</TableHead>
                  <TableHead>Name</TableHead>
                  <TableHead>Category</TableHead>
                  <TableHead>Status</TableHead>
                  {isAdmin && <TableHead />}
                </TableRow>
              </TableHeader>
              <TableBody>
                {equipLoading && (
                  <TableRow><TableCell colSpan={5} className="text-center text-muted-foreground py-8">Loading…</TableCell></TableRow>
                )}
                {equipment.map(e => (
                  <TableRow key={e.id}>
                    <TableCell className="font-mono text-xs">{e.code}</TableCell>
                    <TableCell className="font-medium">{e.name}</TableCell>
                    <TableCell className="text-muted-foreground text-sm">{e.category ?? '—'}</TableCell>
                    <TableCell>
                      <Badge className={e.is_active
                        ? 'bg-emerald-100 text-emerald-800'
                        : 'bg-slate-100 text-slate-500'}>
                        {e.is_active ? 'Active' : 'Inactive'}
                      </Badge>
                    </TableCell>
                    {isAdmin && (
                      <TableCell className="text-right">
                        <div className="flex items-center justify-end gap-2">
                          <Button variant="ghost" size="sm" onClick={() => openEditEquip(e)}>
                            <Pencil className="h-3.5 w-3.5" />
                          </Button>
                          <Button variant="ghost" size="sm"
                            onClick={() => toggleEquip.mutate({ id: e.id, active: !e.is_active })}>
                            {e.is_active
                              ? <X className="h-3.5 w-3.5 text-red-500" />
                              : <Check className="h-3.5 w-3.5 text-emerald-600" />}
                          </Button>
                        </div>
                      </TableCell>
                    )}
                  </TableRow>
                ))}
                {!equipLoading && equipment.length === 0 && (
                  <TableRow><TableCell colSpan={5} className="text-center text-muted-foreground py-8">No equipment added yet</TableCell></TableRow>
                )}
              </TableBody>
            </Table>
          </div>
        </TabsContent>
      </Tabs>

      {/* Room dialog */}
      <Dialog open={roomDialog} onOpenChange={setRoomDialog}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>{editingRoom ? 'Edit Room' : 'Add Room'}</DialogTitle>
          </DialogHeader>
          <div className="grid gap-3 py-2">
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label className="text-xs">Name *</Label>
                <Input value={roomForm.name}
                  onChange={e => setRoomForm(f => ({ ...f, name: e.target.value }))}
                  placeholder="Laser Room 1" />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Code *</Label>
                <Input value={roomForm.code}
                  onChange={e => setRoomForm(f => ({ ...f, code: e.target.value.toUpperCase() }))}
                  placeholder="R01" className="font-mono" />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label className="text-xs">Floor</Label>
                <Input value={roomForm.floor}
                  onChange={e => setRoomForm(f => ({ ...f, floor: e.target.value }))}
                  placeholder="Ground" />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Capacity</Label>
                <Input type="number" min={1} value={roomForm.capacity}
                  onChange={e => setRoomForm(f => ({ ...f, capacity: Number(e.target.value) }))} />
              </div>
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Notes</Label>
              <Input value={roomForm.notes}
                onChange={e => setRoomForm(f => ({ ...f, notes: e.target.value }))}
                placeholder="Optional notes" />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setRoomDialog(false)}>Cancel</Button>
            <Button onClick={submitRoom}
              disabled={!roomForm.name || !roomForm.code || createRoom.isPending || updateRoom.isPending}
              className="bg-teal-600 hover:bg-teal-700 text-white">
              {editingRoom ? 'Save Changes' : 'Create Room'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Equipment dialog */}
      <Dialog open={equipDialog} onOpenChange={setEquipDialog}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>{editingEquip ? 'Edit Equipment' : 'Add Equipment'}</DialogTitle>
          </DialogHeader>
          <div className="grid gap-3 py-2">
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label className="text-xs">Name *</Label>
                <Input value={equipForm.name}
                  onChange={e => setEquipForm(f => ({ ...f, name: e.target.value }))}
                  placeholder="CO2 Laser" />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Code *</Label>
                <Input value={equipForm.code}
                  onChange={e => setEquipForm(f => ({ ...f, code: e.target.value.toUpperCase() }))}
                  placeholder="LASER-01" className="font-mono" />
              </div>
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Category</Label>
              <Input value={equipForm.category}
                onChange={e => setEquipForm(f => ({ ...f, category: e.target.value }))}
                placeholder="Laser, Aesthetic, Diagnostic…" />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Notes</Label>
              <Input value={equipForm.notes}
                onChange={e => setEquipForm(f => ({ ...f, notes: e.target.value }))}
                placeholder="Optional notes" />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setEquipDialog(false)}>Cancel</Button>
            <Button onClick={submitEquip}
              disabled={!equipForm.name || !equipForm.code || createEquip.isPending || updateEquip.isPending}
              className="bg-teal-600 hover:bg-teal-700 text-white">
              {editingEquip ? 'Save Changes' : 'Create Equipment'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
