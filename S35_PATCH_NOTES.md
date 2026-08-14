# S35-BRAND — HASTA WELLNESS logo rollout + frontend typecheck recovery

Baseline: `hasta-platform-1408-3` → **`hasta-platform-1408-4`**

Two things happened in this sprint. The requested work was the logo rollout.
Verifying it surfaced that `npm run build` had been failing on the baseline, so
the second half of the sprint is the recovery of that build.

---

## 1. Brand assets

Master artwork: `Hasta-Logo-AjoFtoue.png`, 400×139 RGBA, single flat ink.

Measured, not assumed:

| Property | Value |
|---|---|
| Brand ink | `#5B7983` (91,121,131) — sampled, uniform across all opaque pixels |
| Mark | columns 0–138 (139×139 square) |
| Optical gap | columns 139–153 |
| Wordmark | columns 154–399 |

### Generated files

**`frontend/src/assets/`** (imported → Vite fingerprints them)
- `hasta-logo.png` — full lockup
- `hasta-logo-mark.png` — circular mark, square crop
- `hasta-logo-light.png`, `hasta-logo-mark-light.png` — reversed (`#E8F0F2`)

**`frontend/public/`** (absolute-path references)
- `favicon.ico` (16/32/48 multi-res), `favicon.png`
- `icon-16/32/192/512.png`
- `apple-touch-icon.png` — **flattened onto `#FAF8F5`**; iOS composites alpha
  to black, so a transparent touch icon renders as a black square
- `icon-maskable-512.png` — 20% safe-area inset for Android install prompts
- `site.webmanifest`

**`backend/app/templates/assets/`**
- `hasta-logo.png`, `hasta-logo-mark.png` — for WeasyPrint

### Reversed variants are real artwork, not a CSS filter

The reversed PNGs are produced by replacing the RGB channel while preserving the
antialiased alpha mask. A `brightness-0 invert` filter on a mid-tone slate like
`#5B7983` inverts to a muddy tan, not white — it only looks correct on artwork
that is already near-black or near-white.

---

## 2. `Logo` component

`frontend/src/components/branding/Logo.tsx` — the single source of truth. Nothing
else imports the raw PNGs; route new placements through here so an artwork swap
stays a one-file change.

```tsx
<Logo variant="full" size="lg" />
<Logo variant="mark" size="xs" tone="reversed" />
<LogoLockup variant="full" size="md" label="Patient Portal" />
```

- `variant`: `full` | `mark`
- `size`: `xs`–`xl` → literal Tailwind height classes held in a const map.
  **Never** built by concatenation — the JIT scanner only sees literals, and a
  runtime-assembled `h-${n}` compiles to nothing.
- `tone`: `auto` (default) | `ink` | `reversed`. `auto` uses `<picture>` +
  `prefers-color-scheme`, so the dark-mode swap is browser-native — no JS, no
  flash, no dependency on a theme store.
- `width`/`height` attributes are set from intrinsic dimensions so headers don't
  reflow during load.

### Placements

| Surface | Treatment |
|---|---|
| `layouts/AuthLayout.tsx` | `full` @ `lg`, centred |
| `components/layout/Sidebar.tsx` | `mark` collapsed, `full` expanded |
| `customer/components/CustomerLayout.tsx` | `full` @ `xs` |
| `customer/auth/CustomerLoginPage.tsx` | `full` @ `md` |
| `index.html` | icons, manifest, OG tags, title |
| `invoice/quote/consent/dsr.html` | letterhead `<img>` |

Retired: the hand-drawn disc-and-stem SVG in `AuthLayout`, the aperture-iris
`LogoGlyph` in `Sidebar`, and the `"H"` initial tiles in both customer surfaces.
The standalone `HASTA` text headings are gone too — the wordmark is part of the
artwork, so keeping them rendered the brand name twice. Descriptor lines
("Aesthetic Clinic Platform", "Patient Portal", "Clinic operations") are kept.

---

## 3. Bugs found while verifying the logo

### 3.1 `index.html` referenced a favicon that never existed
`<link rel="icon" href="/favicon.svg">` — no such file in `public/`. Every tab
has been falling back to the browser default glyph.

### 3.2 DSR PDF renderer had no `base_url`
`app/accounting/pdf.py` called `HTML(string=html_content).write_pdf()`. Every
other renderer in the codebase passes `base_url`. Without it WeasyPrint cannot
resolve the relative `assets/hasta-logo.png` and **silently drops the image** —
no warning, no error. Fixed.

