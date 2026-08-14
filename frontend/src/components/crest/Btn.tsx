/**
 * Crest-style Btn — alternative to shadcn Button for new code.
 * Hasta's existing shadcn `Button` continues to work; use this when
 * building new pages in the Crest pattern.
 */
import React, { forwardRef } from 'react'
import styles from './Btn.module.css'

interface BtnProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'danger' | 'ghost'
  size?: 'sm' | 'md'
  loading?: boolean
  icon?: React.ReactNode
}

export const Btn = forwardRef<HTMLButtonElement, BtnProps>(
  ({ variant = 'primary', size = 'md', loading, icon, children, className, disabled, ...rest }, ref) => {
    const cls = [
      styles.btn,
      styles[variant],
      styles[`size_${size}`],
      className ?? '',
    ].filter(Boolean).join(' ')

    return (
      <button
        ref={ref}
        className={cls}
        disabled={disabled || loading}
        {...rest}
      >
        {loading ? <span className={styles.spinInline} /> : icon}
        {children}
      </button>
    )
  }
)
Btn.displayName = 'Btn'
