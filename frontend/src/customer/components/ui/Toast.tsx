/**
 * Toast — Crest enterprise edition.
 *
 * Visual changes:
 *   • Rectangular with 8px radius (was full pill) — reads as enterprise
 *     feedback strip, not consumer chip
 *   • Larger surface, sub-shadow for elevation off bg
 *   • Crest semantic palette
 *
 * Behavioral surface area unchanged.
 *   <Toast open={open} onOpenChange={setOpen}
 *          message="Your visit on 24 April is confirmed."
 *          variant="success" />
 *
 * Mount <ToastProvider> once at the app root (CustomerLayout already does).
 */
import * as React from 'react'
import * as ToastPrimitive from '@radix-ui/react-toast'

export type ToastVariant = 'success' | 'error' | 'neutral' | 'warning'

export interface ToastProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  message: string
  variant?: ToastVariant
  duration?: number
  action?: { label: string; onClick: () => void }
}

const variantStyles: Record<ToastVariant, React.CSSProperties> = {
  success: { background: 'var(--color-green)', color: '#fff' },
  error:   { background: 'var(--color-red)',   color: '#fff' },
  warning: { background: 'var(--color-amber)', color: '#fff' },
  neutral: { background: 'var(--ink-900)',     color: '#fff' },
}

export const Toast: React.FC<ToastProps> = ({
  open,
  onOpenChange,
  message,
  variant = 'neutral',
  duration = 4000,
  action,
}) => (
  <ToastPrimitive.Root
    open={open}
    onOpenChange={onOpenChange}
    duration={duration}
    style={{
      display:      'flex',
      alignItems:   'center',
      gap:          12,
      padding:      '10px 14px',
      borderRadius: 'var(--radius-md)',
      fontFamily:   'var(--font-sans)',
      fontSize:     13,
      fontWeight:   500,
      letterSpacing:'-0.005em',
      maxWidth:     420,
      minWidth:     280,
      boxShadow:    'var(--shadow-lg)',
      ...variantStyles[variant],
    }}
  >
    <ToastPrimitive.Description style={{ flex: 1 }}>
      {message}
    </ToastPrimitive.Description>
    {action && (
      <ToastPrimitive.Action altText={action.label} asChild>
        <button
          onClick={action.onClick}
          style={{
            background:    'transparent',
            border:        'none',
            color:         'inherit',
            fontFamily:    'inherit',
            fontSize:      12.5,
            fontWeight:    600,
            cursor:        'pointer',
            padding:       '4px 8px',
            borderRadius:  'var(--radius-sm)',
            opacity:       0.92,
            letterSpacing: '0.02em',
          }}
        >
          {action.label}
        </button>
      </ToastPrimitive.Action>
    )}
  </ToastPrimitive.Root>
)

/** Mount once at the app root. CustomerLayout already wraps children with this. */
export const ToastProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <ToastPrimitive.Provider swipeDirection="down">
    {children}
    <ToastPrimitive.Viewport
      style={{
        position:       'fixed',
        bottom:         24,
        left:           0,
        right:          0,
        display:        'flex',
        flexDirection:  'column',
        alignItems:     'center',
        gap:            8,
        padding:        16,
        listStyle:      'none',
        zIndex:         60,
        margin:         0,
      }}
    />
  </ToastPrimitive.Provider>
)

export default Toast