### 3.3 `react-to-print` imported but not installed
`InvoiceDetailView.tsx` imported `useReactToPrint`; the package was absent from
`package.json`. Added at `^3.3.0` and migrated the v3 API — v3 replaced the
`content` callback with `contentRef`.

### 3.4 Dead public-booking flow — frontend and backend

`src/pages/BookingPage.tsx`, `StepBranch.tsx`, `StepStaff.tsx` were unrouted
(the router uses `CustomerBookingPagePhase2A`) and called
`bookingApi.getBranches()` / `.getStaff()`, which do not exist.

Tracing to the backend, `app/api/v1/public/booking.py`:
- imports `app.models.branch` / `.service` / `.user` — **`app/models/` is an
  empty directory**. The module would raise `ModuleNotFoundError` on import.
- is **not mounted** in `main.py`. That is the only reason the app boots.
- declares `id: int` throughout, while real models (`app/db/models/`) use
  **UUID** primary keys via `UUIDMixin`.

An entire booking flow, both halves, built against an abandoned ID scheme.

**Action taken:** removed the three frontend files only. The backend file is
**left in place** — deleting it is a call for you to make, and it is inert
either way since it is unmounted and unimportable.

---

## 4. Frontend typecheck recovery

**The baseline could not build.** `npm run build` is `tsc --noEmit && vite build`,
and `tsc` was failing. Vite transpiles without typechecking, so this accumulated
silently across sprints behind cached Docker layers.

**114 `src/` errors → 0.**

### Root cause of the build failure

`tsconfig.json` had no `skipLibCheck`, so `tsc` typechecked every `.d.ts` in
`node_modules` and failed on vite/vitest/rollup declarations referencing Node
globals. Adding `skipLibCheck: true` — the standard Vite/React setting — is
sufficient on its own and adds no dependency.

### Structural fixes

| Fix | Detail |
|---|---|
| Profile save handlers (31 errors) | `onSave`/`onToggle` props widened `Promise<void>` → `Promise<unknown>`. Callers pass `mutateAsync`, which resolves to the updated entity; the awaiting code discards it. Widening the contract beats 31 void-casts. |
| Customer nav icons (6) | Hand-rolled `ComponentType<{size,strokeWidth}>` → `LucideIcon`. Lucide's `ForwardRefExoticComponent` was never assignable to it. |
| `ui/sheet.tsx` (4) | Section primitives accepted only `className`, so any `style` was both a type error **and silently dropped at runtime**. Now extend `HTMLAttributes` and forward the rest. |
| `ServicesPage` dialogs (2) | `<DialogTitle asChild>` — this local `dialog.tsx` is a plain `<h2>`, not a Radix primitive, and implements no slot behaviour. Inner `<h2>`'s styling merged up onto `DialogTitle`; the redundant tag is gone. |
| `PatientDetailPage` `onBlur` (2) | **Real UI bug.** `{...form.register()}` was spread *after* `onBlur`, so react-hook-form's handler overwrote the style reset and the focus ring never cleared on blur. Spread now precedes a composed handler that calls RHF's `onBlur` first, then resets. |
| Wallet badges (2) | `<Badge tone="caution">` — `tone` is not a Badge prop. → `variant="warning"`. |
| Legacy booking deposit (1) | `createBooking` returns `BookingOut \| BookingDepositOut`. Narrowed on the discriminant: the legacy flow has no Razorpay step, so a deposit booking now fails loudly. A cast would have shown a "confirmed" screen for an unpaid appointment that the slot-release job then sweeps. |
| Clinical med-history (2) | Tuple widened to `unknown` so the defensive comma-joined-string branch stays reachable. The guard is deliberate — older JSONB rows hold strings, not arrays — so the branch was kept rather than deleted. |
| `customer.test.tsx` (1) | `await import()` inside a synchronous `describe` callback → hoisted to module scope (valid top-level await under `module: ESNext`). |
| `ReconciliationPage` (1) | `string \| null \| undefined` → `?? undefined`. |

### Dead locals removed
`goalDate` (never plotted), `annotatedIds` (never read), `date`/`dateStr` in
`DayColumn` (kept in the prop type, dropped from the destructure), one unused
`onSuccess` param, and ~30 unused imports.

---

## 5. Verification

