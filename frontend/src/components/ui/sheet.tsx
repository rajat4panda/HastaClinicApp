import * as React from "react";

function SheetFrame({
  children,
  className = "",
}: React.PropsWithChildren<{ className?: string }>) {
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/40 p-4 pt-12 sm:pt-16">
      <div className={`flex max-h-[calc(100vh-6rem)] w-full max-w-2xl flex-col overflow-hidden rounded-xl bg-white shadow-2xl ${className}`}>
        {children}
      </div>
    </div>
  );
}

export function Sheet({
  open,
  children,
}: React.PropsWithChildren<{ open?: boolean; onOpenChange?: (open: boolean) => void }>) {
  return open ? <SheetFrame>{children}</SheetFrame> : null;
}

export function SheetContent({
  children,
  className,
}: React.PropsWithChildren<{ side?: "left" | "right" | "top" | "bottom"; className?: string }>) {
  return <div className={className}>{children}</div>;
}

export function SheetHeader({ children, className }: React.PropsWithChildren<{ className?: string }>) {
  return <div className={`border-b p-4 ${className ?? ""}`}>{children}</div>;
}

export function SheetTitle({ children, className }: React.PropsWithChildren<{ className?: string }>) {
  return <h2 className={`text-lg font-semibold ${className ?? ""}`}>{children}</h2>;
}

export function SheetDescription({ children, className }: React.PropsWithChildren<{ className?: string }>) {
  return <p className={`mt-1 text-sm text-slate-600 ${className ?? ""}`}>{children}</p>;
}

export function SheetFooter({ children, className }: React.PropsWithChildren<{ className?: string }>) {
  return <div className={`border-t p-4 ${className ?? ""}`}>{children}</div>;
}

export function SheetTrigger({
  children,
  asChild = false,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { asChild?: boolean }) {
  if (asChild && React.isValidElement(children)) {
    return React.cloneElement(children as React.ReactElement<any>, props);
  }
  return (
    <button type="button" {...props}>
      {children}
    </button>
  );
}

export function SheetClose({
  children,
  asChild = false,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { asChild?: boolean }) {
  if (asChild && React.isValidElement(children)) {
    return React.cloneElement(children as React.ReactElement<any>, props);
  }
  return (
    <button type="button" {...props}>
      {children}
    </button>
  );
}
