/// <reference types="vite/client" />

// VITE_PROXY_TARGET is intentionally NOT listed here.
// PROXY_TARGET is a Node-only env var consumed by vite.config.ts (server-side proxy).
// It must never be exposed to the browser bundle as VITE_PROXY_TARGET.

interface ImportMetaEnv {
  readonly VITE_API_URL?:           string
  readonly VITE_DEFAULT_BRANCH_ID?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
