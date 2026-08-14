import * as React from "react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

type AlertDialogContextValue = {
  open: boolean
  onOpenChange?: (open: boolean) => void
}

const AlertDialogContext = React.createContext<AlertDialogContextValue>({ open: false })

function AlertDialog({
  open = false,
  onOpenChange,
  children,
}: {
  open?: boolean
  onOpenChange?: (open: boolean) => void
  children: React.ReactNode
}) {
  return (
    <AlertDialogContext.Provider value={{ open, onOpenChange }}>
      {children}
    </AlertDialogContext.Provider>
  )
}

function AlertDialogContent({
  className,
  children,
}: React.ComponentProps<"div">) {
  const { open, onOpenChange } = React.useContext(AlertDialogContext)

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center p-4 pt-12 sm:pt-16">
      <button
        type="button"
        aria-label="Close alert dialog"
        className="absolute inset-0 bg-black/40"
        onClick={() => onOpenChange?.(false)}
      />
      <div
        role="alertdialog"
        aria-modal="true"
        className={cn(
          "relative z-10 w-full max-w-md rounded-xl border bg-background p-6 shadow-xl",
          className
        )}
      >
        {children}
      </div>
    </div>
  )
}

function AlertDialogHeader({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("flex flex-col gap-1.5", className)} {...props} />
}

function AlertDialogTitle({ className, ...props }: React.ComponentProps<"h2">) {
  return <h2 className={cn("text-lg font-semibold text-foreground", className)} {...props} />
}

function AlertDialogDescription({ className, ...props }: React.ComponentProps<"p">) {
  return <p className={cn("text-sm text-muted-foreground", className)} {...props} />
}

function AlertDialogFooter({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("mt-4 flex justify-end gap-2", className)} {...props} />
}

function AlertDialogCancel({ className, ...props }: React.ComponentProps<typeof Button>) {
  const { onOpenChange } = React.useContext(AlertDialogContext)
  return (
    <Button
      type="button"
      variant="outline"
      className={cn(className)}
      onClick={(event) => {
        props.onClick?.(event)
        if (!event.defaultPrevented) onOpenChange?.(false)
      }}
      {...props}
    />
  )
}

function AlertDialogAction({ className, ...props }: React.ComponentProps<typeof Button>) {
  const { onOpenChange } = React.useContext(AlertDialogContext)
  return (
    <Button
      type="button"
      className={cn(className)}
      onClick={(event) => {
        props.onClick?.(event)
        if (!event.defaultPrevented) onOpenChange?.(false)
      }}
      {...props}
    />
  )
}

export {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
}
