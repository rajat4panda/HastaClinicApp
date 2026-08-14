#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
#  HASTA Platform — Production Deploy Script
#  Usage:
#    ./scripts/deploy.sh                 # deploy current HEAD
#    ./scripts/deploy.sh --tag v1.2.0    # deploy a specific image tag
#    ./scripts/deploy.sh --rollback      # rollback to previous deployment
#    ./scripts/deploy.sh --dry-run       # show what would happen
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; CYAN='\033[0;36m'; NC='\033[0m'
info()    { echo -e "${GREEN}[deploy]${NC}  $*"; }
warn()    { echo -e "${YELLOW}[deploy]${NC}  $*"; }
error()   { echo -e "${RED}[deploy]${NC}  $*"; exit 1; }
section() { echo -e "\n${CYAN}══ $* ══${NC}"; }

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

TAG="${DEPLOY_TAG:-$(git rev-parse --short HEAD 2>/dev/null || echo 'latest')}"
REGISTRY="${GHCR_REGISTRY:-ghcr.io/hasta-clinics/hasta-platform}"
COMPOSE_FILES="-f docker-compose.yml -f docker-compose.prod.yml"
DRY_RUN=false
ROLLBACK=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tag)      TAG="$2";       shift 2 ;;
    --dry-run)  DRY_RUN=true;   shift   ;;
    --rollback) ROLLBACK=true;  shift   ;;
    --help) echo "Usage: $0 [--tag <tag>] [--dry-run] [--rollback]"; exit 0 ;;
    *) error "Unknown argument: $1" ;;
  esac
done

run() { [[ "$DRY_RUN" == true ]] && echo "  [dry-run] $*" || "$@"; }

section "Preflight"
command -v docker >/dev/null 2>&1 || error "docker not installed"
docker compose version >/dev/null 2>&1 || error "docker compose v2 not installed"
[[ -f ".env" ]] || error ".env file not found — copy .env.production.example → .env"
info "Tag: $TAG | Dry run: $DRY_RUN"

[[ "$ROLLBACK" == true ]] && {
  PREV="$(cat .deploy-previous-tag 2>/dev/null || echo '')"
  [[ -z "$PREV" ]] && error "No previous tag (.deploy-previous-tag missing)"
  warn "Rolling back → $PREV"; TAG="$PREV"
}

section "Pull Images"
run docker pull "${REGISTRY}/backend:${TAG}"
run docker pull "${REGISTRY}/frontend:${TAG}"

section "Database Migrations"
run docker compose $COMPOSE_FILES run --rm backend alembic upgrade head
info "Migrations applied"

section "Zero-Downtime Restart"
run docker compose $COMPOSE_FILES up -d --no-deps --scale backend=2 backend
sleep 12
run docker compose $COMPOSE_FILES up -d --no-deps --scale backend=1 backend
run docker compose $COMPOSE_FILES up -d --no-deps celery_worker celery_beat frontend nginx
info "Services restarted"

section "Health Check"
MAX_WAIT=60; ELAPSED=0
until curl -sf http://localhost:8000/health >/dev/null 2>&1; do
  [[ $ELAPSED -ge $MAX_WAIT ]] && error "Health check timed out after ${MAX_WAIT}s"
  sleep 3; ELAPSED=$((ELAPSED + 3)); printf "."
done
echo ""; info "Health check passed ✓"

section "Deployment Record"
if [[ "$ROLLBACK" == false && "$DRY_RUN" == false ]]; then
  cat .deploy-current-tag 2>/dev/null > .deploy-previous-tag || true
  echo "$TAG" > .deploy-current-tag
fi

section "Cleanup"
run docker image prune -f --filter "until=24h"

echo ""
echo -e "${GREEN}╔════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║   HASTA deployed successfully ✓        ║${NC}"
echo -e "${GREEN}╠════════════════════════════════════════╣${NC}"
printf  "${GREEN}║${NC}  %-18s %-20s${GREEN}║${NC}\n" "Tag" "$TAG"
echo -e "${GREEN}╚════════════════════════════════════════╝${NC}"
