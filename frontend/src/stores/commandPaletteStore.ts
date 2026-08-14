/**
 * commandPaletteStore — S24.
 *
 * Tiny global toggle for the ⌘K command palette, so the TopBar search box,
 * the global ⌘K shortcut (in AppLayout), and the palette component all share
 * one open-state without prop-drilling.
 */
import { create } from 'zustand'

interface CommandPaletteState {
  open:    boolean
  setOpen: (open: boolean) => void
  toggle:  () => void
}

export const useCommandPaletteStore = create<CommandPaletteState>((set) => ({
  open:    false,
  setOpen: (open) => set({ open }),
  toggle:  () => set((s) => ({ open: !s.open })),
}))
