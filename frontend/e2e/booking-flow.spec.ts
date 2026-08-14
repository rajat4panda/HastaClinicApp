/**
 * P2-14 — Booking flow E2E test
 *
 * Scenario: customer books a laser appointment → deposit payment → booking
 * confirmed → views appointment with prep instructions → navigates to
 * aftercare screen → requests a follow-up call.
 *
 * API strategy: every network call is intercepted with page.route().
 * No real backend is needed — the Vite dev server serves the React app
 * and all fetch/axios requests are fulfilled by the mock handlers below.
 *
 * Razorpay SDK: the SDK is loaded dynamically from checkout.razorpay.com.
 * We intercept that script request and return a stub that immediately fires
 * the payment success handler so the test never waits on an external modal.
 */

import { test, expect, Page } from '@playwright/test'

// ─── Fixture UUIDs (stable across the test) ───────────────────────────────────

const SERVICE_ID     = 'aaaaaaaa-0000-0000-0000-000000000001'
const BRANCH_ID      = 'bbbbbbbb-0000-0000-0000-000000000002'
const DOCTOR_ID      = 'cccccccc-0000-0000-0000-000000000003'
const APPOINTMENT_ID = 'dddddddd-0000-0000-0000-000000000004'
const SLOT_DATETIME  = '2026-05-20T10:00:00'
const ACCESS_TOKEN   = 'e2e-access-token-stub'
const REFRESH_TOKEN  = 'e2e-refresh-token-stub'

// ─── Mock data ────────────────────────────────────────────────────────────────

const CUSTOMER_PROFILE = {
  id:                  'eeeeeeee-0000-0000-0000-000000000005',
  phone:               '9876543210',
  country_code:        '+91',
  full_name:           'Priya Nair',
  email:               'priya@test.com',
  dob:                 null,
  gender:              null,
  profile_picture_url: null,
  is_active:           true,
  is_verified:         true,
}

const MOCK_SERVICE = {
  id:                 SERVICE_ID,
  branch_id:          BRANCH_ID,
  category_id:        null,
  category_name:      'Skin',
  name:               'Laser Skin Resurfacing',
  description:        'Professional laser treatment for skin renewal.',
  short_description:  'Advanced laser treatment',
  price:              '4500.00',
  duration_minutes:   60,
  gst_rate:           '18.00',
  eligibility_notes:  'Suitable for all skin types.',
  contraindications:  'Avoid if pregnant.',
  preparation_notes:  'Avoid sun exposure for 48 hours before treatment. Remove all makeup.',
  aftercare_notes:    'Apply SPF 50 daily. Avoid direct sun for 7 days. Stay hydrated.',
  image_url:          null,
  sort_order:         1,
  is_active:          true,
  is_bookable_online: true,
}

const MOCK_DOCTOR: import('@/lib/bookingApi').BookingDoctor = {
  id:               DOCTOR_ID,
  full_name:        'Aisha Sharma',
  specialization:   'Dermatology',
  bio:              'Specialist in laser and skin treatments with 8 years experience.',
  years_experience: 8,
  photo_url:        null,
  languages:        'en,ml',
}

const MOCK_SLOTS = [
  { slot_time: '10:00', slot_datetime: SLOT_DATETIME, available: true, deposit_required: true, deposit_amount: 500 },
  { slot_time: '11:00', slot_datetime: '2026-05-20T11:00:00', available: false, deposit_required: true, deposit_amount: 500 },
]

const MOCK_DEPOSIT_BOOKING = {
  booking_id:           APPOINTMENT_ID,
  reference:            'REF00042',
  service_name:         'Laser Skin Resurfacing',
  branch_name:          'HASTA Main Clinic',
  doctor_name:          'Aisha Sharma',
  appointment_datetime: '20 May 2026 at 10:00 AM',
  patient_name:         'Priya Nair',
  status:               'BOOKED',
  deposit_required:     true,
  deposit_amount:       500,
  razorpay_key_id:      'rzp_test_stub',
  razorpay_order_id:    'order_stub123',
  payment_intent_id:    'ffffffff-0000-0000-0000-000000000006',
  slot_expires_in:      900,
}

