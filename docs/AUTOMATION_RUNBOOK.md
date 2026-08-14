# Automation Activity — Ops Runbook (S10-12)

This document is the ops playbook for monitoring the HASTA automation
system: which handlers are running, what they should be doing, where
to look when something goes wrong, and how to verify activity from
a Postgres prompt.

## Background

HASTA has two parallel automation paths:

1. **Legacy automation_rules**: SQL-defined rules in the `automation_rules`
   table, evaluated by the `event_handlers.handle_event` bridge. Active
   for hand-built per-clinic automations.

2. **Code-defined P5/S9 handlers**: Python modules under
   `app/automation/` that subscribe directly to domain events:
   - `treatment_completed` — aftercare touches on APPOINTMENT_COMPLETED
   - `package_upsell` — upsell touch on PACKAGE_80_USED
   - `no_show_fee` — deposit forfeiture + rebook on APPOINTMENT_NO_SHOW
   - `referral_completion` — wallet credit on APPOINTMENT_COMPLETED

In **S9-Part-3** (May 2026) we discovered that the four code-defined
handlers had `register(dispatcher)` functions defined but nobody
was calling them. The bridge was registered alone, so events fired
but the code-defined handlers never reacted.

**This was fixed by wiring all four sibling registrations into
`app.automation.event_handlers.register()`.** A regression-guard test
(`tests/unit/test_sibling_handler_registration.py`) pins the contract.

## How to verify automation is firing

### 1. Confirm subscribers are loaded at worker boot

When the Celery worker starts the event dispatcher, it logs:

```
event_dispatcher.starting
event_dispatcher.subscribed event=appointment.completed handler=handle_event
event_dispatcher.subscribed event=appointment.completed handler=handle_completed
event_dispatcher.subscribed event=appointment.completed handler=handle_completed_for_referral
event_dispatcher.subscribed event=appointment.no_show   handler=handle_event
event_dispatcher.subscribed event=appointment.no_show   handler=handle_no_show
event_dispatcher.subscribed event=package.80_used       handler=handle_event
event_dispatcher.subscribed event=package.80_used       handler=handle_package_80_used
```

**Healthy state**: `appointment.completed` should have ≥ 3 subscribers.
If it has only 1, the sibling wiring is broken — re-deploy.

```bash
docker compose logs celery_worker | grep "event_dispatcher.subscribed"
```

### 2. Inspect recent event activity

Every event published goes into `domain_events`. Most recent 20:

```sql
SELECT
    event_name,
    consumed_at IS NOT NULL AS consumed,
    error,
    published_at
FROM domain_events
ORDER BY published_at DESC
LIMIT 20;
```

A healthy row has `consumed=true` within a few seconds and `error=NULL`.
Persistent `consumed=false` rows = dispatcher is down. Persistent
`error IS NOT NULL` rows = handler is throwing.

### 3. Verify aftercare schedules are being created

After every COMPLETED appointment, the treatment_completed handler
should write four rows to `aftercare_touches`. To confirm:

```sql
SELECT
    a.id          AS appt_id,
    a.completed_at,
    COUNT(t.id)   AS touches_scheduled
FROM appointments a
LEFT JOIN aftercare_touches t ON t.appointment_id = a.id
WHERE a.status = 'COMPLETED'
  AND a.completed_at >= now() - interval '24 hours'
GROUP BY a.id, a.completed_at
ORDER BY a.completed_at DESC
LIMIT 20;
```

Expected: `touches_scheduled = 4` for every recent COMPLETED row.

If any rows show `touches_scheduled = 0`, the handler isn't firing.
Check `domain_events` for the matching event row's `error` column.

### 4. Verify package upsells are being recorded

A patient who hits 80% on a package should get one
`package_upsell_touches` row:

