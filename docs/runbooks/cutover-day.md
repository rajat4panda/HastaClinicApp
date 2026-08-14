# HASTA — Cutover Day Runbook (S3.5)

This document is the single source of truth for cutover day. Print a copy.
Have it open on a laptop next to whoever is doing the cutover. Tick each
box as it's done, in order, no skipping.

## Before cutover day

Do these in the week before. Cutover day itself is not the time to
discover an integration is missing a credential.

- [ ] Pilot branch row created in `branches` with the correct `code`
- [ ] Super Admin account created, password rotated, MFA on
- [ ] Razorpay account live keys in `.env` (not test keys)
- [ ] WhatsApp Business templates approved by Meta (test by sending one)
- [ ] Zoho Books OAuth tokens valid (not expired) — check via /api/v1/zoho/health
- [ ] SSL certificate installed and not expiring in 30 days
- [ ] `ENCRYPTION_KEY_PRIMARY` set in production secrets manager (not in plain `.env`)
- [ ] Latest backup pipeline confirmed working — pick a backup, run a test restore drill, restore to a throwaway DB, verify count
- [ ] CSV files for staff, services, inventory, opening stock, patients all reviewed by the pilot clinic team — they signed off on the numbers
- [ ] Dry-run of `cutover-import.py --dry-run` against a copy of the production DB completed and the report was clean
- [ ] Staff trained on the platform — every front-desk person has logged in once, every doctor has written one test SOAP note, every cashier has rung up one test invoice

## Cutover day timeline

The clinic should be closed (or running on legacy) during the cutover
window. Aim for the lowest-traffic day of the week, mid-morning so you
have a full business day of working hours for hypercare.

### T-2h — Final freeze and snapshot

```powershell
# 1. Stop accepting new bookings on the legacy system. Manual.
# 2. Export the final CSV files from the legacy system. Copy to the
#    cutover-data directory on the host.

# 3. Take a snapshot of the current HASTA DB (defence in depth — if
#    anything goes wrong in the next 2 hours, we restore to this point).
./scripts/backup-postgres.sh --label pre-cutover

# 4. Verify backup landed
ls -la backups/*pre-cutover*.dump.gz
```

- [ ] Legacy system stopped taking new bookings
- [ ] Final CSV exports received
- [ ] Pre-cutover snapshot taken

### T-90m — Preflight check

```powershell
./scripts/cutover-preflight.sh --branch-code MAIN
```

Every gate must pass. **If any gate fails, STOP and fix it before proceeding.**

- [ ] All 12 preflight gates passed

### T-60m — Dry-run on production

```powershell
# Copy the data into the backend container
docker compose cp ./cutover-data backend:/tmp/cutover-data

# Run the importer in dry-run mode
docker compose exec backend python /app/scripts/cutover-import.py \
    --branch-code MAIN \
    --data-dir /tmp/cutover-data \
    --dry-run
```

Read the report carefully. Every CSV should show:
- `rows_read` matching what you expected (count of rows in your file)
- `errors == 0`

If errors are listed, fix the CSV and re-run the dry-run. Do not commit
until the dry-run report is clean.

- [ ] Dry-run shows 0 errors across every CSV
- [ ] Row counts match the legacy system

### T-30m — Commit the import

```powershell
docker compose exec backend python /app/scripts/cutover-import.py \
    --branch-code MAIN \
    --data-dir /tmp/cutover-data
```

This commits everything in one transaction. If anything fails partway,
it rolls back — nothing partial gets through.

- [ ] Import completed with the same row counts as the dry-run
- [ ] Quick spot-check: log in as Super Admin and confirm patients, services, inventory all show up

### T-15m — Smoke test (do these as 3 different users)

Roles to test, in this order:

**As Front Desk:**
- [ ] Open Patients list — see the imported patients
- [ ] Create a test booking for an imported patient with an imported service
- [ ] Confirm the booking shows on the calendar

**As Doctor:**
- [ ] Open the test booking
- [ ] Write a 1-line SOAP note and save
- [ ] Confirm note shows in patient timeline

