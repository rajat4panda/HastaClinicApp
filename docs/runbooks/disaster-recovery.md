# HASTA — Disaster Recovery Runbook

**Owner:** Platform/DevOps on-call
**SLA (Phase 1):** RPO ≤ 24h · RTO ≤ 2h
**Covers:** P1-12 (nightly backup + restore drill)

---

## 1. What runs when

| Component | What | When |
|---|---|---|
| `hasta_postgres_backup` sidecar | `pg_dump -Fc -Z6` → `/backups/hasta-YYYY-MM-DD-HHMMSS.dump` | Daily at `BACKUP_HOUR_UTC` (default 02:00 UTC = 07:30 IST) |
| Same sidecar | Prune dumps older than 14 days | Immediately after each successful dump |
| `scripts/restore-postgres.sh --drill` | Restores latest dump into a throwaway DB, logs to `docs/runbooks/dr-drill.log` | Manual — monthly recommended |

> Phase 6 story P6-05 replaces `pg_dump` with pgBackRest (15-min RPO via WAL
> archiving). The `postgres_backups` volume survives that transition.

---

## 2. Daily checks (ops team)

```bash
# One dump from the last 25 hours?
docker exec hasta_postgres_backup \
    sh -c 'find /backups -name "hasta-*.dump" -mtime -1 -print'

# Total dumps on disk (1–14 expected)
docker exec hasta_postgres_backup sh -c 'ls /backups/hasta-*.dump | wc -l'

# Sidecar health in the last 24h
docker logs --since 24h hasta_postgres_backup | grep -E 'backup|ERROR'
```

**If no dump appeared last night:**
1. `docker compose ps postgres-backup` — is the sidecar up?
2. `docker exec hasta_postgres_backup pg_isready` — can it reach Postgres?
3. Scan logs for `ERROR` or `pg_dump failed`
4. Force a one-shot dump:
   ```bash
   docker compose exec postgres-backup sh -c \
     'pg_dump -Fc -Z6 -f /backups/hasta-manual-$(date -u +%Y-%m-%d-%H%M%S).dump'
   ```

---

## 3. Running the DR drill (Phase 1 exit criterion)

The drill restores the **latest** dump into a throwaway database.
The live database is untouched. Expect ≤ 5 minutes on a pilot-scale dataset.

```bash
./scripts/restore-postgres.sh --drill
```

Output:
```
══ Restore plan ══
[restore]  dump:       /backups/hasta-2026-04-18-020000.dump
[restore]  mode:       drill
[restore]  target DB:  hasta_drill_test (throwaway)

══ Drill complete ══
[restore]  restore time:   47s
[restore]  patients rows:  1242
[restore]  logged to: docs/runbooks/dr-drill.log
```

Phase 1 exit is satisfied when `dr-drill.log` contains **at least one real entry**.

### After a drill, check
- No pg_restore ERRORs (warnings about missing roles are fine — we use `--no-owner --no-acl`)
- `patients` row count is non-zero
- Duration is stable week-over-week; a 3× spike signals index/size growth

---

## 4. Real restore (destructive)

Use only when the live database is unrecoverable. The script will:
1. Stop `backend`, `celery_worker`, `celery_beat`
2. Terminate existing connections to `hasta`
3. `DROP DATABASE hasta` + `CREATE DATABASE hasta`
4. `pg_restore` the chosen dump
5. Restart the app services

```bash
./scripts/restore-postgres.sh --list          # see available dumps
./scripts/restore-postgres.sh hasta-*.dump    # restore specific dump (prompts)
./scripts/restore-postgres.sh --latest        # restore most recent (prompts)
./scripts/restore-postgres.sh --latest --yes  # scripted DR (skips prompt)
```

**After a real restore**, watch `/health` for 5 minutes:
```bash
watch -n5 'curl -sf http://localhost:8000/health && echo OK'
```

---

## 5. What if both the DB and the backups are gone?

`postgres_backups` is a named Docker volume on the host. Host loss = backup loss.
Phase 1 accepts this; Phase 6 P6-05 adds off-host retention.

**Today's mitigation (recommended):** host-side cron rsync to offsite:
```sh
# /etc/cron.daily/offsite-backup-sync  (outside the repo — per-deployment)
#!/bin/sh
rsync -a --delete \
    /var/lib/docker/volumes/hasta-platform_postgres_backups/_data/ \
    user@offsite.example:/backups/hasta/
```

---

## 6. Ops checklist

- [ ] Sidecar up (`docker compose ps postgres-backup`)
- [ ] Dump from the last 25h exists
- [ ] No ERROR in the last week of sidecar logs
- [ ] DR drill run at least once (entry in `dr-drill.log`)
- [ ] Off-host backup sync configured on the host

---

*Last updated: 2026-04-18 (P1-12).*
