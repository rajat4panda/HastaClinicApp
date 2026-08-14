/**
 * HASTA — UI state Zustand store.
 * Sidebar open/close, active modal, branch context.
 */
import { create } from 'zustand'

interface UiState {
  sidebarOpen:      boolean
  activeBranchId:   string | null
  toasts:           Toast[]

  toggleSidebar: ()                   => void
  setSidebar:    (open: boolean)       => void
  setBranch:     (id: string | null)   => void
  addToast:      (toast: Omit<Toast, 'id'>) => void
  removeToast:   (id: string)          => void
}

export interface Toast {
  id:       string
  title:    string
  message?: string
  variant:  'success' | 'error' | 'warning' | 'info'
}

let toastCounter = 0

export const useUiStore = create<UiState>()((set) => ({
  sidebarOpen:    true,
  activeBranchId: null,
  toasts:         [],

  toggleSidebar: () => set((s) => ({ sidebarOpen: !s.sidebarOpen })),
  setSidebar:    (open) => set({ sidebarOpen: open }),
  setBranch:     (id)   => set({ activeBranchId: id }),

  addToast: (toast) => {
    const id = String(++toastCounter)
    set((s) => ({ toasts: [...s.toasts, { ...toast, id }] }))
    setTimeout(() => {
      set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }))
    }, 5000)
  },

  removeToast: (id) =>
    set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}))
