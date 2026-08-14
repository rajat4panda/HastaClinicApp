import React, { Suspense } from 'react'
import ReactDOM from 'react-dom/client'
import { RouterProvider } from 'react-router-dom'
import { QueryClientProvider } from '@tanstack/react-query'
import { ReactQueryDevtools } from '@tanstack/react-query-devtools'
import { router } from './router'
import { queryClient } from './lib/queryClient'
import { LoadingSpinner } from './components/ui/LoadingSpinner'
import { Toaster } from './components/ui/toaster'
import { captureAttribution } from './lib/attribution'
import './styles/globals.css'

// S6 — capture ad attribution from URL params + cookies on first page
// load. Stored in sessionStorage (first-touch wins). Available to any
// later form submit via withAttribution() from lib/attribution.
captureAttribution()

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <Suspense fallback={<LoadingSpinner fullPage size="lg" message="Loading HASTA…" />}>
        <RouterProvider router={router} />
      </Suspense>
      <Toaster />
      {import.meta.env.DEV && <ReactQueryDevtools initialIsOpen={false} />}
    </QueryClientProvider>
  </React.StrictMode>,
)
