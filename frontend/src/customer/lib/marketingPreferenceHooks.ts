/**
 * HASTA Customer — Marketing preference hooks (S16.5-lite).
 *
 * Separate from profileHooks.ts because marketing prefs are a distinct
 * compliance surface (DPDP/GDPR) from transactional notifications.
 * Keeping them isolated means a future change to one doesn't accidentally
 * touch the other.
 *
 * Optimistic-update strategy
 * --------------------------
 * The customer toggles a switch; we immediately update the cache so the
 * UI flips instantly, then send the PATCH. If the server rejects, we
 * roll back the optimistic update. This matches the rest of the customer
 * profile UX (immediate response, server is source of truth).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import customerApi from '@/customer/lib/customerApi'
import type {
  MarketingPreferencesResponse,
  MarketingPreferencesUpdate,
} from '@/customer/types'

const MARKETING_KEY = ['customer', 'marketing-preferences']

export function useMarketingPreferences() {
  return useQuery<MarketingPreferencesResponse>({
    queryKey: MARKETING_KEY,
    queryFn:  async () => {
      const { data } = await customerApi.get('/profile/marketing-preferences')
      return data
    },
    // Marketing prefs change rarely — 5-min stale window is fine and
    // saves a request on each profile-page mount within a session.
    staleTime: 5 * 60 * 1000,
  })
}

export function useUpdateMarketingPreferences() {
  const qc = useQueryClient()

  return useMutation<
    MarketingPreferencesResponse,
    Error,
    MarketingPreferencesUpdate,
    { previous?: MarketingPreferencesResponse }
  >({
    mutationFn: async (payload) => {
      const { data } = await customerApi.patch<MarketingPreferencesResponse>(
        '/profile/marketing-preferences',
        payload,
      )
      return data
    },

    // Optimistic update — flip the toggles in the cache before the
    // server responds, so the UI feels instant.
    onMutate: async (payload) => {
      await qc.cancelQueries({ queryKey: MARKETING_KEY })
      const previous = qc.getQueryData<MarketingPreferencesResponse>(MARKETING_KEY)

      if (previous) {
        const next: MarketingPreferencesResponse = {
          ...previous,
          channels: previous.channels.map((c) => {
            // Map field name back to channel
            const field = `${c.channel}_opted_out` as keyof MarketingPreferencesUpdate
            const update = payload[field]
            if (typeof update === 'boolean') {
              return { ...c, opted_out: update }
            }
            return c
          }),
        }
        qc.setQueryData(MARKETING_KEY, next)
      }

      return { previous }
    },

    // Rollback on failure
    onError: (_err, _payload, context) => {
      if (context?.previous) {
        qc.setQueryData(MARKETING_KEY, context.previous)
      }
    },

    // Server response wins (it carries the freshly-rolled 30-day counts
    // + last_changed_at timestamp, which the optimistic update doesn't
    // know).
    onSuccess: (data) => {
      qc.setQueryData(MARKETING_KEY, data)
    },
  })
}
