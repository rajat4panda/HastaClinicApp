/**
 * use-toast.ts — Lightweight singleton toast store (no Radix dependency).
 * Compatible with the toast() call pattern used across all Step 5 pages.
 *
 * Usage (inside React):
 *   const { toast } = useToast()
 *   toast({ title: "Saved!" })
 *
 * Usage (outside React, e.g. API error handlers):
 *   import { toast } from "@/hooks/use-toast"
 *   toast({ title: "Error", variant: "destructive" })
 */
import * as React from "react"

type ToastVariant = "default" | "destructive"

export interface ToastProps {
  id?: string
  title?: string
  description?: string
  variant?: ToastVariant
  duration?: number
}

interface ToastState extends Required<Omit<ToastProps, "duration">> {
  duration: number
  open: boolean
}

type Action =
  | { type: "ADD";    toast: ToastState }
  | { type: "DISMISS"; id: string }
  | { type: "REMOVE";  id: string }

const TOAST_LIMIT   = 5
const DEFAULT_DURATION = 4000
let count = 0
const genId = () => `toast-${++count}`

function reducer(state: ToastState[], action: Action): ToastState[] {
  switch (action.type) {
    case "ADD":     return [action.toast, ...state].slice(0, TOAST_LIMIT)
    case "DISMISS": return state.map(t => t.id === action.id ? { ...t, open: false } : t)
    case "REMOVE":  return state.filter(t => t.id !== action.id)
  }
}

// Singleton store — works outside React component tree
type Listener = (state: ToastState[]) => void
let memState: ToastState[] = []
const listeners = new Set<Listener>()

function dispatch(action: Action) {
  memState = reducer(memState, action)
  listeners.forEach(l => l(memState))
}

// Named export — call directly anywhere
export function toast(props: ToastProps) {
  const id       = props.id ?? genId()
  const duration = props.duration ?? DEFAULT_DURATION
  dispatch({
    type: "ADD",
    toast: {
      id,
      title:       props.title       ?? "",
      description: props.description ?? "",
      variant:     props.variant     ?? "default",
      duration,
      open: true,
    },
  })
  setTimeout(() => dispatch({ type: "DISMISS", id }), duration)
  setTimeout(() => dispatch({ type: "REMOVE",  id }), duration + 300)
  return id
}

// Hook — subscribe to toast state inside components
export function useToast() {
  const [toasts, setToasts] = React.useState<ToastState[]>(memState)

  React.useEffect(() => {
    listeners.add(setToasts)
    return () => { listeners.delete(setToasts) }
  }, [])

  return { toasts, toast, dismiss: (id: string) => dispatch({ type: "DISMISS", id }) }
}
