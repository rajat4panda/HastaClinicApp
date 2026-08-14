/**
 * HASTA — Animated Tabs Component
 *
 * Design: pill-style tabs with:
 *  • Smooth transition on the active pill (bg + shadow + teal text)
 *  • Full-width TabsList
 *  • Content fade-in + slide-up on tab switch
 *  • Accessible keyboard navigation (inherited from Radix)
 */
import * as React from "react"
import { Tabs as TabsPrimitive } from "radix-ui"
import { cn } from "@/lib/utils"

// ── Root ──────────────────────────────────────────────────────────────────────

function Tabs({
  className,
  ...props
}: React.ComponentProps<typeof TabsPrimitive.Root>) {
  return (
    <TabsPrimitive.Root
      data-slot="tabs"
      className={cn("flex flex-col gap-0", className)}
      {...props}
    />
  )
}

// ── List ──────────────────────────────────────────────────────────────────────

function TabsList({
  className,
  ...props
}: React.ComponentProps<typeof TabsPrimitive.List>) {
  return (
    <TabsPrimitive.List
      data-slot="tabs-list"
      className={cn(
        // Container: muted pill tray
        "inline-flex w-fit items-center gap-0.5",
        "rounded-xl bg-slate-100 p-1",
        "border border-slate-200/60",
        className
      )}
      {...props}
    />
  )
}

// ── Trigger ───────────────────────────────────────────────────────────────────

function TabsTrigger({
  className,
  ...props
}: React.ComponentProps<typeof TabsPrimitive.Trigger>) {
  return (
    <TabsPrimitive.Trigger
      data-slot="tabs-trigger"
      className={cn(
        // Base layout
        "relative inline-flex items-center justify-center gap-1.5",
        "whitespace-nowrap rounded-lg px-4 py-2",
        "text-sm font-medium",

        // Transitions — animate everything smoothly
        "transition-all duration-200 ease-out",

        // Default state: muted text, no background
        "text-slate-500",
        "hover:text-slate-700",

        // Active state: white pill + teal text + shadow
        "data-[state=active]:bg-white",
        "data-[state=active]:text-teal-700",
        "data-[state=active]:font-semibold",
        "data-[state=active]:shadow-[0_1px_3px_rgba(0,0,0,0.1),0_0_0_1px_rgba(0,0,0,0.04)]",

        // Scale on press
        "active:scale-[0.97]",

        // Disabled
        "disabled:pointer-events-none disabled:opacity-40",

        // Focus ring
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-500/40",

        // Icon sizing
        "[&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",

        className
      )}
      {...props}
    />
  )
}

// ── Content ───────────────────────────────────────────────────────────────────

function TabsContent({
  className,
  ...props
}: React.ComponentProps<typeof TabsPrimitive.Content>) {
  return (
    <TabsPrimitive.Content
      data-slot="tabs-content"
      className={cn(
        "flex-1 outline-none",
        // Animate in when tab becomes active
        "data-[state=active]:hasta-tab-content-in",
        className
      )}
      {...props}
    />
  )
}

export { Tabs, TabsList, TabsTrigger, TabsContent }
