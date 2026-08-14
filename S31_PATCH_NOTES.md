# S31 — HGPP Doctor Pay Engine

Digitises the **HGPP_HASTA-Incentive-FullYear-2026-27 V1.0** workbook as a
dynamic module inside the platform. Lives alongside the S14 per-line
commission engine (untouched) as a second tab on `/settings/incentives`.

## What the workbook encodes → what shipped

| Workbook sheet | Platform equivalent |
|---|---|
| Rate Card | `hgpp_rate_cards` (JSONB config, versioned, one ACTIVE per branch) + `hgpp_participants` (doctors + base salary) — structured editor UI |
| Payments Log | **The existing payments ledger.** No new log — `Payment` (SUCCESS, `business_date`) joined to `Invoice.doctor_id` IS the log |
| Doctor 1 / Doctor 2 | Monthly worksheet, N doctors (not hardcoded to 2): ledger-derived columns + editable manual inputs + computed earnings |
| Payout Statement | Month picker → all doctors' component breakdown side by side |
| Year Summary | FY rollup + clinic economics (attributed/shared, billed vs collected, outstanding, doctor-cost %, Healthy/Watch/Tight status) |

## Calculation engine (exact formula transcription)

`app/services/hgpp_calc.py` — pure Python, no ORM in the import chain.

- **Slab lookup** replicates Excel `IFERROR(LOOKUP(v, thresholds, bonuses), 0)`:
  step function, bonus of largest threshold ≤ value, **0 below the first
  threshold** (the `#N/A → 0` path). Defensive sort of unsorted tables.
- **Gates**: conversion bonus zeroed when consults < min (default 30);
  quality bonus zeroed when responses < min (default 10) — even at top slab.
- **Per-unit**: packages ×350, procedures ×250, repeats ×90, reviews ×100,
  videos ×500, camps ×5000 (all tuneable).
- 23 unit tests, including two **gold rows from the actual workbook**
  (Dr Akshara Apr-26 → ₹17,750; Dr Sooraj Jul-26 → ₹36,250).

## Cash-basis derivation ("Completes item?" without the manual column)

`HgppService.cash_facts`:

- **Collected(doctor, month)** = Σ SUCCESS payment amounts recognised on
  `business_date` (fallback: parsed `payment_date`), attributed via
  `invoice.doctor_id`. `doctor_id NULL` → "Clinic (shared)".
- **Completing payment** = first payment at which an invoice's running
  paid total ≥ `total_amount`. Package/procedure **unit counts land in
  that month**; partial payments still count toward `collected` in their
  own months — the sheet's semantics exactly.
- Packages = `PACKAGE_PURCHASE` lines; procedures = `SERVICE` lines
  **excluding** lines whose description/service-code contains "consult"
  (stated default — the sheet treats consultations as a separate
  non-incentive type).

## Month locking — "once paid, never changes"

- Locking snapshots the full breakdown + derived cash figures + base
  salary + rate-card id into `hgpp_monthly_records.snap_*`. Locked months
  render from the snapshot and **never recompute** — back-dated payments,
  rate-card edits, salary changes cannot move a paid month.
- Unlock is **SUPER_ADMIN only** with a mandatory audited note (escape
  hatch for genuine mistakes).

## Backend

- `backend/app/db/models/hgpp.py` — 3 tables (design notes inline)
- `backend/alembic/versions/077_hgpp_doctor_pay.py` — migration
  (VARCHAR+CHECK status, partial unique on active card, first-of-month CHECK)
- `backend/app/services/hgpp_calc.py` — pure formula engine
- `backend/app/services/hgpp_service.py` — orchestration
- `backend/app/schemas/hgpp.py`, `backend/app/api/v1/hgpp.py` — 11 endpoints
  under `/api/v1/branches/{bid}/hgpp/...`, wired in `main.py`
- `backend/tests/unit/test_hgpp_calc.py` — 23 tests, all green

