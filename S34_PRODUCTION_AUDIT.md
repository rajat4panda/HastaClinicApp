# S34 — Production readiness audit

**Baseline:** `hasta-platform-1408-2` (post-S33-UI)
**Output:** `hasta-platform-1408-3`

---

## READ THIS FIRST

You asked me to find *all* gaps and leave none. **I cannot honestly claim that.**
This is 106 tables, 390 endpoints, 309 requirements and 191 frontend files. What
follows is a **prioritised sweep of the highest-risk surfaces**, not a proof of
correctness. §5 lists exactly what I did *not* examine.

**My recommendation: do not ship tomorrow.** Not because the fixes below are
incomplete — they're done and verified — but because **13 P0 defects were sitting
in the baseline undetected**, several of them silent-data-loss or
authentication-bypass class. A codebase with that defect density in its
deployment and security layer has not been exercised under production
conditions. The gating question is not "are the known bugs fixed" but "what else
is in there that no one has looked for yet." §5 is my honest answer, and it is
not small.

Concretely: **you have never run this application with `APP_ENV=production`.** I
can tell because it would not have started — three of the bugs below are boot-time
failures. That means tomorrow would be the first time the production code path
has ever executed.

---

## 1. P0 — silent failures (fixed)

### 1.1 The event dispatcher never ran. Eleven subsystems were inert.

`app/tasks/event_tasks.py` was absent from Celery's `include=[]`. Celery only
registers tasks in modules it imports, so:

- the `worker_ready` signal never connected → `run_dispatcher` never started
- `replay_unconsumed_events` (the safety net) was itself unregistered
- `domain_events` rows accumulated with `consumed_at` never set

The registration chain *inside* the dispatcher was correct —
`event_handlers.register()` wires all 11 handlers. It just never executed. Dead
as a result:

aftercare follow-ups · package upsell · no-show fees · referral completion ·
progress alerts · lead-hot routing · staff incentives · recommendation
conversion · recommendation WhatsApp · campaign enrolment · campaign conversion

**Fixed:** module added to `include=[]`; `replay_unconsumed_events` scheduled
every 2 min; `prune_old_events` daily at 03:45.

**Also fixed a latent deadlock:** `run_dispatcher` never returns. Had it simply
been added to `include=[]`, it would have permanently occupied a worker
concurrency slot — and at `--concurrency=1` would have frozen the `default`
queue outright. It now has a dedicated `dispatcher` queue and a single-slot
`celery_dispatcher` service. The existing Redis single-flight lock makes
replicas safe.

### 1.2 Razorpay webhook tasks were discarded

`payment_tasks.*` routed to queue `payments`; the worker consumed
`default,reminders,zoho_sync,pdf_gen`. Every payment webhook task went to a
queue with no consumer.

**Fixed:** `payments` added to the worker in both compose files.

### 1.3 Six further task modules unregistered

| Module | Consequence |
|---|---|
| `consent_tasks` | **Consent PDFs never rendered.** `generate_consent_pdf.delay()` is called on signature — a compliance artefact that silently never materialised |
| `refund_tasks` | **No-show forfeiture refunds never processed** — money owed to patients |
| `report_schedule_tasks` | Scheduled reports never sent (model docstring specifies Beat `*/1`; no entry existed) |
| `aftercare_tasks` | Post-treatment follow-ups never sent |
| `package_upsell_tasks` | Upsell messages never delivered |
| `po_draft_tasks` | Reorder POs never drafted |

**Fixed:** all added to `include=[]`, routed to appropriate queues, and given
Beat schedules where they are sweeps. Consent rendering also gained a `*/20`
catch-up sweep — a compliance record must not depend on one `.delay()`
succeeding.

**Verification:** a static audit walks every `@task` decorator in `app/`,
resolves it against `include=[]`, cross-references Beat entries and diffs routed
queues against the `--queues` flag in both compose files.

```
unreachable tasks       : NONE ✓
beat tasks unresolvable : NONE ✓
UNCONSUMED dev          : NONE ✓
UNCONSUMED prod         : NONE ✓
```

---

## 2. P0 — security (fixed)

### 2.1 CORS allow-list failed OPEN

`app/main.py:132` passed `settings.CORS_ORIGINS` — the raw **comma-separated
string** — to Starlette's `CORSMiddleware`. Starlette does containment checks
against `allow_origins`; with a string those become **substring** matches.

```
attacker origin: http://localhost:300
OLD (str allow_origins)  -> allowed = True      ← any substring matched
NEW (list allow_origins) -> allowed = False
```

