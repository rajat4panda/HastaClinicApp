/**
 * Sheet — Crest enterprise edition.
 *
 * Slides up from bottom (mobile-first), but visually rebuilt:
 *   • Title in Inter (was Fraunces) — 17px, weight 600, tighter letter-spacing
 *   • Description 13px slate (was 13px ink-500, same scale, cooler color)
 *   • Border-radius reduced to 16px (was 20px) — staff dashboard feel
 *   • Drag handle hairline-thin
 *   • Overlay deeper (cool slate vs warm ink) for stronger contrast
 *
 * Behavioral surface area unchanged.
 *   <Sheet open={open} onOpenChange={setOpen} title="Reschedule your visit">...</Sheet>
 */
import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'

export interface SheetProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  title?: string
  description?: string
  children: React.ReactNode
  closeOnOverlayClick?: boolean
}

export const Sheet: React.FC<SheetProps> = ({
  open,
  onOpenChange,
  title,
  description,
  children,
  closeOnOverlayClick = true,
}) => {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay
          onClick={closeOnOverlayClick ? undefined : e => e.preventDefault()}
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(15, 23, 42, 0.45)',
            animation: 'fadeIn var(--transition)',
            zIndex: 50,
          }}
        />
        <Dialog.Content
          onInteractOutside={closeOnOverlayClick ? undefined : e => e.preventDefault()}
          style={{
            position: 'fixed',
            left: 0,
            right: 0,
            bottom: 0,
            background: '#fff',
            borderRadius: '16px 16px 0 0',
            padding: '18px 20px 24px',
            border: '1px solid var(--color-border)',
            borderBottom: 'none',
            maxHeight: '90vh',
            overflowY: 'auto',
            animation: 'sheetIn var(--transition-drawer)',
            zIndex: 51,
            boxSizing: 'border-box',
            boxShadow: '0 -8px 32px rgba(15, 23, 42, 0.12)',
          }}
        >
          <div
            aria-hidden
            style={{
              width: 32,
              height: 3,
              background: 'var(--ink-300)',
              borderRadius: 'var(--radius-full)',
              margin: '0 auto 14px',
            }}
          />
          {title && (
            <Dialog.Title
              style={{
                fontFamily:    'var(--font-sans)',
                fontSize:      17,
                fontWeight:    600,
                color:         'var(--ink-900)',
                letterSpacing: '-0.015em',
                marginBottom:  description ? 4 : 14,
                lineHeight:    1.25,
              }}
            >
              {title}
            </Dialog.Title>
          )}
          {description && (
            <Dialog.Description
              style={{
                fontFamily:   'var(--font-sans)',
                fontSize:     13,
                color:        'var(--ink-500)',
                marginBottom: 16,
                lineHeight:   1.5,
              }}
            >
              {description}
            </Dialog.Description>
          )}
          {!title && (
            <Dialog.Title style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}>
              Sheet
            </Dialog.Title>
          )}
          {children}
        </Dialog.Content>
      </Dialog.Portal>
      <style>{`
        @keyframes fadeIn { from { opacity: 0 } to { opacity: 1 } }
        @keyframes sheetIn { from { transform: translateY(100%) } to { transform: translateY(0) } }
      `}</style>
    </Dialog.Root>
  )
}

export default Sheet
