#!/bin/sh
# ─────────────────────────────────────────────────────────────────────────────
#  HASTA Platform — Postgres Nightly Backup Sidecar (P1-12)
#
#  Runs inside the postgres:16-alpine image. Every day at BACKUP_HOUR_UTC:
#    1. pg_dump -Fc  → /backups/hasta-YYYY-MM-DD-HHMMSS.dump
#    2. Prune dumps older than BACKUP_RETAIN_DAYS
#    3. Log result (stdout → docker logs hasta_postgres_backup)
#
#  POSIX sh (alpine), not bash. Uses shell arithmetic + sleep instead of cron
#  so all logging goes to docker logs and there's no extra binary to audit.
#  Phase 6 P6-05 replaces this with pgBackRest when 15-min RPO is required.
# ─────────────────────────────────────────────────────────────────────────────
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
BACKUP_HOUR_UTC="${BACKUP_HOUR_UTC:-2}"
BACKUP_RETAIN_DAYS="${BACKUP_RETAIN_DAYS:-14}"

log()  { printf '[backup] %s  %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }
fail() { log "ERROR: $*" >&2; exit 1; }

mkdir -p "$BACKUP_DIR"

log "sidecar starting  host=${PGHOST:-?}  db=${PGDATABASE:-?}  hour=${BACKUP_HOUR_UTC}Z  retain=${BACKUP_RETAIN_DAYS}d"

# Fail loudly if PGHOST is misconfigured — better now than at 02:00.
if ! pg_isready -t 30 >/dev/null 2>&1; then
    fail "cannot reach postgres at ${PGHOST}:${PGPORT:-5432} — check compose wiring"
fi
log "connectivity check passed"

run_backup() {
    timestamp="$(date -u +%Y-%m-%d-%H%M%S)"
    dump_file="${BACKUP_DIR}/hasta-${timestamp}.dump"
    log "starting dump → $(basename "$dump_file")"

    # -Fc = custom format (compressed, parallel restore)
    # -Z6 = moderate compression (speed/size balance)
    # --no-owner --no-acl = portable restore to different role
    if pg_dump -Fc -Z6 --no-owner --no-acl -f "$dump_file"; then
        size="$(du -h "$dump_file" | cut -f1)"
        log "dump complete  size=$size  file=$(basename "$dump_file")"
    else
        rm -f "$dump_file"
        log "ERROR: pg_dump failed — partial file removed"
        return 1
    fi
}

prune_old() {
    before="$(ls -1 "$BACKUP_DIR"/hasta-*.dump 2>/dev/null | wc -l)"
    find "$BACKUP_DIR" -name "hasta-*.dump" -mtime "+${BACKUP_RETAIN_DAYS}" -delete
    after="$(ls -1 "$BACKUP_DIR"/hasta-*.dump 2>/dev/null | wc -l)"
    pruned=$((before - after))
    log "prune: kept=$after  removed=$pruned  retain=${BACKUP_RETAIN_DAYS}d"
}

seconds_until_next_run() {
    now_s="$(date -u +%s)"
    now_hour="$(date -u +%H)"
    now_hour="${now_hour#0}"   # "07" → "7"
    now_hour="${now_hour:-0}"

    today="$(date -u +%Y-%m-%d)"
    target_s="$(date -u -d "${today} ${BACKUP_HOUR_UTC}:00:00" +%s 2>/dev/null || echo "")"

    # busybox `date` may not support -d. Fallback: offset from current hour.
    if [ -z "$target_s" ]; then
        offset_h=$((BACKUP_HOUR_UTC - now_hour))
        if [ "$offset_h" -le 0 ]; then
            offset_h=$((offset_h + 24))
        fi
        cur_min="$(date -u +%M)"; cur_min="${cur_min#0}"; cur_min="${cur_min:-0}"
        cur_sec="$(date -u +%S)"; cur_sec="${cur_sec#0}"; cur_sec="${cur_sec:-0}"
        echo $((offset_h * 3600 - cur_min * 60 - cur_sec))
        return
    fi

    # If today's target has already passed, use tomorrow's.
    if [ "$target_s" -le "$now_s" ]; then
        target_s=$((target_s + 86400))
    fi
    echo $((target_s - now_s))
}

# Main loop — one iteration per night.
while true; do
    wait_s="$(seconds_until_next_run)"
    wake_at="$(date -u -d "@$(( $(date -u +%s) + wait_s ))" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null \
                || printf 'in %s seconds' "$wait_s")"
    log "sleeping ${wait_s}s  wake=${wake_at}"
    sleep "$wait_s"

    run_backup || log "backup failed, continuing to next cycle"
    prune_old  || log "prune failed, continuing to next cycle"
done
