/**
 * HASTA — App shell ("Aperture" console edition)                       S33-UI
 *
 * Structural change from the previous version: the shell is now an INSET
 * floating-panel layout. The sidebar and the content area are two separate
 * rounded white panels sitting on a cool neutral canvas, with the canvas
 * visible as a gutter around and between them.
 *
 * That also lets the sidebar stop being `position: fixed`. It is a plain flex
 * item now, so the old `marginLeft: var(--sidebar-width)` compensation on the
 * content column is gone — one less thing to keep in sync when the width
 * changes.
 *
 * Below 900px the sidebar reverts to a fixed overlay drawer with a scrim,
 * because a 264px panel on a phone leaves nothing for the content.
 *
 * Preserved verbatim: dark-mode toggle + persistence, sidebar collapse
 * persistence, responsive auto-collapse, the ⌘K binding, all routing/RBAC.
 */
import { useCallback, useEffect, useState } from 'react'
import { Outlet } from 'react-router-dom'
import { Sidebar } from '@/components/layout/Sidebar'
import { TopBar } from '@/components/layout/TopBar'
import { useUiStore } from '@/stores/uiStore'
import styles from './AppLayout.module.css'

// ── Dark mode hook ────────────────────────────────────────────────────────────
const THEME_KEY = 'hasta_theme'

function useDarkMode() {
  const [dark, setDark] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false
    const stored = localStorage.getItem(THEME_KEY)
    if (stored) return stored === 'dark'
    return window.matchMedia('(prefers-color-scheme: dark)').matches
  })

  useEffect(() => {
    const root = document.documentElement
    if (dark) {
      root.setAttribute('data-theme', 'dark')
      root.classList.add('dark')   // also satisfies Tailwind `dark:` variants
      localStorage.setItem(THEME_KEY, 'dark')
    } else {
      root.removeAttribute('data-theme')
      root.classList.remove('dark')
      localStorage.setItem(THEME_KEY, 'light')
    }
  }, [dark])

  return { dark, toggle: useCallback(() => setDark(d => !d), []) }
}

// ── Sidebar collapse hook (responsive) ────────────────────────────────────────
const COLLAPSE_KEY = 'hasta_sidebar_collapsed'

function useResponsiveCollapse() {
  const setSidebar = useUiStore(s => s.setSidebar)

  // Initialise from storage; auto-collapse on narrow viewports
  useEffect(() => {
    const stored = localStorage.getItem(COLLAPSE_KEY)
    if (stored !== null) {
      setSidebar(stored !== 'true')
      return
    }
    if (window.innerWidth <= 1180) setSidebar(false)
  }, [setSidebar])

  // Auto-collapse when viewport narrows
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 1180px)')
    const handler = (e: MediaQueryListEvent) => {
      if (e.matches) setSidebar(false)
    }
    mq.addEventListener('change', handler)
    return () => mq.removeEventListener('change', handler)
  }, [setSidebar])
}

// ── Mobile detection (drives the drawer behaviour) ───────────────────────────
function useIsMobile() {
  const [mobile, setMobile] = useState<boolean>(
    () => typeof window !== 'undefined' && window.matchMedia('(max-width: 900px)').matches
  )
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 900px)')
    const handler = (e: MediaQueryListEvent) => setMobile(e.matches)
    mq.addEventListener('change', handler)
    return () => mq.removeEventListener('change', handler)
  }, [])
  return mobile
}

// ── ⌘K binding ────────────────────────────────────────────────────────────────
function useCommandPalette() {
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
        e.preventDefault()
        document.getElementById('hasta-search')?.focus()
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [])
}

// ── Sidebar state persistence ────────────────────────────────────────────────
function useSidebarPersistence() {
  useEffect(() => {
    const unsub = useUiStore.subscribe((state, prev) => {
      if (state.sidebarOpen !== prev.sidebarOpen) {
        localStorage.setItem(COLLAPSE_KEY, String(!state.sidebarOpen))
      }
    })
    return unsub
  }, [])
}

// ── Component ─────────────────────────────────────────────────────────────────
export function AppLayout() {
  const sidebarOpen = useUiStore(s => s.sidebarOpen)
  const setSidebar  = useUiStore(s => s.setSidebar)
  const { dark, toggle: toggleDark } = useDarkMode()
  const isMobile = useIsMobile()

  useResponsiveCollapse()
  useSidebarPersistence()
  useCommandPalette()

  // On mobile the drawer is open only when explicitly opened; close it on Esc.
  useEffect(() => {
    if (!isMobile || !sidebarOpen) return
    const onEsc = (e: KeyboardEvent) => { if (e.key === 'Escape') setSidebar(false) }
    window.addEventListener('keydown', onEsc)
    return () => window.removeEventListener('keydown', onEsc)
  }, [isMobile, sidebarOpen, setSidebar])

  return (
    <div className={styles.shell}>
      <Sidebar mobile={isMobile} />

      {/* Scrim — only rendered for the mobile drawer */}
      {isMobile && sidebarOpen && (
        <div
          className={styles.scrim}
          onClick={() => setSidebar(false)}
          aria-hidden
        />
      )}

      <div className={styles.main}>
        <TopBar dark={dark} toggleDark={toggleDark} />
        <main className={styles.content}>
          <Outlet />
        </main>
      </div>
    </div>
  )
}
