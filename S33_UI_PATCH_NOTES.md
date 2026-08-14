# S33-UI — "Aperture" console UI refresh

**Baseline:** `hasta-platform-1408-1` (post-S32)
**Output:** `hasta-platform-1408-2`
**Scope:** Frontend only. No backend, migration, schema, route or RBAC change.

---

## 1. What drove the design

Two UI references were supplied. They share one accent family — indigo/violet
(the phone chrome in the health-care kit; the logo tile and progress fill in the
Modelyard dashboard). That is the thread this sprint pulls.

- **Reference 2 (Modelyard dashboard)** maps to the staff portal: sidebar,
  breadcrumb, KPI strip, dense table. It drove the structure.
- **Reference 1 (health-care mobile kit)** maps to the customer portal: soft
  white cards, large radii, indigo accent. It drove `customer.css`.

## 2. Decisions taken (defaults — one pushback round available)

| # | Decision | Rationale | Revert cost |
|---|---|---|---|
| 1 | Primary moves Bloom jade → **iris `#5B5BD6`** | The brief pins the hue; the brief wins | 6 lines — see `ACCENT BLOCK` in `globals.css` |
| 2 | Brand and success are **no longer the same hue** | Previously `emerald`/`teal` folded into the brand green, so a "paid" badge and a primary button were indistinguishable | Edit `tailwind.config.ts` ramp assignments |
| 3 | Canvas is **cool neutral `#EFEFF2`**, not warm porcelain | The floating-panel shell needs a canvas that reads as *behind* the panels; warm cream read as page background | 1 token |
| 4 | Display face is **Inter Tight**, body stays Inter | The reference's page titles are compressed and heavy; Inter alone could not hit it | `--font-display` |
| 5 | Sprint numbered **S33-UI** | S33 was slated for Celery wiring; that work shifts to S34, Zoho to S35 | Rename |

**Semantic hue map after this sprint:**

```
indigo / violet / purple / blue  → iris    (brand)
emerald / teal / green           → green   (success)
amber / yellow / orange / gold   → amber   (warning)
rose / red / pink / kumkum       → red     (danger)
slate / gray / stone / zinc      → neutral (chrome)
sky / cyan                       → sky     (series)
```

## 3. Files changed

### Token layer — re-skins all 191 components with no per-file edits

- **`src/styles/globals.css`** — full rewrite. Every legacy token *name*
  (`--mon-*`, `--linen-*`, `--ink-*`, `--kumkum-*`, `--gold-*`, `--color-*`) is
  preserved; only values move. Adds:
  - `--series-1…6` categorical ramp
  - `--color-notice-*` (the pale attention band)
  - `--shell-gutter` / `--shell-radius` shell geometry
  - `--color-primary-md` and `--color-primary-rgb`
  - `.console-table` — dense table with dashed row rules and uppercase micro
    column heads. **Opt-in**; legacy tables are untouched.
  - `.tnum` utility; tabular numerals on `table` by default
- **`tailwind.config.ts`** — ramp remapping per the table above,
  `font-display` → Inter Tight, `series-1…6` as **literal** class names,
  `shadow-card` / `shadow-raise` / `rounded-panel`.

### Shell

- **`src/layouts/AppLayout.tsx`** + **new `AppLayout.module.css`** — inset
  floating-panel shell. Sidebar is now a **flex item, not `position: fixed`**,
  so the `marginLeft: var(--sidebar-width)` compensation on the content column
  is **deleted** — one less thing to keep in sync. Below 900px the sidebar
  becomes an overlay drawer with a scrim and Esc-to-close.
- **`src/components/layout/Sidebar.tsx` / `.module.css`** — floating rail;
  active row is **raised** (white + hairline + shadow) rather than tinted, with
  the accent only on the icon; rail search; live count chips; "Today's flow"
  footer widget; collapse control moved beside the brand.
- **`src/components/layout/TopBar.tsx` / `.module.css`** — topbar moved *inside*
  the content panel; home-anchored breadcrumb; mobile drawer trigger; route map
  extended so `leads`, `quotes`, `memberships`, `marketing`, `settings/*` and
  `recommendations-performance` no longer fall through to "Workspace / Overview".

### Components

- **New `src/components/crest/Console.tsx` / `.module.css`** — `PageHead`,
  `Notice`, `ScoreCard`, `StatCard`, `AiNote`, `CompositionBar`, `SectionHead`,
  plus `seriesColor()` / `SERIES_COLORS`.
- **`src/components/crest/Cards.module.css`** — legacy `KpiCard` / `Panel` /
  `PageHeader` / `EmptyState` restyled in place. All class names and props
  preserved, so **~25 pages inherit the new look with zero edits**. KPI tone
  variants no longer paint a top stripe and corner glow (four tiles each with a
  coloured bar read as four warnings); tone now shows on the label icon only.