With `allow_credentials=True` this is an account-takeover primitive. This is
OBS-01 — diagnosed in S32, but **the call site in `main.py` was never changed.**

**Fixed:** now passes `settings.cors_origins` (the parsed list property).

### 2.2 PII encryption fell back to a per-process ephemeral key

With `ENCRYPTION_KEY_PRIMARY` unset, `app/core/encryption.py` generated a
**fresh Fernet key per process** and logged a warning. In production that means:

- the API and Celery worker cannot decrypt each other's ciphertext
- **every restart makes previously written PII permanently unrecoverable**
- boot succeeds, healthcheck goes green, nothing surfaces

The code comment said *"Do not let prod boot here unnoticed."* Nothing enforced
it. **Fixed:** hard `EncryptionError` when `APP_ENV=production`.

### 2.3 WhatsApp inbound webhook failed OPEN

`verify_signature()` returned `True` unconditionally when `WABA_APP_SECRET` was
empty. Unset in production → **any unauthenticated POST accepted**: arbitrary
lead injection and message forgery from the open internet. The Zoho verifier
already failed closed; this one did not.

**Fixed:** rejects in production, matching the Zoho posture.

### 2.4 Known-value signing keys with no guard

`SECRET_KEY` and `CUSTOMER_JWT_SECRET` ship with `"change-me-…"` defaults and
**no validator anywhere in the codebase**. A production deploy missing them runs
with a publicly known JWT signing key — anyone can mint a valid staff token.

**Fixed:** added `_enforce_production_safety` (`app/core/config.py`), a
`model_validator` that refuses to start when `APP_ENV=production` and any of:

- `SECRET_KEY` / `CUSTOMER_JWT_SECRET` is the default or < 32 chars
- the two secrets are **identical** (a customer token would validate on staff
  endpoints)
- `ENCRYPTION_KEY_PRIMARY` unset
- `DEBUG=true` (also exposes `/api/docs`, `/api/redoc`, `/api/openapi.json`)
- `CORS_ORIGINS` empty, contains `*`, or contains a non-localhost `http://`
- `DATABASE_URL` still on default `hasta:hasta` credentials

Tested against 9 scenarios, **all passing**, including that development still
boots on defaults:

```
PASS  dev boots with all defaults
PASS  prod + fully valid config
PASS  prod + default SECRET_KEY
PASS  prod + identical staff/customer secret
PASS  prod + no ENCRYPTION_KEY_PRIMARY
PASS  prod + DEBUG=true
PASS  prod + CORS wildcard
PASS  prod + plaintext http origin
PASS  prod + default DB creds
```

---

## 3. P0 — deployment (fixed)

### 3.1 There was no production compose

The single `docker-compose.yml` used `target: development` for backend, worker
and beat, with `DEBUG: "true"`, `uvicorn --reload`, source bind-mounts, and the
frontend on a **Vite dev server**. Both Dockerfiles already contained a
`production` target. Nothing used it.

**Fixed:** added `docker-compose.prod.yml` — production targets throughout,
`APP_ENV=production`, `DEBUG=false`, no bind-mounts, Postgres/Redis not
published to the host, Redis password-protected, resource limits, log rotation,
Postgres `--data-checksums`, and Beat's schedule file on a volume.

**Migrations moved to a dedicated one-shot `migrate` service.** Previously every
API boot ran `alembic upgrade head`; with multi-worker uvicorn and a restarting
container that races itself.

### 3.2 Wrong env var name broke all outbound WhatsApp

`.env.production.example` defined **`WABA_PHONE_ID`**. The code reads
**`WABA_PHONE_NUMBER_ID`**. Every outbound send — appointment reminders,
aftercare, quotes, membership renewals — would have used an empty phone ID.

### 3.3 Six required secrets absent from the production template

`CUSTOMER_JWT_SECRET`, `ENCRYPTION_KEY_PRIMARY`, `ENCRYPTION_KEYS_PREVIOUS`,
`CORS_ORIGINS`, `WABA_APP_SECRET`, `ZOHO_WEBHOOK_SECRET`.

`ZOHO_WEBHOOK_SECRET` explains the known-broken Zoho reconciliation: the webhook
fails closed in production, and the secret was never in the template.

**Fixed:** name corrected, all six added with generation commands.

### 3.4 `settings.cors_origins` called as a method

`app/tasks/quote_tasks.py:56` and `app/api/v1/quotes.py:105` called
`settings.cors_origins()` — it is a `@property`, so this raises
`TypeError: 'list' object is not callable`, breaking quote share links. Flagged
in S32; still present at both call sites. **Fixed.**

---

## 4. Clean on inspection