```sql
SELECT
    p.patient_id,
    pp.package_name,
    pp.sessions_used,
    pp.sessions_total,
    (pp.sessions_used::float / pp.sessions_total) AS used_fraction,
    u.id AS upsell_recorded
FROM patient_packages pp
JOIN packages p ON p.id = pp.package_id
LEFT JOIN package_upsell_touches u ON u.patient_package_id = pp.id
WHERE pp.sessions_used::float / pp.sessions_total >= 0.8
  AND pp.is_active = true;
```

Every row with `used_fraction >= 0.8` should have `upsell_recorded IS NOT NULL`.

### 5. Verify no-show fees + rebook messages

A NO_SHOW appointment should produce one row in
`appointment_deposit_forfeitures` (if a deposit was captured) and
trigger a WhatsApp send:

```sql
SELECT
    a.id            AS appt_id,
    a.status,
    a.scheduled_at,
    f.deposit_amount,
    f.forfeited_amount,
    f.refund_status
FROM appointments a
LEFT JOIN appointment_deposit_forfeitures f ON f.appointment_id = a.id
WHERE a.status = 'NO_SHOW'
  AND a.scheduled_at >= now() - interval '7 days'
ORDER BY a.scheduled_at DESC;
```

Every NO_SHOW appointment with a captured deposit should have a
non-null `f.*` row. The WhatsApp send happens regardless of deposit
— check `comms_log` for the rebook message.

### 6. Verify referral credits

A referee's first COMPLETED appointment should flip the matching
`referral_events.status` from PENDING → CREDITED and create a
`wallet_ledger` CREDIT_REFERRAL row:

```sql
SELECT
    r.id,
    r.referrer_id,
    r.referee_id,
    r.status,
    r.credited_at,
    w.id AS ledger_row_id
FROM referral_events r
LEFT JOIN wallet_ledger w ON w.referral_event_id = r.id
WHERE r.status = 'CREDITED'
  AND r.credited_at >= now() - interval '24 hours';
```

Every recently-credited event should have a non-null `ledger_row_id`.

## Where to look when something seems off

| Symptom | First thing to check |
|---|---|
| Aftercare WhatsApp messages not arriving | `domain_events` for APPOINTMENT_COMPLETED row's `error` column |
| Patient reports never got "80% used" message | `package_upsell_touches` row exists? If yes, check `sent_at` and `comms_log` |
| No-show fee not refunded | `appointment_deposit_forfeitures.refund_status` — is it PENDING > 24h? |
| Referrer didn't get wallet credit | `referral_events` for that referee — status still PENDING? |
| Wallet balance wrong | Compute `SUM(amount)` over `wallet_ledger` for the wallet vs the stored `patient_wallets.balance` |

## How to manually re-fire automation for one appointment

Useful when an event was lost or a bug caused a handler to fail and
needs replay. **Do NOT do this in production without a colleague
reviewing the call.**

```python
# In a docker-compose exec backend python shell
from uuid import UUID
from app.core.database import AsyncSessionLocal
from app.services.treatment_completed_service import TreatmentCompletedService

async with AsyncSessionLocal() as session:
    svc = TreatmentCompletedService(session)
    result = await svc.process_completion(UUID("<appointment_id>"))
    await session.commit()
print(result)
```

The service is idempotent (DB-level UNIQUE on `(appointment_id, kind)`)
so re-running is safe.

## On-call escalation

| Severity | Symptom | Action |
|---|---|---|
| P1 | Dispatcher stopped — `domain_events.consumed_at` is null for > 5 min on multiple rows | Restart celery_worker. If repeats: page tech lead. |
| P2 | One handler consistently errors — same `domain_events.error` repeats | File a bug ticket. Operational impact: that automation skipped for N events. |
| P3 | A patient reports they didn't get a message | Use the SQL queries above to locate the row and verify the chain. If everything's there, check the comms gateway separately. |

## Changelog

- **S10-12** (May 2026) — initial runbook (this document)
- **S9-P3** — wired up four orphaned sibling handlers + added regression test
- **P5-04** — original aftercare / no-show / package-upsell handlers shipped
- **P5-01** — domain event bus + dispatcher
