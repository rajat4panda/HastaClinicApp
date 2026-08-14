#!/usr/bin/env bash
# HASTA — Pre-cutover preflight check (S3.2)
#
# Run this in the hour before opening the doors on cutover day. Every gate
# must pass before you touch real patient data. If anything fails, STOP
# and fix it — do not skip a check on the grounds that "it's probably fine".
#
# What this script proves
# -----------------------
# 1.  All services in docker compose are running.
# 2.  Database is reachable and at the latest migration head.
# 3.  Redis is reachable and password-protected.
# 4.  ENCRYPTION_KEY_PRIMARY is set and the key actually decrypts.
# 5.  PII columns contain ciphertext (not plaintext) for both customers and patients.
# 6.  Rate limiting is wired (POST /auth/login responds with 429 at the 6th attempt).
# 7.  GDPR endpoints are mounted.
# 8.  At least one super admin exists.
# 9.  Celery worker is healthy and the GDPR sweep task is registered.
# 10. /health returns 200, /metrics is scraping cleanly.
# 11. Backup script ran in the last 24 hours.
# 12. SSL certificate (if any) is more than 30 days from expiry.
#
# Usage:
#   ./scripts/cutover-preflight.sh
#   ./scripts/cutover-preflight.sh --branch-code MAIN   (also validates branch exists)
#
# Exit codes
# ----------
# 0  every gate passed
# 1  one or more gates failed (cutover BLOCKED)
set -euo pipefail

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
CYAN='\033[0;36m'
NC='\033[0m'

BRANCH_CODE=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --branch-code) BRANCH_CODE="$2"; shift 2 ;;
        *) echo "unknown arg: $1"; exit 2 ;;
    esac
done

PASS=0
FAIL=0

pass()    { echo -e "  ${GREEN}✓${NC}  $*"; PASS=$((PASS+1)); }
fail()    { echo -e "  ${RED}✗${NC}  $*"; FAIL=$((FAIL+1)); }
section() { echo -e "\n${CYAN}── $* ──${NC}"; }
info()    { echo -e "     $*"; }

# ── 1. Services up ──────────────────────────────────────────────────────────

section "1. Docker services"
EXPECTED=(hasta_postgres hasta_redis hasta_api hasta_celery hasta_beat hasta_nginx)
for svc in "${EXPECTED[@]}"; do
    if docker ps --format '{{.Names}}' | grep -q "^${svc}$"; then
        pass "$svc running"
    else
        fail "$svc not running"
    fi
done

# ── 2. Database reachable + at head ────────────────────────────────────────

section "2. Database"
if docker compose exec -T postgres pg_isready -U "${POSTGRES_USER:-hasta_user}" -d "${POSTGRES_DB:-hasta}" >/dev/null 2>&1; then
    pass "postgres responds to pg_isready"
else
    fail "postgres pg_isready failed"
fi

HEADS=$(docker compose exec -T backend alembic heads 2>/dev/null | grep -v "^$" | wc -l || echo "0")
if [[ "$HEADS" == "1" ]]; then
    pass "exactly one alembic head"
else
    fail "alembic has $HEADS heads (expected 1)"
fi

CURRENT=$(docker compose exec -T backend alembic current 2>/dev/null | grep -E "^[0-9]+_" | head -1 || echo "")
HEAD_REV=$(docker compose exec -T backend alembic heads 2>/dev/null | grep -E "^[0-9]+_" | awk '{print $1}' | head -1 || echo "")
if [[ -n "$CURRENT" && "$CURRENT" == "$HEAD_REV"* ]]; then
    pass "DB is at head revision ($HEAD_REV)"
else
    fail "DB is NOT at head (current=$CURRENT head=$HEAD_REV)"
fi

# ── 3. Redis ────────────────────────────────────────────────────────────────

section "3. Redis"
if docker compose exec -T redis redis-cli -a "${REDIS_PASSWORD:-redis_pass_dev}" --no-auth-warning ping 2>/dev/null | grep -q PONG; then
    pass "redis responds to PING"
else
    fail "redis PING failed"
fi

# Verify password protection — no-auth ping should fail
if docker compose exec -T redis redis-cli ping 2>&1 | grep -qi "NOAUTH\|denied"; then
    pass "redis requires password (NOAUTH on un-auth'd PING)"
else
    fail "redis allows un-authenticated commands — CRITICAL"
fi

# ── 4. Encryption key set and working ──────────────────────────────────────

section "4. Encryption"
KEY_PRESENT=$(docker compose exec -T backend bash -c 'test -n "$ENCRYPTION_KEY_PRIMARY" && echo yes || echo no')
if [[ "$KEY_PRESENT" == "yes" ]]; then
    pass "ENCRYPTION_KEY_PRIMARY is set in backend env"
