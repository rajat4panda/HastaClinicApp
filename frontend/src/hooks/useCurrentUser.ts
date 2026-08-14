/**
 * useCurrentUser.ts
 *
 * Thin wrapper around the Zustand authStore.
 * Provides the current user and role without coupling pages
 * directly to the store shape.
 *
 * Place at: src/hooks/useCurrentUser.ts
 */
import { useAuthStore } from '@/stores/authStore'

export function useCurrentUser() {
  const user = useAuthStore((s) => s.user)
  return { user }
}