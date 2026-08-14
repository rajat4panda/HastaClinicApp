/**
 * ServiceKitDialog — S20.
 *
 * Manage a service's "treatment kit": the inventory items (and quantities)
 * deducted from stock each time the service is completed (S19 backend).
 *
 * Replace-all UX: the dialog shows the current kit, the admin edits the full
 * list, and Save sends the whole set to PUT /admin/services/:id/consumables.
 *
 * Styling mirrors the Services catalogue dialogs (Editorial Wellness tokens,
 * `text-input` class, monsoon save button) for visual consistency.
 */
import { useEffect, useMemo, useState } from 'react'
import { Loader2, Plus, Trash2, Package } from 'lucide-react'

import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription,
} from '@/components/ui/dialog'
import { toast } from '@/hooks/use-toast'
import {
  useServiceKit,
  useInventoryItemsForKit,
  useSaveServiceKit,
  type KitItemInput,
} from '@/hooks/useServiceKit'

interface Row {
  inventory_item_id: string
  quantity:          string   // kept as string for controlled input; coerced on save
}

export default function ServiceKitDialog({
  service,
  onClose,
}: {
  service: { id: string; name: string }
  onClose: () => void
}) {
  const kit   = useServiceKit(service.id)
  const items = useInventoryItemsForKit()
  const save  = useSaveServiceKit(service.id)

  const [rows, setRows]         = useState<Row[]>([])
  const [hydrated, setHydrated] = useState(false)

  // Hydrate the editable rows once, from the loaded kit.
  useEffect(() => {
    if (kit.data && !hydrated) {
      setRows(kit.data.map(k => ({
        inventory_item_id: k.inventory_item_id,
        quantity:          String(k.quantity),
      })))
      setHydrated(true)
    }
  }, [kit.data, hydrated])

  const itemOptions = items.data ?? []
  const itemById = useMemo(
    () => Object.fromEntries(itemOptions.map(i => [i.id, i])),
    [itemOptions],
  )

  const chosenIds     = rows.map(r => r.inventory_item_id).filter(Boolean)
  const hasDuplicates = new Set(chosenIds).size !== chosenIds.length
  const allRowsValid  = rows.every(r => r.inventory_item_id && Number(r.quantity) > 0)
  const canSave       = hydrated && allRowsValid && !hasDuplicates && !save.isPending

  const addRow    = () => setRows(r => [...r, { inventory_item_id: '', quantity: '1' }])
  const removeRow = (i: number) => setRows(r => r.filter((_, idx) => idx !== i))
  const setRow    = (i: number, patch: Partial<Row>) =>
    setRows(r => r.map((row, idx) => (idx === i ? { ...row, ...patch } : row)))

  const handleSave = () => {
    if (!canSave) return
    const payload: KitItemInput[] = rows.map(r => ({
      inventory_item_id: r.inventory_item_id,
      quantity:          Number(r.quantity),
    }))
    save.mutate(payload, {
      onSuccess: () => {
        toast({ title: 'Treatment kit saved',
                description: `Updated consumables for "${service.name}".` })
        onClose()
      },
      onError: () => toast({
        title: 'Could not save kit',
        description: 'Please check the items and quantities, then try again.',
        variant: 'destructive',
      }),
    })
  }

  const loading = kit.isLoading || items.isLoading
  const noInventory = !items.isLoading && itemOptions.length === 0

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        className="max-w-2xl p-0 max-h-[calc(100vh-6rem)] overflow-hidden flex flex-col"
        style={{ background: 'var(--linen-50)' }}
      >
        <DialogHeader
          className="px-6 pt-6 pb-4"
          style={{ background: 'white', borderBottom: '1px solid var(--linen-300)' }}
        >
          <DialogTitle
            className="m-0"
            style={{ fontFamily: 'var(--font-display)', fontSize: 20, color: 'var(--ink-900)' }}
          >
            Treatment kit
          </DialogTitle>
          <DialogDescription className="mt-1" style={{ color: 'var(--ink-500)', fontSize: 13 }}>
            Items deducted from stock each time &ldquo;{service.name}&rdquo; is completed.
          </DialogDescription>
        </DialogHeader>

        <div className="flex-1 overflow-y-auto px-6 py-5">
          {loading ? (
            <div className="flex items-center justify-center py-12" style={{ color: 'var(--ink-400)' }}>
              <Loader2 size={20} className="animate-spin" />
            </div>
          ) : noInventory ? (
            <div
              className="rounded-xl px-4 py-8 text-center"
              style={{ background: 'white', border: '1px dashed var(--linen-300)', color: 'var(--ink-500)' }}
            >
              <Package size={22} style={{ margin: '0 auto 8px', color: 'var(--ink-300)' }} />
              <div style={{ fontSize: 14 }}>No inventory items in this branch yet.</div>
              <div style={{ fontSize: 12, marginTop: 4 }}>
                Add items under Inventory first, then define this service&rsquo;s kit.
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              {rows.length === 0 && (
                <div
                  className="rounded-xl px-4 py-8 text-center"
                  style={{ background: 'white', border: '1px dashed var(--linen-300)', color: 'var(--ink-500)' }}
                >
                  <Package size={22} style={{ margin: '0 auto 8px', color: 'var(--ink-300)' }} />
                  <div style={{ fontSize: 14 }}>No consumables yet.</div>
                  <div style={{ fontSize: 12, marginTop: 4 }}>
                    Add the items used each time this service is performed.
                  </div>
                </div>
              )}

              {rows.map((row, i) => {
                const chosen = row.inventory_item_id ? itemById[row.inventory_item_id] : undefined
                const dup =
                  !!row.inventory_item_id &&
                  chosenIds.filter(id => id === row.inventory_item_id).length > 1
                return (
                  <div
                    key={i}
                    className="flex items-end gap-2 rounded-xl px-3 py-3"
                    style={{ background: 'white', border: '1px solid var(--linen-200)' }}
                  >
                    {/* Item picker */}
                    <div className="flex-1 min-w-0">
                      <label style={{ fontSize: 11, color: 'var(--ink-500)' }}>Item</label>
                      <select
                        className="text-input cursor-pointer"
                        value={row.inventory_item_id}
                        onChange={(e) => setRow(i, { inventory_item_id: e.target.value })}
                        style={dup ? { borderColor: 'var(--kumkum-400)' } : undefined}
                      >
                        <option value="">Select an item…</option>
                        {itemOptions.map(opt => (
                          <option key={opt.id} value={opt.id}>
                            {opt.name} · {opt.sku} ({opt.current_stock} {opt.unit} in stock)
                          </option>
                        ))}
                      </select>
                    </div>

                    {/* Quantity */}
                    <div style={{ width: 120 }}>
                      <label style={{ fontSize: 11, color: 'var(--ink-500)' }}>
                        Qty{chosen ? ` (${chosen.unit})` : ''}
                      </label>
                      <input
                        type="number"
                        min="0"
                        step="0.01"
                        className="text-input"
                        value={row.quantity}
                        onChange={(e) => setRow(i, { quantity: e.target.value })}
                      />
                    </div>

                    {/* Remove */}
                    <button
                      onClick={() => removeRow(i)}
                      aria-label="Remove item"
                      className="inline-flex items-center justify-center rounded-full transition-colors duration-decisive"
                      style={{
                        width: 34, height: 34, marginBottom: 1,
                        background: 'white', border: '1px solid var(--linen-300)',
                        color: 'var(--kumkum-600)',
                      }}
                      onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--kumkum-50)' }}
                      onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                )
              })}

              {hasDuplicates && (
                <div style={{ fontSize: 12, color: 'var(--kumkum-600)' }}>
                  Each item can only appear once — please merge the duplicates.
                </div>
              )}

              <button
                onClick={addRow}
                className="inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-[13px] transition-colors duration-decisive"
                style={{
                  background: 'white', border: '1px solid var(--linen-300)',
                  color: 'var(--ink-700)', fontWeight: 500,
                }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
              >
                <Plus size={13} /> Add item
              </button>
            </div>
          )}
        </div>

        {/* Footer */}
        <div
          className="flex items-center justify-end gap-2 px-6 py-4"
          style={{ background: 'white', borderTop: '1px solid var(--linen-300)' }}
        >
          <button
            onClick={onClose}
            className="inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-[13px] transition-colors duration-decisive"
            style={{ background: 'transparent', color: 'var(--ink-600)', fontWeight: 500 }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
          >
            Cancel
          </button>
          <button
            onClick={handleSave}
            disabled={!canSave}
            className="inline-flex items-center gap-1.5 rounded-full px-5 py-2 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50 disabled:cursor-not-allowed"
            style={{
              background: 'var(--mon-800)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
            }}
          >
            {save.isPending ? (
              <><Loader2 size={13} className="animate-spin" /> Saving…</>
            ) : (
              <>Save kit</>
            )}
          </button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
