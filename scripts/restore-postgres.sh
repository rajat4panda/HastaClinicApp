#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
#  HASTA Platform — Postgres Restore Script (P1-12)
#
#  Usage:
#    ./scripts/restore-postgres.sh                     # list available dumps
#    ./scripts/restore-postgres.sh --list              # same
#    ./scripts/restore-postgres.sh hasta-2026-...dump  # restore that dump (LIVE)
#    ./scripts/restore-postgres.sh --latest            # restore most recent (LIVE)
#    ./scripts/restore-postgres.sh --drill             # safe DR drill, logs outcome
#
#  Live restore path stops app services, drops + recreates the DB, and
#  runs pg_restore. Requires explicit "yes" unless --yes.
#  Drill path restores into a throwaway DB (hasta_drill_test) — never
#  touches the live database, always safe.
#
#  See docs/runbooks/disaster-recovery.md for the full procedure.
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; CYAN='\033[0;36m'; NC='\033[0m'
info()    { echo -e "${GREEN}[restore]${NC}  $*"; }
warn()    { echo -e "${YELLOW}[restore]${NC}  $*"; }
error()   { echo -e "${RED}[restore]${NC}  $*"; exit 1; }
section() { echo -e "\n${CYAN}══ $* ══${NC}"; }

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BACKUP_CONTAINER="hasta_postgres_backup"
DB_CONTAINER="hasta_postgres"
DRILL_LOG="${ROOT}/docs/runbooks/dr-drill.log"

MODE=""; TARGET=""; AUTO_YES=false
while [[ $# -gt 0 ]]; do
    case "$1" in
        --list|"")  MODE="list";   shift ;;
        --latest)   MODE="latest"; shift ;;
        --drill)    MODE="drill";  shift ;;
        --yes|-y)   AUTO_YES=true; shift ;;
        -h|--help)  sed -n '2,25p' "${BASH_SOURCE[0]}"; exit 0 ;;
        -*)  error "unknown flag: $1" ;;
        *)   MODE="file"; TARGET="$1"; shift ;;
    esac
done
MODE="${MODE:-list}"

ensure_container_up() {
    docker ps --format '{{.Names}}' | grep -qx "$1" \
        || error "$1 is not running — start with: docker compose up -d"
}

list_dumps()  { docker exec "$BACKUP_CONTAINER" sh -c 'ls -lh /backups/hasta-*.dump 2>/dev/null || true'; }
latest_dump() { docker exec "$BACKUP_CONTAINER" sh -c 'ls -1t /backups/hasta-*.dump 2>/dev/null | head -n1'; }

confirm() {
    "$AUTO_YES" && return 0
    read -r -p "$1 [yes/NO]: " reply
    [[ "$reply" == "yes" ]] || error "aborted"
}

# ── List mode ────────────────────────────────────────────────────────────────
if [[ "$MODE" == "list" ]]; then
    ensure_container_up "$BACKUP_CONTAINER"
    section "Available dumps"
    list_dumps
    exit 0
fi

# ── Resolve TARGET ───────────────────────────────────────────────────────────
ensure_container_up "$BACKUP_CONTAINER"
ensure_container_up "$DB_CONTAINER"

if [[ "$MODE" == "latest" || "$MODE" == "drill" ]]; then
    TARGET="$(latest_dump | xargs -n1 basename)"
    [[ -n "$TARGET" ]] || error "no dumps in /backups"
fi

docker exec "$BACKUP_CONTAINER" test -f "/backups/$TARGET" \
    || error "dump not found: /backups/$TARGET  (use --list)"

section "Restore plan"
info "  dump:       /backups/$TARGET"
info "  mode:       $MODE"
info "  target DB:  $([[ "$MODE" == drill ]] && echo "hasta_drill_test (throwaway)" || echo "${POSTGRES_DB:-hasta} (LIVE)")"

# ── Drill path (safe) ────────────────────────────────────────────────────────
if [[ "$MODE" == "drill" ]]; then
    section "Running DR drill — restoring into throwaway DB"
    DRILL_DB="hasta_drill_test"

    docker exec "$DB_CONTAINER" psql -U "${POSTGRES_USER:-hasta_user}" -d postgres \
        -c "DROP DATABASE IF EXISTS $DRILL_DB" -c "CREATE DATABASE $DRILL_DB"

    start=$SECONDS
    docker exec "$BACKUP_CONTAINER" cat "/backups/$TARGET" | \
        docker exec -i "$DB_CONTAINER" pg_restore \
            -U "${POSTGRES_USER:-hasta_user}" \
            -d "$DRILL_DB" \
            --no-owner --no-acl --clean --if-exists 2>&1 | tail -20 || true
    elapsed=$((SECONDS - start))

    row_count=$(docker exec "$DB_CONTAINER" psql -U "${POSTGRES_USER:-hasta_user}" -d "$DRILL_DB" \
        -tA -c "SELECT count(*) FROM patients" 2>/dev/null | tr -d '[:space:]' || echo "?")
    [[ -z "$row_count" ]] && row_count="?"

    section "Drill complete"
    info "  restore time:   ${elapsed}s"
    info "  patients rows:  $row_count"

    docker exec "$DB_CONTAINER" psql -U "${POSTGRES_USER:-hasta_user}" -d postgres \
        -c "DROP DATABASE $DRILL_DB" >/dev/null

    mkdir -p "$(dirname "$DRILL_LOG")"
    echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) drill from=$TARGET duration=${elapsed}s patients=${row_count}" >> "$DRILL_LOG"
    info "logged to: $DRILL_LOG"
    exit 0
fi

# ── Live restore path (destructive) ──────────────────────────────────────────
warn "This will DROP and recreate the live database. Data newer than the dump WILL BE LOST."
confirm "Type 'yes' to proceed with live restore"

section "Stopping app services"
docker compose stop backend celery_worker celery_beat || true

section "Restoring into live database"
docker exec "$DB_CONTAINER" psql -U "${POSTGRES_USER:-hasta_user}" -d postgres -c \
    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity
     WHERE datname='${POSTGRES_DB:-hasta}' AND pid <> pg_backend_pid();" >/dev/null

docker exec "$DB_CONTAINER" psql -U "${POSTGRES_USER:-hasta_user}" -d postgres \
    -c "DROP DATABASE IF EXISTS ${POSTGRES_DB:-hasta}" \
    -c "CREATE DATABASE ${POSTGRES_DB:-hasta}"

docker exec "$BACKUP_CONTAINER" cat "/backups/$TARGET" | \
    docker exec -i "$DB_CONTAINER" pg_restore \
        -U "${POSTGRES_USER:-hasta_user}" \
        -d "${POSTGRES_DB:-hasta}" \
        --no-owner --no-acl

section "Restarting app services"
docker compose start backend celery_worker celery_beat

info "restore complete — monitor /health for 5 minutes before declaring success"