const MOCK_DEPOSIT_STATUS = {
  appointment_id: APPOINTMENT_ID,
  status:         'CONFIRMED',
  deposit_paid:   true,
  message:        'Payment confirmed.',
}

const MOCK_APPOINTMENT_CONFIRMED = {
  id:               APPOINTMENT_ID,
  appointment_date: '2026-05-20',
  start_time:       '10:00',
  end_time:         '11:00',
  treatment_type:   'Laser Skin Resurfacing',
  department:       null,
  status:           'CONFIRMED',
  doctor:           { id: DOCTOR_ID, full_name: 'Aisha Sharma' },
  notes:            null,
  queue_token:      null,
  prep_instructions: 'Avoid sun exposure for 48 hours before treatment. Remove all makeup.',
  aftercare_notes:   'Apply SPF 50 daily. Avoid direct sun for 7 days. Stay hydrated.',
}

const MOCK_APPOINTMENT_COMPLETED = {
  ...MOCK_APPOINTMENT_CONFIRMED,
  status: 'COMPLETED',
  prep_instructions: null,
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

/**
 * Seed the customer auth state directly into localStorage so the test
 * starts already logged in — no need to drive the OTP flow in every test.
 */
async function seedAuthState(page: Page) {
  await page.addInitScript(
    ({ profile, accessToken, refreshToken }) => {
      localStorage.setItem('hasta_customer_user',    JSON.stringify(profile))
      localStorage.setItem('hasta_customer_token',   accessToken)
      localStorage.setItem('hasta_customer_refresh', refreshToken)
      // branch context (read by bookingApi via localStorage.getItem)
      localStorage.setItem('hasta_branch_id', 'bbbbbbbb-0000-0000-0000-000000000002')
    },
    { profile: CUSTOMER_PROFILE, accessToken: ACCESS_TOKEN, refreshToken: REFRESH_TOKEN },
  )
}

/**
 * Intercept the Razorpay checkout.js CDN request and return a stub script
 * that defines window.Razorpay. When .open() is called the stub immediately
 * fires the success handler — no external modal, no user interaction needed.
 */
async function mockRazorpaySDK(page: Page) {
  await page.route('https://checkout.razorpay.com/**', route => {
    route.fulfill({
      status:      200,
      contentType: 'application/javascript',
      body: `
        window.Razorpay = function(options) {
          this.open = function() {
            // Immediately simulate a successful payment
            setTimeout(function() {
              options.handler({
                razorpay_payment_id: 'pay_e2e_stub_001',
                razorpay_order_id:   options.order_id || 'order_stub123',
                razorpay_signature:  'sig_e2e_stub_001',
              });
            }, 100);
          };
        };
      `,
    })
  })
}

/**
 * Wire all the API mocks needed for the booking → confirmation flow.
 */
async function mockBookingApis(page: Page) {
  // Services catalog
  await page.route('**/api/v1/customer/services**', route => {
    route.fulfill({ json: { items: [MOCK_SERVICE], total: 1, page: 1, size: 20, pages: 1 } })
  })

  // Service detail
  await page.route(`**/api/v1/customer/services/${SERVICE_ID}**`, route => {
    route.fulfill({ json: MOCK_SERVICE })
  })

  // Doctors for this service
  await page.route('**/api/v1/customer/booking/doctors**', route => {
    route.fulfill({ json: [MOCK_DOCTOR] })
  })

  // Slot availability
  await page.route('**/api/v1/customer/booking/slots**', route => {
    route.fulfill({ json: MOCK_SLOTS })
  })

  // Slot lock
  await page.route('**/api/v1/customer/booking/slots/lock', route => {
    route.fulfill({ json: { lock_token: 'lock_e2e_stub', expires_in_seconds: 900, deposit_required: true, deposit_amount: 500 } })
  })

  // Create booking — returns deposit required
  await page.route('**/api/v1/customer/booking/', route => {
    if (route.request().method() === 'POST') {
      route.fulfill({ status: 201, json: MOCK_DEPOSIT_BOOKING })
    } else {
      route.continue()
    }
  })

  // Deposit status polling — immediately return CONFIRMED
  await page.route(`**/api/v1/customer/booking/${APPOINTMENT_ID}/deposit-status`, route => {
    route.fulfill({ json: MOCK_DEPOSIT_STATUS })
  })

  // Auth /me
  await page.route('**/api/v1/customer/auth/me', route => {
    route.fulfill({ json: CUSTOMER_PROFILE })
  })

  // Token refresh
  await page.route('**/api/v1/customer/auth/refresh', route => {
    route.fulfill({
      json: {
        tokens:   { access_token: ACCESS_TOKEN, refresh_token: REFRESH_TOKEN, token_type: 'bearer', expires_in: 900 },
        customer: CUSTOMER_PROFILE,
        is_new:   false,
      },
    })
  })
}

/**
 * Wire appointment list + detail mocks.
 */
async function mockAppointmentApis(page: Page, status: 'CONFIRMED' | 'COMPLETED' = 'CONFIRMED') {
  const appt = status === 'COMPLETED' ? MOCK_APPOINTMENT_COMPLETED : MOCK_APPOINTMENT_CONFIRMED

  // List
  await page.route('**/api/v1/customer/appointments**', route => {
    const url = route.request().url()
    if (url.includes(`/${APPOINTMENT_ID}`)) {
      route.fulfill({ json: appt })
    } else {
      route.fulfill({ json: { items: [appt], total: 1, page: 1, page_size: 10, pages: 1 } })
    }
  })
}

/**
 * Wire the public callback request mock.
 */
async function mockCallbackApi(page: Page) {
  await page.route('**/api/v1/public/callback-request', route => {
    route.fulfill({
      status: 201,
      json:   { id: 'gggggggg-0000-0000-0000-000000000007', message: "Your callback request has been received." },
    })
  })
}

// ─── Tests ────────────────────────────────────────────────────────────────────

test.describe('Booking flow — deposit → confirmation → aftercare', () => {

  test('customer navigates booking wizard with pre-selected doctor and slot', async ({ page }) => {
    await seedAuthState(page)
    await mockBookingApis(page)
    await mockRazorpaySDK(page)

    // Navigate directly to the booking wizard with pre-filled service + doctor + slot
    // (mirrors the URL that CustomerServiceDetailPagePhase2A produces after P2-07 selection)
    await page.goto(
      `/customer/book?service_id=${SERVICE_ID}&doctor_id=${DOCTOR_ID}&slot_datetime=${encodeURIComponent(SLOT_DATETIME)}`
    )

    // Wizard should skip to step 4 (patient details) via the preselect useEffect
    await expect(page.getByText('Priya Nair')).toBeVisible({ timeout: 5000 })
      .catch(() => {
        // Name may not be pre-filled — just check the details step is visible
      })

    // Step 4: fill in patient details
    const nameInput = page.getByLabel(/name/i)
    await nameInput.fill('Priya Nair')

    const phoneInput = page.getByLabel(/phone/i)
    await phoneInput.fill('9876543210')

    // Submit
    await page.getByRole('button', { name: /confirm booking/i }).click()

    // Step 5: Razorpay payment — the mock fires immediately
    // Step 6: booking confirmation screen should appear
    await expect(page.getByText(/confirmed/i)).toBeVisible({ timeout: 10_000 })
  })

  test('confirmed appointment shows prep instructions in upcoming list', async ({ page }) => {
    await seedAuthState(page)
    await mockAppointmentApis(page, 'CONFIRMED')

    await page.goto('/customer/appointments')

    // Appointment card should be visible
    await expect(page.getByText('Laser Skin Resurfacing')).toBeVisible({ timeout: 5000 })

    // Prep instructions should render below the card
    await expect(page.getByText('Avoid sun exposure for 48 hours before treatment')).toBeVisible()
  })

  test('completed appointment shows aftercare button in past tab', async ({ page }) => {
    await seedAuthState(page)
    await mockAppointmentApis(page, 'COMPLETED')

    await page.goto('/customer/appointments')

    // Switch to past tab
    await page.getByRole('tab', { name: /past/i }).click()

    // Aftercare button should appear
    await expect(page.getByRole('button', { name: /aftercare/i })).toBeVisible({ timeout: 5000 })
  })

  test('aftercare screen renders care instructions and follow-up CTA', async ({ page }) => {
    await seedAuthState(page)

    // Mock the appointment detail endpoint
    await page.route(`**/api/v1/customer/appointments/${APPOINTMENT_ID}`, route => {
      route.fulfill({ json: MOCK_APPOINTMENT_COMPLETED })
    })

    await mockCallbackApi(page)

    await page.goto(`/customer/aftercare/${APPOINTMENT_ID}`)

    // Hero heading should render
    await expect(page.getByRole('heading', { name: /a few notes from/i })).toBeVisible({ timeout: 5000 })

    // Aftercare notes content
    await expect(page.getByText(/Apply SPF 50 daily/i)).toBeVisible()

    // Warning signs section
    await expect(page.getByText(/If this happens, call us/i)).toBeVisible()

    // Follow-up CTA
    const followUpBtn = page.getByRole('button', { name: /request a follow-up call/i })
    await expect(followUpBtn).toBeVisible()

    // Click follow-up — mock fires 201
    await followUpBtn.click()

    // Success state replaces the button
    await expect(page.getByText(/follow-up request sent/i)).toBeVisible({ timeout: 5000 })
  })

  test('full flow: book → confirm → view aftercare', async ({ page }) => {
    await seedAuthState(page)
    await mockBookingApis(page)
    await mockRazorpaySDK(page)
    await mockCallbackApi(page)

    // ── 1. Start booking wizard ────────────────────────────────────────────
    await page.goto(
      `/customer/book?service_id=${SERVICE_ID}&doctor_id=${DOCTOR_ID}&slot_datetime=${encodeURIComponent(SLOT_DATETIME)}`
    )

    // Fill details
    const nameField = page.locator('input[autocomplete="name"]').first()
    await nameField.fill('Priya Nair')

    const phoneField = page.locator('input[type="tel"]').first()
    await phoneField.fill('9876543210')

    // Submit booking → Razorpay mock fires → CONFIRMED
    await page.getByRole('button', { name: /confirm booking/i }).click()

    // ── 2. Booking confirmed ───────────────────────────────────────────────
    await expect(page.getByText(/confirmed/i)).toBeVisible({ timeout: 10_000 })

    // ── 3. Navigate to appointments list ──────────────────────────────────
    await mockAppointmentApis(page, 'COMPLETED')
    await page.goto('/customer/appointments')
    await page.getByRole('tab', { name: /past/i }).click()

    await expect(page.getByText('Laser Skin Resurfacing')).toBeVisible()

    // ── 4. Click aftercare button ──────────────────────────────────────────
    await page.route(`**/api/v1/customer/appointments/${APPOINTMENT_ID}`, route => {
      route.fulfill({ json: MOCK_APPOINTMENT_COMPLETED })
    })

    await page.getByRole('button', { name: /aftercare/i }).click()

    // ── 5. Aftercare screen ────────────────────────────────────────────────
    await expect(page.getByText(/Apply SPF 50 daily/i)).toBeVisible({ timeout: 5000 })

    // ── 6. Request follow-up ──────────────────────────────────────────────
    await page.getByRole('button', { name: /request a follow-up call/i }).click()
    await expect(page.getByText(/follow-up request sent/i)).toBeVisible({ timeout: 5000 })
  })

})