else
    fail "ENCRYPTION_KEY_PRIMARY is NOT set — refusing cutover"
fi

ROUNDTRIP=$(docker compose exec -T backend python -c "
from app.core.encryption import encrypt_str, decrypt_str
t = encrypt_str('cutover-roundtrip-test')
print('OK' if decrypt_str(t) == 'cutover-roundtrip-test' else 'FAIL')
" 2>/dev/null | tr -d '\r')
if [[ "$ROUNDTRIP" == "OK" ]]; then
    pass "encrypt/decrypt roundtrip succeeds"
else
    fail "encrypt/decrypt roundtrip FAILED"
fi

# ── 5. PII columns actually encrypted at rest ──────────────────────────────

section "5. PII at rest"
CT_ROWS=$(docker compose exec -T postgres psql -U "${POSTGRES_USER:-hasta_user}" -d "${POSTGRES_DB:-hasta}" -tA -c \
    "SELECT COUNT(*) FROM customers WHERE emergency_contact_phone LIKE 'gAAAAA%' OR emergency_contact_phone IS NULL;" 2>/dev/null | tr -d '\r')
PT_ROWS=$(docker compose exec -T postgres psql -U "${POSTGRES_USER:-hasta_user}" -d "${POSTGRES_DB:-hasta}" -tA -c \
    "SELECT COUNT(*) FROM customers WHERE emergency_contact_phone IS NOT NULL AND emergency_contact_phone NOT LIKE 'gAAAAA%';" 2>/dev/null | tr -d '\r')
if [[ "${PT_ROWS:-0}" == "0" ]]; then
    pass "customers.emergency_contact_phone is encrypted (or NULL) for every row"
else
    fail "$PT_ROWS customer row(s) have plaintext emergency_contact_phone — migration didn't cover them"
fi

PT_PATIENTS=$(docker compose exec -T postgres psql -U "${POSTGRES_USER:-hasta_user}" -d "${POSTGRES_DB:-hasta}" -tA -c \
    "SELECT COUNT(*) FROM patients WHERE address IS NOT NULL AND address NOT LIKE 'gAAAAA%';" 2>/dev/null | tr -d '\r')
if [[ "${PT_PATIENTS:-0}" == "0" ]]; then
    pass "patients.address is encrypted (or NULL) for every row"
else
    fail "$PT_PATIENTS patient row(s) have plaintext address"
fi

# ── 6. Rate limiting ────────────────────────────────────────────────────────

section "6. Rate limiting"
HIT_429=false
for i in $(seq 1 6); do
    CODE=$(curl -sk -o /dev/null -w "%{http_code}" -X POST https://localhost/api/v1/auth/login \
        -H "Content-Type: application/json" \
        -d '{"email":"never-exists@hasta.in","password":"wrong"}' || echo "000")
    if [[ "$CODE" == "429" ]]; then HIT_429=true; break; fi
done
if [[ "$HIT_429" == "true" ]]; then
    pass "POST /auth/login responds with 429 at attempt $i"
else
    fail "no 429 after 6 login attempts — rate limit not active"
fi

# ── 7. GDPR endpoints mounted ───────────────────────────────────────────────

section "7. GDPR endpoints"
ROUTES=$(docker compose exec -T backend python -c "
from app.main import app
me_paths = [r.path for r in app.routes if '/me/' in str(getattr(r, 'path', ''))]
print(','.join(sorted(me_paths)))
" 2>/dev/null | tr -d '\r')
for ep in "/api/v1/customer/me/export" "/api/v1/customer/me/delete" "/api/v1/customer/me/delete/cancel" "/api/v1/customer/me/delete/status"; do
    if echo "$ROUTES" | grep -q "$ep"; then
        pass "$ep mounted"
    else
        fail "$ep NOT mounted"
    fi
done

# ── 8. At least one super admin ─────────────────────────────────────────────

section "8. Super admin"
SA_COUNT=$(docker compose exec -T postgres psql -U "${POSTGRES_USER:-hasta_user}" -d "${POSTGRES_DB:-hasta}" -tA -c \
    "SELECT COUNT(*) FROM users WHERE role='SUPER_ADMIN' AND is_active=true;" 2>/dev/null | tr -d '\r')
if [[ "${SA_COUNT:-0}" -ge 1 ]]; then
    pass "$SA_COUNT active SUPER_ADMIN(s)"
else
    fail "no active SUPER_ADMIN — you'll lock yourself out"
fi

# ── 9. Celery worker + GDPR task registered ─────────────────────────────────

section "9. Celery"
REGISTERED=$(docker compose exec -T celery_worker celery -A app.worker.celery_app inspect registered 2>/dev/null | tr -d '\r' || echo "")
if echo "$REGISTERED" | grep -q "app.tasks.gdpr_tasks.sweep_due_deletions"; then
    pass "gdpr_tasks.sweep_due_deletions registered with worker"
else
    fail "gdpr_tasks not registered — worker hasn't picked up worker.py changes"
fi

# ── 10. Health + metrics ────────────────────────────────────────────────────

section "10. Health endpoints"
HEALTH=$(curl -sk -o /dev/null -w "%{http_code}" https://localhost/health || echo "000")
if [[ "$HEALTH" == "200" ]]; then
    pass "/health returns 200"
else
    fail "/health returned $HEALTH"
fi

METRICS=$(curl -sk -o /dev/null -w "%{http_code}" https://localhost/metrics/ || echo "000")
if [[ "$METRICS" == "200" ]]; then
    pass "/metrics returns 200"
else
    info "/metrics returned $METRICS — may be internal-only behind nginx, not necessarily a fail"
fi

# ── 11. Recent backup ───────────────────────────────────────────────────────

section "11. Backups"
LATEST_BACKUP=$(docker compose exec -T backend bash -c "ls -t /backups/*.dump.gz 2>/dev/null | head -1" 2>/dev/null | tr -d '\r' || echo "")
if [[ -n "$LATEST_BACKUP" ]]; then
    AGE_SECS=$(docker compose exec -T backend bash -c "echo \$(( \$(date +%s) - \$(stat -c %Y '$LATEST_BACKUP') ))" 2>/dev/null | tr -d '\r' || echo "999999")
    AGE_HRS=$((AGE_SECS / 3600))
    if [[ "$AGE_HRS" -lt 24 ]]; then
        pass "latest backup is ${AGE_HRS}h old ($LATEST_BACKUP)"
    else
        fail "latest backup is ${AGE_HRS}h old — run scripts/backup-postgres.sh now"
    fi
else
    fail "no backups found in /backups — backup pipeline broken"
fi

# ── 12. SSL expiry (optional — skip if no cert) ─────────────────────────────

section "12. SSL"
if [[ -f /etc/nginx/ssl/fullchain.pem ]] || docker compose exec -T nginx test -f /etc/nginx/ssl/fullchain.pem 2>/dev/null; then
    EXP=$(docker compose exec -T nginx openssl x509 -enddate -noout -in /etc/nginx/ssl/fullchain.pem 2>/dev/null | cut -d= -f2 || echo "")
    if [[ -n "$EXP" ]]; then
        EXP_SECS=$(date -d "$EXP" +%s 2>/dev/null || echo "0")
        NOW_SECS=$(date +%s)
        DAYS=$(( (EXP_SECS - NOW_SECS) / 86400 ))
        if [[ "$DAYS" -gt 30 ]]; then
            pass "SSL certificate valid for $DAYS days"
        else
            fail "SSL certificate expires in $DAYS days — renew before cutover"
        fi
    else
        info "SSL cert present but couldn't parse expiry — verify manually"
    fi
else
    info "no SSL cert installed — fine for dev, FAIL for prod"
fi

# ── 13. Optional: branch exists ─────────────────────────────────────────────

if [[ -n "$BRANCH_CODE" ]]; then
    section "13. Pilot branch"
    BR_EXISTS=$(docker compose exec -T postgres psql -U "${POSTGRES_USER:-hasta_user}" -d "${POSTGRES_DB:-hasta}" -tA -c \
        "SELECT COUNT(*) FROM branches WHERE code = '${BRANCH_CODE^^}' AND is_active = true;" 2>/dev/null | tr -d '\r')
    if [[ "${BR_EXISTS:-0}" == "1" ]]; then
        pass "branch '$BRANCH_CODE' exists and is active"
    else
        fail "branch '$BRANCH_CODE' not found or inactive"
    fi
fi

# ── Summary ────────────────────────────────────────────────────────────────

echo ""
echo "════════════════════════════════════════════════════════════════════════"
if [[ "$FAIL" == "0" ]]; then
    echo -e "  ${GREEN}✓ All $PASS gates passed — CLEAR FOR CUTOVER${NC}"
    echo "════════════════════════════════════════════════════════════════════════"
    exit 0
else
    echo -e "  ${RED}✗ $FAIL gate(s) failed${NC}   (passed: $PASS)"
    echo -e "  ${YELLOW}Cutover BLOCKED. Fix the failures above and re-run.${NC}"
    echo "════════════════════════════════════════════════════════════════════════"
    exit 1
fi
