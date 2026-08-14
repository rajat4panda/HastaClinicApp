/**
 * useServiceKit — S20.
 *
 * Hooks for the per-service "treatment kit" (the S19 service_consumables link),
 * plus a small inventory-items hook used to populate the kit item picker.
 *
 * Endpoints (admin, BRANCH_MGR / SUPER_ADMIN):
 *   GET  /admin/services/:id/consumables
 *   PUT  /admin/services/:id/consumables   { items: [{ inventory_item_id, quantity }] }
 *   GET  /inventory/items                   (reused for the picker)
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import axios from '@/lib/axios'

export interface KitItem {
  id:                string
  inventory_item_id: string
  item_name:         string
  unit:              string
  quantity:          number | string
}

export interface InventoryItemOption {
  id:            string
  name:          string
  sku:           string
  unit:          string
  current_stock: number
}

export interface KitItemInput {
  inventory_item_id: string
  quantity:          number
}

export const serviceKitKey = (serviceId: string) =>
  ['service-kit', serviceId] as const

export function useServiceKit(serviceId: string | null, enabled = true) {
  return useQuery<KitItem[]>({
    queryKey: serviceKitKey(serviceId ?? 'none'),
    enabled:  !!serviceId && enabled,
    queryFn:  () =>
      axios.get(`/admin/services/${serviceId}/consumables`).then(r => r.data),
  })
}

/** Inventory items in the active branch, for the kit picker. */
export function useInventoryItemsForKit(enabled = true) {
  return useQuery<InventoryItemOption[]>({
    queryKey: ['inv-items', 'kit-picker'],
    enabled,
    queryFn:  () => axios.get('/inventory/items').then(r => r.data),
  })
}

export function useSaveServiceKit(serviceId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (items: KitItemInput[]) =>
      axios
        .put(`/admin/services/${serviceId}/consumables`, { items })
        .then(r => r.data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: serviceKitKey(serviceId) })
    },
  })
}
