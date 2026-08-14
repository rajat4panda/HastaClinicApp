/**
 * HASTA Customer — Axios instance (Step C1).
 * Separate from the staff api client. Uses customer tokens exclusively.
 * On 401, redirects to /customer/login instead of /login.
 *
 * baseURL is always a same-origin relative path.
 * Docker-internal hostnames (backend, hasta_api, etc.) are blocked in the
 * browser exactly as in src/lib/axios.ts — they only resolve inside the
 * Docker network, never in the user's browser.
 */
import axios from 'axios'
import { customerStorage } from '@/customer/lib/customerStorage'

const BLOCKED_HOSTS = new Set(['backend', 'hasta_api', 'postgres', 'redis'])

function resolveCustomerBaseUrl(): string {
  // Hard-coded fallback — always safe for browser use.
  const DEFAULT = '/api/v1/customer'

  // Only check VITE_API_URL; PROXY_TARGET must never reach the browser.
  const raw = (import.meta.env.VITE_API_URL ?? '').trim()
  if (!raw) return DEFAULT

  // Relative paths are always safe.
  if (raw.startsWith('/')) {
    return raw.replace(/\/+$/, '') + '/customer'
  }

  // Absolute URLs must not point at Docker-internal hosts.
  try {
    const parsed = new URL(raw)
    if (typeof window !== 'undefined' && BLOCKED_HOSTS.has(parsed.hostname)) {
      // Strip host — keep only the path portion, append /customer.
      return (parsed.pathname.replace(/\/+$/, '') || '/api/v1') + '/customer'
    }
    return raw.replace(/\/+$/, '') + '/customer'
  } catch {
    return DEFAULT
  }
}

const customerApi = axios.create({
  baseURL: resolveCustomerBaseUrl(),
  withCredentials: true,
  timeout: 30_000,
})

customerApi.interceptors.request.use((config) => {
  const token = customerStorage.loadAccessToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

customerApi.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config

    // Attempt silent refresh on first 401
    if (
      error.response?.status === 401 &&
      !originalRequest._retried &&
      customerStorage.loadRefreshToken()
    ) {
      originalRequest._retried = true
      try {
        const { data } = await axios.post('/api/v1/customer/auth/refresh', {
          refresh_token: customerStorage.loadRefreshToken(),
        })
        customerStorage.saveTokens(data.access_token, data.refresh_token)
        originalRequest.headers.Authorization = `Bearer ${data.access_token}`
        return customerApi(originalRequest)
      } catch {
        customerStorage.clear()
        window.location.href = '/customer/login'
      }
    }

    if (error.response?.status === 401) {
      customerStorage.clear()
      if (!window.location.pathname.includes('/customer/login')) {
        window.location.href = '/customer/login'
      }
    }

    return Promise.reject(error)
  },
)

export default customerApi