- **`Badge.module.css` / `Btn.module.css`** — hardcoded hexes replaced with
  tokens, so dark mode and future palette changes reach them automatically.
- **`src/components/crest/index.ts`** — barrel updated.

### Dashboard

- **`src/pages/DashboardPage.tsx` / `.module.css`** — rebuilt to the reference
  IA. **All 8 analytics queries preserved verbatim** — same endpoints, same
  query keys, same refetch intervals. All previously mounted widgets keep their
  existing role gating.

### Customer portal

- **`src/styles/customer.css`** — retheme to reference 1. Iris accent, lavender-
  grey canvas, larger radii, softer diffuse shadows, `--sem-success` moved off
  the brand hue to green. Fraunces dropped for Inter Tight. Paper-grain overlay
  retired (`.c-grain` kept as a no-op so existing markup is safe).

---

## 4. Bug found and fixed (pre-existing, not introduced)

**~40 files still referenced Fraunces after it was dropped from the font import
in an earlier re-skin.** Both `font-[Fraunces]` (Tailwind arbitrary value) and
inline `fontFamily: 'Fraunces, serif'` were emitting a family the browser could
not resolve, so those elements were silently falling back to **Georgia/Times**.
This was live on Leads, Quotes, Memberships, Ad Attribution, POS, Patient
Detail, NotFound, Incentives, Allocation Rules and most of the customer portal.

Swept across 28 files:
- `font-[Fraunces]` → `font-display font-semibold tracking-tight`
- `fontFamily: 'Fraunces, serif'` (all quoting variants) → `var(--font-display)`
- `src/lib/tokens.ts` display face → Inter Tight

Verified: **0 occurrences of `Fraunces` in the emitted CSS bundle.**

---

## 5. Verification performed

| Check | Result |
|---|---|
| `tsc --noEmit` — src errors, baseline | 116 |
| `tsc --noEmit` — src errors, after S33-UI | **114** (2 removed, **0 introduced**) |
| Type errors in any file this sprint touched | **none** |
| `vite build` | ✓ built, clean |
| `Fraunces` in emitted CSS | 0 |
| Stale palette (`0fa67e`, `fbf6f0`, `1a56db`) in emitted CSS | 0 each |
| New tokens present in emitted CSS | `5b5bd6`, `efeff2`, `Inter Tight`, `console-table`, `series-1`, `shell-gutter`, `notice-bg` all ✓ |

**Not verified:** no visual/screenshot check was possible — Playwright's Chromium
download is blocked by the container network allow-list. Layout was reviewed by
reading the CSS, not by rendering it. **Please eyeball the shell at 1440px,
1180px and 390px before shipping to a branch.**

---

## 6. Deploy

CSS-only changes still require a full `dist/` redeploy — the generated
`index-*.css` hash changes. Hard-refresh after deploy or stale assets will show
the old styling.

```powershell
cd frontend
npm run build
docker compose up -d --build frontend
# then hard-refresh: Ctrl+Shift+R
```

Quick smoke list:
1. Sidebar collapse persists across reload (`hasta_sidebar_collapsed`).
2. Dark mode toggle persists (`hasta_theme`) and the rail inverts correctly.
3. ⌘K focuses the topbar field; the rail search button also focuses it.
4. Below 900px: menu button opens the drawer; scrim and Esc close it.
5. Nav count chips appear on Appointments / Invoices / Inventory when non-zero
   and are **absent** for roles without `/analytics/dashboard` access.

---

## 7. Notes for the next sprint

- **The nav chips share the Dashboard's cache key** (`['analytics-kpis']`), so
  they issue **no extra requests** when the dashboard is mounted, and one cheap
  60s poll when it is not. Failures are silent by design (`retry: false`).
- **The health score is client-side** (`clinicHealth()` in `DashboardPage.tsx`) —
  a pure, exported, null-safe function computed from the existing KPI payload.
  No new backend surface. Weights: attendance 30 / collection 30 / throughput 25
  / stock 15, renormalised over whichever components have data.
  **It deliberately carries no delta** — there is no score history endpoint, and
  inventing one would have meant fabricating a number. A real delta needs a
  `GET /analytics/health/history` returning yesterday's composite.
- The revenue delta on the stat tile **is** real — derived from the last two
  points of the existing 30-day trend, and hidden when fewer than two exist.
- `.console-table` is built and ready but **adopted by no page yet**. Rolling it
  onto Patients, Invoices and Leads is the natural next UI increment.
- Remaining Fraunces mentions in the tree are **comments only** and harmless.

## 8. Sequence impact

- **S34** — Celery wiring (payments queue consumption, `event_tasks` in
  `include=[]`, seven missing task modules). Unchanged, still highest priority;
  this sprint touched no backend file.
- **S35** — Zoho Books reconciliation.
