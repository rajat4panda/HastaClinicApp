/**
 * HASTA — Axios instance with JWT interceptor.
 *
 * Always prefer same-origin relative API paths in the browser.
 * Docker hostnames like `backend` only resolve inside the Docker network,
 * not in the user's browser on the host machine.
 */
import axios from 'axios'
import { useAuthStore } from '@/stores/authStore'

function resolveApiBaseUrl(): string {
  const envValue = (import.meta.env.VITE_API_URL ?? '').trim()

  if (!envValue) return '/api/v1'

  // Safe relative paths are always allowed.
  if (envValue.startsWith('/')) return envValue

  // In browser builds, container-only hostnames must never be used directly.
  try {
    const parsed = new URL(envValue)
    const blockedHosts = new Set(['backend', 'hasta_api', 'postgres', 'redis'])
    if (typeof window !== 'undefined' && blockedHosts.has(parsed.hostname)) {
      return parsed.pathname || '/api/v1'
    }
    return envValue
  } catch {
    return '/api/v1'
  }
}

const api = axios.create({
  baseURL: resolveApiBaseUrl(),
  withCredentials: true,
  timeout: 30_000,
})

api.interceptors.request.use((config) => {
  const { accessToken, activeBranchId, user } = useAuthStore.getState()
  if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`
  // P3-15: Super Admin branch context — backend reads X-Branch-Id to scope queries
  if (user?.role === 'SUPER_ADMIN' && activeBranchId) {
    config.headers['X-Branch-Id'] = activeBranchId
  }
  return config
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      useAuthStore.getState().clearAuth()
      if (!window.location.pathname.includes('/login')) {
        window.location.href = '/login'
      }
    }
    return Promise.reject(error)
  },
)

export default api
