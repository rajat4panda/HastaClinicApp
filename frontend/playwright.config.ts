import { defineConfig, devices } from '@playwright/test'

/**
 * HASTA Customer Portal — Playwright E2E config.
 *
 * Runs against the Vite dev server (port 3000). All API calls are intercepted
 * via page.route() in each test — no real backend is required, making this
 * suitable for CI on every PR.
 *
 * To run locally:
 *   npm run e2e            # headless
 *   npm run e2e:headed     # headed (watch the browser)
 *   npm run e2e:ui         # Playwright UI mode (best for debugging)
 */
export default defineConfig({
  testDir:    './e2e',
  timeout:    30_000,
  retries:    process.env.CI ? 2 : 0,
  workers:    process.env.CI ? 1 : undefined,
  reporter:   process.env.CI ? 'github' : 'list',

  use: {
    baseURL:          'http://localhost:3000',
    trace:            'on-first-retry',
    screenshot:       'only-on-failure',
    // Always use English locale so string assertions are deterministic
    locale:           'en-IN',
    timezoneId:       'Asia/Kolkata',
  },

  projects: [
    {
      name:  'chromium',
      use:   { ...devices['Desktop Chrome'] },
    },
  ],

  /**
   * Start Vite dev server before running tests.
   * VITE_API_URL is set to /api so all fetch('/api/...') calls go through
   * the same origin — Playwright intercepts them there.
   */
  webServer: {
    command:            'npm run dev',
    url:                'http://localhost:3000',
    reuseExistingServer: !process.env.CI,
    timeout:            60_000,
    env: {
      VITE_API_URL: '/api/v1',
    },
  },
})