## Frontend

- `src/api/hgpp.ts` — typed client + TanStack Query hooks
- `src/components/incentives/hgpp/HgppRateCard.tsx` — rate card editor
  (unit rates, 3 slab tables, gates) + participants roster. Shows the
  workbook defaults with an amber "not saved yet" banner until first save.
- `src/components/incentives/hgpp/HgppWorksheet.tsx` — the Doctor sheet:
  12 FY months, ledger columns read-only, amber manual-input cells save
  on blur, lock/unlock per month, FY totals footer.
- `src/components/incentives/hgpp/HgppStatements.tsx` — Payout Statement
  (month picker, doctors side-by-side, TOTAL PAYOUT row, context footer)
  + Year Summary (economics card with status pill, per-doctor table,
  month-by-month table).
- `src/pages/IncentivesPage.tsx` — restructured into two top tabs:
  **Doctor pay (HGPP)** (default) and **Commission engine** (S14 content,
  byte-identical, just moved into a tab component).

## Verification checklist

1. `alembic upgrade head` → creates the 3 `hgpp_*` tables (077).
2. Restart backend. `GET /api/v1/branches/{bid}/hgpp/rate-card` as a
   branch manager → returns workbook defaults with `is_persisted: false`.
3. Settings → Incentives → **Doctor pay (HGPP)** → Rate card & doctors:
   add a doctor + salary, Save rate card.
4. Monthly worksheet: current FY months appear; `Collected` reflects
   real payments for invoices with that doctor attributed.
5. Type `60` consults + `55` in Conv % for a month → incentive column
   jumps by ₹3,000 (conversion slab) on refetch.
6. Lock the month → row greys, inputs disable, payout freezes. Post a
   back-dated payment → locked month unchanged; OPEN months move.
7. Unlock as SUPER_ADMIN requires a ≥5-char note; as BRANCH_MGR the
   button is disabled.
8. Payout statement for that month shows both doctors + TOTAL PAYOUT.
9. Year summary shows economics + Healthy/Watch/Tight status.

## Test/build status

- Backend: `tests/unit` → **1126 passed**, 17 failed — all 17 are
  pre-existing async-mock drift in `test_lead_service` /
  `test_appointment_conflict` / `test_attribution_capture` (modules S31
  does not touch; same failures reproduce on the untouched S30 zip's
  code in this environment).
- Frontend: `tsc` → **0 errors in S31 files** (~220 pre-existing errors
  elsewhere in the repo, unchanged); `vite build` → success.

## What was deliberately NOT done

- **No doctor self-view** (`/me`) of HGPP numbers — the workbook is an
  owner/manager tool; a read-only doctor view is a small follow-up once
  the scheme is validated in use.
- **No auto-fill of manual inputs** (consults from appointments,
  reviews from Google API, satisfaction from feedback module). The sheet
  keeps these manual; auto-suggestion is a clean S31.5 without schema
  changes.
- **No service-level integration tests for `cash_facts`** — needs DB
  fixtures; the formula engine is fully unit-tested and the derivation
  logic is a documented single-pass fold. Candidate for the e2e-in-CI
  batch (S11 deferred item).
- **No PDF export of the payout statement** — screen + existing report
  patterns cover the pilot; wire to the reports module when asked.
- **Refund handling**: REVERSED payments are simply excluded (status
  filter). A refund after lock does not reopen the month — by design
  ("never changes"); handle via a manual adjustment next month.
- **Consultation detection** is substring-based ("consult" in
  description/service_code). A `is_consultation` flag on services would
  be cleaner — punting until the heuristic proves insufficient.

## Deployment reminders

- Run `alembic upgrade head` and restart backend containers.
- Frontend requires **full `dist/` redeploy + hard refresh** — the
  hashed `index-*.css`/`js` filenames change on rebuild; stale assets
  will show the old Incentives page without the tabs.