| Check | Result |
|---|---|
| Alembic chain | 77 migrations, **1 head, 1 root**, no dangling `down_revision` ✓ |
| Beat entries resolving to real tasks | all ✓ |
| `TODO`/`FIXME`/`XXX`/`HACK` in backend | **0** |
| `python -m compileall app/` | clean ✓ |
| Frontend `tsc` / `vite build` | unchanged from S33-UI (114 pre-existing errors, 0 introduced) ✓ |

Noted, not fixed: **8 silent `except: pass` blocks** in `booking.py`,
`payment_tasks.py`, `waitlist.py`, `webhook.py`, `service.py`. Each is a place
an error disappears. Not blocking, but worth a pass.

---

## 5. What I did NOT audit — read this before deciding on tomorrow

None of the following was examined. Any of it could hold a P0.

- **All 390 endpoints for authz correctness.** I did not verify that every route
  enforces `_require_staff()` / `_branch_guard()`. **A single missing branch
  guard is a cross-tenant data leak** between clinics. For a multi-branch
  product this is the single largest unexamined risk.
- **The backend test suite was never executed.** Dependencies aren't installed
  in this container. I do not know whether it passes.
- **No runtime verification of anything.** No stack was started. The Celery
  fixes are verified by static analysis — I have *not* watched a task execute.
- **Business-logic correctness**: pricing, tax/GST, discounts, package
  decrementing, wallet balances, incentive calculations. Money paths, entirely
  unexamined.
- **Payment reconciliation end-to-end**, including the 5-cause Zoho failure from
  earlier sprints. I fixed the missing secret; the other four causes (no
  automatic payment sync, absent nightly pull job, retry abandoning after 5
  attempts, head-of-line blocking in the sweep query) **remain open**.
- **Rate limiting** coverage on auth and public booking endpoints.
- **Frontend**: 114 pre-existing type errors, incl. real ones in
  `StepBranch.tsx` / `StepStaff.tsx` calling `bookingApi` methods that do not
  exist — that booking path likely crashes at runtime.
- Backup/restore rehearsal, TLS/cert config, load behaviour, RBAC matrix per
  role, GDPR deletion path, idempotency of webhook replay.

---

## 6. If you ship tomorrow regardless

Minimum sequence:

```powershell
cp .env.production.example .env.production
# Fill EVERY REPLACE_ value. Generate secrets:
#   openssl rand -hex 32                      # SECRET_KEY
#   openssl rand -hex 32                      # CUSTOMER_JWT_SECRET (must differ)
#   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
```

The API **will refuse to start** if anything critical is missing — read the
error, it names each problem.

Then verify by observation, not assumption:

```powershell
# 1. All six queues consumed — expect: default reminders zoho_sync pdf_gen payments
docker compose -f docker-compose.prod.yml exec celery_worker `
  celery -A app.worker.celery_app inspect active_queues

# 2. Dispatcher alive — expect "Event dispatcher starting Redis + poll loops"
docker compose -f docker-compose.prod.yml logs celery_dispatcher | Select-String dispatcher

# 3. Events being consumed — this count must NOT grow unboundedly
docker compose -f docker-compose.prod.yml exec postgres `
  psql -U $env:POSTGRES_USER -d $env:POSTGRES_DB `
  -c "SELECT count(*) FROM domain_events WHERE consumed_at IS NULL;"

# 4. Docs must be closed — expect 404
curl -i https://your-domain/api/docs

# 5. CORS must reject an unknown origin — expect NO access-control-allow-origin
curl -i -H "Origin: https://evil.example" https://your-domain/api/v1/health
```

**Before real patient data goes in**, at minimum spot-check branch isolation:
log in as a Branch Manager for branch A and confirm you cannot read branch B's
patients, invoices or reports. That is the one unexamined risk I would not
accept on a launch day.

---

## 7. Changed files

```
backend/app/worker.py                  7 modules registered, 9 routes, 6 Beat entries
backend/app/core/config.py             production fail-fast guard (new)
backend/app/core/encryption.py         ephemeral key → hard failure in production
backend/app/main.py                    CORS list, not string (fail-open closed)
backend/app/comms/inbound.py           WhatsApp webhook fails closed in production
backend/app/tasks/quote_tasks.py       cors_origins property, not call
backend/app/api/v1/quotes.py           cors_origins property, not call
docker-compose.yml                     payments queue + celery_dispatcher service
docker-compose.prod.yml                NEW — production deployment
.env.production.example                WABA name fix + 6 missing secrets
```

No migration, schema, endpoint or RBAC change. Every fix is config/wiring, so
rollback is `git revert` with no data implications.
