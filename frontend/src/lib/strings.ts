/**
 * HASTA Phase 2A · Type-safe strings loader
 *
 * Usage in components:
 *   const { t } = useStrings()
 *   t('customer.home.greeting', { name: 'Anjali' })
 *
 * Usage outside components (constants, server-side):
 *   import { t } from '@/lib/strings'
 *   t('common.actions.reserve')
 *
 * RULES:
 *   - No hardcoded user-facing strings in JSX.
 *   - New strings go into src/lib/strings.json with voiceCompliance: 'draft'
 *     until monthly voice review clears them.
 *
 * Formatting:
 *   - Only simple {name} interpolation is supported (verified: 0 of 346 strings
 *     in strings.json use plurals or selects). If a future string needs
 *     `{count, plural, ...}` we can either (a) expand simple cases manually
 *     ("1 item" vs "N items"), or (b) bring intl-messageformat back as a real
 *     dependency at that point. Not needed today — would add ~40kb for a
 *     feature unused by every existing string.
 */

import { useCallback } from 'react'
import stringsData from './strings.json'

/**
 * StringKey is typed as `string` rather than a recursive template-literal
 * union because TypeScript's instantiation limit makes deep recursion across
 * 300+ leaf keys unreliable (silent degradation to `any` or `never`). The
 * runtime resolver below logs a dev-only warning on unknown keys, which is
 * where you'd otherwise catch a typo. Trade: no IDE autocomplete on keys;
 * gain: stable, predictable compile.
 */
export type StringKey = string

function resolve(path: string): string {
  const parts = path.split('.')
  let node: unknown = stringsData
  for (const p of parts) {
    if (typeof node !== 'object' || node === null) return path
    node = (node as Record<string, unknown>)[p]
  }
  if (typeof node !== 'string') {
    if (import.meta.env.DEV) {
      // eslint-disable-next-line no-console
      console.warn(`[strings] Missing or non-string key: ${path}`)
    }
    return path
  }
  return node
}

/**
 * Simple {name} interpolation. Replaces every `{key}` in the template with
 * the corresponding value from `values`, or leaves the placeholder alone
 * (and warns in dev) if no value was provided.
 */
function interpolate(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (match, key: string) => {
    if (key in values) {
      return String(values[key])
    }
    if (import.meta.env.DEV) {
      // eslint-disable-next-line no-console
      console.warn(`[strings] Missing value for placeholder: ${match}`)
    }
    return match
  })
}

export function t(
  key: StringKey,
  values?: Record<string, string | number>,
): string {
  const template = resolve(key)
  if (!values || Object.keys(values).length === 0) return template
  return interpolate(template, values)
}

export function useStrings() {
  const translate = useCallback(
    (key: StringKey, values?: Record<string, string | number>) => t(key, values),
    [],
  )
  return { t: translate }
}

export const strings = stringsData