```
tsc --noEmit          0 errors in src/
npm run build         ✓ built in 26.40s
```

Emitted and confirmed:
- `dist/assets/hasta-logo-*.png` ×4 (fingerprinted)
- `dist/` icons ×8 + `site.webmanifest`
- `dist/index.html` references `/favicon.ico`, `/icon-32.png`, `/icon-16.png`,
  `/apple-touch-icon.png`, `/site.webmanifest`

All four PDF templates parse and their `assets/hasta-logo.png` path resolves.

### Test suite — still not runnable, deliberately

`jsdom` is missing from `package.json` while `vite.config.ts` sets
`environment: 'jsdom'`, so `npm test` cannot start. I added it, confirmed the
suite then runs (51 pass / 14 pre-existing fail), and then **reverted it** —
see "Docker build hazard" below. The suite is left as it was on the baseline.

For the record, the 14 failures are pre-existing and unrelated to this sprint:
- `CustomerWalletPagePhase2A` ×7 — `No QueryClient set`; the test renders without
  a `QueryClientProvider` wrapper.
- `ReportsPage` ×7 — ambiguous `getByText` selectors matching multiple nodes.

Also: `e2e/booking-flow.spec.ts` is a Playwright spec being collected by Vitest.
`vite.config.ts` has no `test.exclude`, so it picks up `e2e/`.

### Docker build hazard — `--prefer-offline` + cache mount

The first cut of this sprint added `jsdom@^30.0.1` and `@types/node@^22.20.1`.
The Docker frontend build then failed:

```
npm error notarget No matching version found for jsdom@^30.0.1.
```

jsdom 30.0.1 **does** exist on registry.npmjs.org. The cause is the build step:

```dockerfile
COPY .npmrc package.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm install --prefer-offline
```

`--prefer-offline` serves package metadata from the `/root/.npm` cache mount
without revalidating, so a stale packument makes recently-published versions
invisible to the resolver. **Any newly-added dependency is exposed to this**, not
just jsdom.

Mitigation applied — new-dependency surface reduced to the minimum:

| Package | Outcome |
|---|---|
| `jsdom` | **Removed.** Only enables the test suite, which was already non-runnable and out of scope. |
| `@types/node` | **Removed.** Verified unnecessary — `skipLibCheck: true` alone takes `tsc` to zero errors. |
| `react-to-print` | **Kept**, range widened `^3.3.0` → `^3.0.6`. Required: existing source imports it. `contentRef` landed in v3.0.0, so any 3.x satisfies the code, and 3.0.6 (Apr 2025) is old enough to sit in any reasonable cache. |

Verified by reproducing the Docker path exactly — `.npmrc` + `package.json` only,
no lockfile, `npm install --prefer-offline` — which resolves cleanly.

**Recommended follow-up (not applied):** the Dockerfile copies `.npmrc` and
`package.json` but **not `package-lock.json`**, so every image build re-resolves
version ranges instead of installing the locked tree. Copying the lockfile and
switching to `npm ci` would make builds deterministic and sidestep this class of
failure entirely. That changes build semantics, so it is your call rather than
something I folded into a brand sprint.

---

## 6. Known gap — palette clash

`--color-primary` is indigo `#5b5bd6`. The logo is slate-teal `#5B7983`. They read
as two different brands, most visibly in the sidebar where the logo sits directly
above indigo nav accents.

**Deliberately not addressed.** Repaletting is a larger decision than "use this
logo" and touches every surface. If you want it, that is its own sprint —
`--color-primary` and the `--mon-*` ramp in `styles/globals.css` are the entry
points.

---

## 7. Deploy

CSS and asset hashes changed, so a **full `dist/` redeploy** is required — stale
assets will show the old styling and the old (missing) favicon.

```powershell
docker compose build frontend --no-cache
docker compose up -d frontend
docker compose restart backend worker   # picks up template assets + pdf.py
```

Then hard-refresh (Ctrl+Shift+R). Verify:
- `/login` shows the lockup, not the disc glyph
- browser tab shows the mark, not the default globe
- an invoice PDF renders the letterhead image
- sidebar collapse swaps full lockup → mark

### Dependencies added
`react-to-print@^3.0.6` (prod) — one package, required by existing source.
Nothing added to devDependencies.

---

## 8. Recovering the removed files

The three deleted frontend files are in `hasta-platform-1408-3.zip` at their
original paths, and are also included here under `_removed-S35/` for reference.