**As Cashier:**
- [ ] Create an invoice for that appointment
- [ ] Take a ₹1 test payment via Razorpay (live key — real card, real ₹1)
- [ ] Confirm invoice marks as settled and the patient receives the WhatsApp confirmation

If all three pass, the system is alive.

If anything fails, choose: roll back to the snapshot, or fix forward
with a known-broken module. **There is no third option.**

- [ ] Front Desk flow passed
- [ ] Doctor flow passed
- [ ] Cashier flow passed (including real payment + WhatsApp delivery)

### T-0 — Open the doors

```powershell
# Refund the ₹1 test payment so the clinic doesn't have a phantom credit
# (do this through Razorpay dashboard — full refund, mark as test).
```

Tell the front desk team they can start accepting walk-ins and new
bookings on the new system. The legacy system stays read-only for at
least 30 days as a reference.

- [ ] ₹1 test payment refunded
- [ ] Front desk informed: HASTA is live
- [ ] First real booking taken — note the time:  __________

### T+30m — First-half-hour watch

Sit in the clinic with the staff. Watch over their shoulder. Every
question they ask is a documentation gap or a UX bug — write them all
down. Do not say "you'll get used to it." Fix the friction.

Things to specifically watch for:
- [ ] First real booking confirmed via WhatsApp (check the customer's phone)
- [ ] First real invoice generated, PDF rendered correctly
- [ ] First real payment captured, Zoho Books synced within 60s
- [ ] No 5xx errors in Grafana dashboard
- [ ] Celery queue depth not climbing

### T+4h — Mid-day check-in

```powershell
# Run the preflight again — anything degraded?
./scripts/cutover-preflight.sh

# Quick metrics check
docker compose exec backend python -c "
from sqlalchemy import select, func
import asyncio
from app.core.database import AsyncSessionLocal
from app.db.models.appointment import Appointment
from app.db.models.invoice import Invoice
async def go():
    async with AsyncSessionLocal() as db:
        appts = (await db.execute(select(func.count(Appointment.id)))).scalar()
        invs  = (await db.execute(select(func.count(Invoice.id)))).scalar()
        print(f'appointments: {appts}, invoices: {invs}')
asyncio.run(go())
"
```

- [ ] Numbers match what the staff say they did
- [ ] No customer complaints about the WhatsApp messages
- [ ] No staff complaints about the UI (note any for the next-day fix list)

### T+8h — End of day 1

```powershell
# Daily backup. Different label so we don't overwrite the pre-cutover snapshot.
./scripts/backup-postgres.sh --label day1-eod

# Daily Sales Report — should auto-email at 21:00 IST. Verify the
# owner received it.
```

- [ ] DSR email received by clinic owner
- [ ] DSR totals match the cashier's own count
- [ ] Day 1 backup taken
- [ ] No P1 incidents — or all logged P1 incidents are resolved or have a written plan

## Rollback plan

If cutover fails badly enough that we need to walk away, the order is:

1. Tell front desk to revert to legacy system / paper. They keep
   bookings on paper, no questions asked.
2. Restore the pre-cutover snapshot. This brings the DB back to its
   state at T-2h.
   ```powershell
   ./scripts/restore-postgres.sh --label pre-cutover
   ```
3. Diagnose, fix, schedule a new cutover date. Do not retry cutover
   the same day — fatigue causes second failures.

## What does NOT block cutover

Things people will worry about that are NOT cutover blockers:

- A few rows had to be skipped because of bad CSV data — fine, fix them
  manually after cutover via the admin UI.
- The CSP header is missing in production — `patches/s2-csp.patch` can
  ship next week, frontend will still work.
- A Grafana dashboard hasn't loaded yet — Grafana is an operator tool,
  the clinic does not depend on it.
- Some staff members haven't logged in yet — they can log in later in
  the day.

## What absolutely DOES block cutover

- Encryption roundtrip fails — patient data would be unreadable
- Rate limit on `/auth/login` doesn't fire — vulnerable to brute force
- Backups haven't run successfully — no recovery option
- Migrations not at head — schema mismatch will surface as 500s mid-day
- No active Super Admin — you'll lock yourself out

If any of these are true at T-90m, postpone.
