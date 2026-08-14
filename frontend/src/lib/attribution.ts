/**
 * lib/attribution.ts — S6
 *
 * Captures ad-attribution context from the browser:
 *   1. URL search params: utm_source, utm_medium, utm_campaign, utm_term,
 *      utm_content, gclid, fbclid
 *   2. First-party cookies set by Meta and Google JS pixels:
 *      _fbp, _fbc, _gcl_aw
 *   3. document.referrer + window.location.href
 *
 * Usage:
 *   const ctx = captureAttribution()          // call once on app boot
 *   buildLeadPayload({ name, phone, ... })    // merges ctx into the body
 *
 * Storage policy
 * --------------
 * Attribution is captured on FIRST page load only. Subsequent pages in
 * the same session do not overwrite, because the user might navigate
 * away from the landing page (which carried the UTMs) to a subpage
 * (which doesn't), and we want the landing UTMs to win.
 *
 * Persisted to sessionStorage under one key. sessionStorage (not
 * localStorage) because attribution is meaningful only for the current
 * site visit; a returning user a week later should not be credited to
 * a campaign they clicked on once.
 *
 * Why we explicitly DO NOT use third-party cookies or fingerprinting
 * -----------------------------------------------------------------
 * Browsers are killing both. First-party cookies set by the JS pixels
 * (_fbp from Meta's pixel, _gcl_aw from Google's gtag) are the durable
 * path forward. We just read them; we never set them ourselves.
 *
 * Same-origin assumption (S6 sprint scope: confirmed)
 * --------------------------------------------------
 * The customer flow and staff app share an origin, so document.cookie
 * sees the pixel cookies set by either. If they ever split to separate
 * origins, this code will need an additional server-side capture step
 * (or a tracking subdomain) — currently it would just see empty
 * cookies on the staff-side load.
 */

const STORAGE_KEY = 'hasta_attribution_v1'

export interface AttributionContext {
  utm_source?:  string
  utm_medium?:  string
  utm_campaign?: string
  utm_term?:    string
  utm_content?: string
  gclid?:       string
  fbclid?:      string
  fbp?:         string
  fbc?:         string
  referrer?:    string
  landing_url?: string
}

/**
 * The set of fields we care about. Used both as defaults and to keep
 * the payload size cap reasonable (no surprise mega-strings from a
 * malicious URL).
 */
const MAX_FIELD_LEN: Record<keyof AttributionContext, number> = {
  utm_source:  100,
  utm_medium:  100,
  utm_campaign: 100,
  utm_term:    100,
  utm_content: 200,
  gclid:       200,
  fbclid:      200,
  fbp:         100,
  fbc:         200,
  referrer:    2000,
  landing_url: 2000,
}

function clip(value: string | undefined, max: number): string | undefined {
  if (!value) return undefined
  return value.slice(0, max)
}

function readCookie(name: string): string | undefined {
  if (typeof document === 'undefined') return undefined
  const prefix = `${name}=`
  // document.cookie is a single semicolon-delimited string.
  for (const raw of document.cookie.split(';')) {
    const cookie = raw.trim()
    if (cookie.startsWith(prefix)) {
      return decodeURIComponent(cookie.slice(prefix.length))
    }
  }
  return undefined
}

/**
 * Read attribution context from URL + cookies. Pure read, no storage.
 * Exported separately from captureAttribution() so tests can stub
 * just the read.
 */
export function readAttributionContext(): AttributionContext {
  if (typeof window === 'undefined') return {}

  const params = new URLSearchParams(window.location.search)
  const ctx: AttributionContext = {}

  // ── URL params ────────────────────────────────────────────────────────────
  for (const key of [
    'utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content',
    'gclid', 'fbclid',
  ] as const) {
    const v = params.get(key)
    if (v) ctx[key] = clip(v, MAX_FIELD_LEN[key])
  }

  // ── Cookies set by Meta / Google pixels ───────────────────────────────────
  // _fbp is the browser ID; _fbc encodes the click ID from the most recent
  // ad click on the same browser. _gcl_aw is Google's equivalent (we
  // capture its raw value into the `gclid` field if no URL gclid is present).
  const fbp = readCookie('_fbp')
  if (fbp) ctx.fbp = clip(fbp, MAX_FIELD_LEN.fbp)

  const fbc = readCookie('_fbc')
  if (fbc) ctx.fbc = clip(fbc, MAX_FIELD_LEN.fbc)

  // If a fbclid was on the URL but no _fbc cookie yet (pixel not loaded),
  // construct the _fbc the same way Meta does: "fb.1.{timestamp}.{fbclid}"
  // This lets the server-side conversion uplink (S7) still match.
  if (ctx.fbclid && !ctx.fbc) {
    ctx.fbc = `fb.1.${Date.now()}.${ctx.fbclid}`
  }

  // Google's _gcl_aw cookie value is "GCL.{timestamp}.{aw_id}". The aw_id
  // is the gclid. We only fall back here if the URL didn't have a gclid.
  if (!ctx.gclid) {
    const gclAw = readCookie('_gcl_aw')
    if (gclAw) {
      const parts = gclAw.split('.')
      if (parts.length >= 3) ctx.gclid = clip(parts.slice(2).join('.'),
                                              MAX_FIELD_LEN.gclid)
    }
  }

  // ── Landing context ───────────────────────────────────────────────────────
  if (document.referrer) ctx.referrer = clip(document.referrer, MAX_FIELD_LEN.referrer)
  ctx.landing_url = clip(window.location.href, MAX_FIELD_LEN.landing_url)

  return ctx
}

/**
 * Capture attribution once per session and remember it.
 *
 * If sessionStorage already has a captured context, we return that —
 * first-touch wins.
 *
 * Call this once at app boot (in main.tsx, before any routes mount).
 */
export function captureAttribution(): AttributionContext {
  if (typeof window === 'undefined') return {}

  try {
    const existing = sessionStorage.getItem(STORAGE_KEY)
    if (existing) {
      return JSON.parse(existing) as AttributionContext
    }
  } catch {
    // sessionStorage unavailable (Safari private mode used to do this).
    // Fall through to read-only.
  }

  const ctx = readAttributionContext()

  // Only persist if we found at least one meaningful field. Otherwise
  // we'd lock in an empty context and lose attribution on a later
  // page in the same session.
  const hasAnyAttribution = (
    ctx.utm_source || ctx.utm_medium || ctx.utm_campaign ||
    ctx.gclid || ctx.fbclid || ctx.fbp || ctx.fbc
  )
  if (hasAnyAttribution) {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(ctx))
    } catch { /* same private-mode case */ }
  }

  return ctx
}

/**
 * Merge captured attribution into a lead-create payload. Caller fields
 * win — never overwrite what the form supplied.
 */
export function withAttribution<T extends object>(
  payload: T,
): T & AttributionContext {
  const ctx = captureAttribution()
  // Right-side wins in spread; caller's explicit fields win.
  return { ...ctx, ...payload }
}

/**
 * Test / debug aid — clear stored attribution. Not used in production
 * UI; useful for QA scenarios.
 */
export function clearAttribution(): void {
  try { sessionStorage.removeItem(STORAGE_KEY) } catch { /* ignore */ }
}
