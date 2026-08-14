import * as React from "react"

import { cn } from "@/lib/utils"

type DialogContextValue = {
  open: boolean
  onOpenChange?: (open: boolean) => void
}

const DialogContext = React.createContext<DialogContextValue>({ open: false })

function Dialog({
  open = false,
  onOpenChange,
  children,
}: {
  open?: boolean
  onOpenChange?: (open: boolean) => void
  children: React.ReactNode
}) {
  return (
    <DialogContext.Provider value={{ open, onOpenChange }}>
      {children}
    </DialogContext.Provider>
  )
}

function DialogContent({
  className,
  side = "top",
  children,
}: React.ComponentProps<"div"> & { side?: "center" | "top" }) {
  const { open, onOpenChange } = React.useContext(DialogContext)

  if (!open) return null

  const isTop = side === "top"
  const wrapperCls = isTop
    ? "fixed inset-0 z-50 flex items-start justify-center p-4 pt-12 sm:pt-16"
    : "fixed inset-0 z-50 flex items-center justify-center p-4"
  const panelCls = isTop
    ? cn(
        "relative z-10 w-full rounded-xl border bg-background p-6 shadow-2xl",
        className
      )
    : cn(
        "relative z-10 w-full rounded-xl border bg-background p-6 shadow-xl",
        className
      )

  return (
    <div className={wrapperCls}>
      <button
        type="button"
        aria-label="Close dialog"
        className="absolute inset-0 bg-black/40"
        onClick={() => onOpenChange?.(false)}
      />
      <div role="dialog" aria-modal="true" className={panelCls}>
        {children}
      </div>
    </div>
  )
}

function DialogHeader({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("mb-4 flex flex-col gap-1.5", className)} {...props} />
}

function DialogTitle({ className, ...props }: React.ComponentProps<"h2">) {
  return <h2 className={cn("text-lg font-semibold text-foreground", className)} {...props} />
}

function DialogDescription({ className, ...props }: React.ComponentProps<"p">) {
  return <p className={cn("text-sm text-muted-foreground", className)} {...props} />
}

function DialogFooter({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      className={cn("mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end", className)}
      {...props}
    />
  )
}

export { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter }
