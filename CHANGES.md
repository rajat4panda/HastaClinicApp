# Phase 1 Patch Set — Through P1-07

This ZIP contains the HASTA platform with **PR #1, PR #2 (with post-boot
fixes), PR #3 story 1 (P1-06 audit triggers), and PR #3 story 2
(P1-07 customer↔patient links)** applied.

Ready to run: `docker compose up -d --force-recreate backend`.

## Phase 1 scorecard

| Story | What | Status |
|---|---|---|
| P1-01 | `docker-compose.yml` runs `alembic upgrade head` cleanly | Done |
| P1-02 | CI pipeline green-able (gate at 20%) | Partial; ratchet pending |
| P1-03 | Security middleware wired in `main.py` | Done |
| P1-04 | Rate limiter attached; 5 auth endpoints decorated | Done |
| P1-05 | Real `/metrics` endpoint + instrumentation | Done |
| P1-06 | Audit-log DB triggers + immutability (migration 032) | Code shipped |
| P1-07 | `customer_patients` join table + query rewrites (migration 033) | **This patch** |
| P1-08 | Staff refresh-token rotation in DB | Pending |
| P1-09 | Duplicate `app/config.py` deleted | Done |
| P1-10 | Real pytest suite | Designed; execution pending |
| P1-11 | Ratchet coverage gate to 40% | After P1-10 |
| P1-12 | Nightly backup + restore drill | Pending |

## What P1-07 changes

### The problem

Before this patch, three customer-facing routes did
`SELECT Patient WHERE phone = customer.phone LIMIT 1`. A customer who
was a patient at multiple branches (HASTA allows this — the
`patients` table has a composite `(branch_id, phone)` index, not a
unique phone) would see appointments and invoices from *one
arbitrary branch only*. Every other branch's data was silently
invisible to the customer app.

### The fix

Added a `customer_patients` join table (migration 033) that models
the real many-to-many relationship. The migration backfills links
from existing phone matches and uses `ON CONFLICT DO NOTHING` so it's
idempotent.

Three query sites now read from this table:
- `GET /api/v1/customer/appointments` — lists appointments across all linked patients
- `GET /api/v1/customer/invoices` — same, for invoices
- `POST /api/v1/customer/booking` — ensures a link row exists after find-or-create of a Patient

The OTP verification flow also reconciles links on every successful
login, catching the "I was a walk-in patient last year, now I'm
signing up" case.

### Why a join table, not a single `customers.patient_id` FK

The Phased Plan literally says "add `customers.patient_id` FK", but a
single FK forces a winner when a customer is a patient at multiple
branches. That would move the bug from Python into the schema
instead of fixing it. A join table:

- Phase 1 (single-clinic): 1 customer : 1 patient — still fine
- Phase 7 (franchise): 1 customer : N patients — works without another migration

The `link_source` column distinguishes how each link came to exist:
- `'phone_backfill'` — created by the migration's backfill SQL
- `'otp_verification'` — created during customer login
- `'booking_flow'` — created when the customer booked at a branch

## Files in this patch (P1-07 specific)

| Path | Change |
|---|---|
| `backend/alembic/versions/033_customer_patient_links.py` | NEW — create table + backfill |
| `backend/app/db/models/customer_patient.py` | NEW — ORM model |
| `backend/app/db/models/__init__.py` | Register `CustomerPatient` |
| `backend/app/api/v1/customer/appointments.py` | `_get_patient` → `_get_linked_patient_ids`; 3 call sites switched to `patient_id.in_(patient_ids)` |
| `backend/app/api/v1/customer/invoices.py` | Same treatment, 2 call sites |
| `backend/app/api/v1/customer/booking.py` | Adds "ensure link row" after patient find-or-create |
| `backend/app/services/customer_auth_service.py` | Adds link reconciliation after OTP verify |

## How to apply

The files in this ZIP already reflect the state above. Just:

```bash
# Unzip over your existing checkout, or drop into a fresh directory
docker compose up -d --force-recreate backend
docker compose logs -f backend
```

Expect to see migration 033 run:

```
Running upgrade 032_audit_log_triggers -> 033_customer_patient_links, 033 customer-patient links (P1-07)
```

If your dev DB has no customers yet, the backfill is a no-op — normal.

## Smoke tests

Run after the backend is healthy.

### 1. Migration ran

```bash
docker compose exec postgres psql -U hasta_user -d hasta -c "\d customer_patients"
```

Expect to see the table with columns `customer_id`, `patient_id`,
`linked_at`, `link_source`.

### 2. Backfill worked (if you had matching customers and patients)

```sql
SELECT COUNT(*) AS links, link_source
FROM customer_patients
GROUP BY link_source;
```

Expect one row per `link_source` value present in your data. On a
fresh dev DB with no customers, this table is empty — that's fine.

### 3. Indexes created

```sql
SELECT indexname FROM pg_indexes WHERE tablename = 'customer_patients';
```

Expect `pk_customer_patients` and `ix_customer_patients_patient_id`.

### 4. End-to-end via the API (more involved; skip if short on time)

```bash
# Assuming you have a customer JWT and at least one patient with the
# customer's phone already linked:
TOKEN="..."
curl -H "Authorization: Bearer $TOKEN" \
     http://localhost:8000/api/v1/customer/appointments
```

The response should only be empty if the customer has zero linked
patients. If they're linked to a branch with appointments, those
appointments should appear.

### 5. Idempotency (re-running the migration is safe)

If you `docker compose down -v` and recreate, the migration will run
from scratch and populate `customer_patients` from phone matches
again. No duplicate-key errors because the PK + `ON CONFLICT DO
NOTHING` handle it.

## Three boot-time rules you've learned the hard way

1. In pydantic-settings v2, don't declare a `list[str]` field backed
   by a plain comma-separated env var. Use `str` + a parse property.

2. In route files where `@limiter.limit` (or any non-FastAPI
   decorator) wraps a route function that has a Pydantic body
   schema, don't use `from __future__ import annotations`.

3. In Alembic migrations run via asyncpg, each `op.execute()` holds
   exactly one SQL statement.

## What's next

After this boots cleanly and the smoke tests pass:

1. **P1-08** (PR #3 story 3) — Staff refresh-token rotation in DB
2. **P1-10** (PR #4) — Test suite (design complete, execution pending)
3. **P1-11** (part of PR #4) — Raise coverage gate to 40%
4. **P1-12** (PR #5) — Backup + restore drill

Then Phase 1 closes and Phase 2 (Customer App Go-Live — Razorpay,
WhatsApp, therapist profiles) begins.

## S35-BRAND — 2026-08-14

- HASTA WELLNESS logo rolled out: staff login, sidebar, customer portal header
  + login, favicons/PWA icons, and all four PDF letterheads.
- New `components/branding/Logo.tsx` as the single source of truth (full/mark
  variants, ink/reversed tones, native dark-mode swap via `<picture>`).
- Fixed: `index.html` referenced a non-existent `/favicon.svg`.
- Fixed: DSR PDF renderer had no `base_url`, silently dropping the letterhead.
- Fixed: `react-to-print` imported but never installed; migrated to v3 API.
- Removed unrouted public-booking frontend flow (see `_removed-S35/`).
- **Frontend typecheck recovered: 114 src errors -> 0.** `npm run build` was
  failing on the baseline (`skipLibCheck` was unset).
- Only one new dependency (`react-to-print`, required by existing source).
  `jsdom`/`@types/node` were trialled then reverted — the Docker build uses
  `npm install --prefer-offline` against a cache mount, so newly-published
  versions can fail to resolve (ETARGET).
