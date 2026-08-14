#!/bin/sh
# ─────────────────────────────────────────────────────────────────────────────
# Render start wrapper.
#
# Render's managed Postgres injects DATABASE_URL as:
#   postgresql://user:pass@host:port/db
# This app's async SQLAlchemy engine (backend/app/core/database.py) needs:
#   postgresql+asyncpg://user:pass@host:port/db
# Render's Blueprint syntax has no string interpolation (documented), so we
# do the rewrite here instead — this is the pattern Render's own docs
# recommend ("pair environment variables with a start script that performs
# the interpolation for you").
#
# Usage (see render.yaml): every dockerCommand / preDeployCommand in this
# project is `sh render/entrypoint.sh <real command>`. Whatever you pass
# after this script's own name is exec'd once the fix-up is done.
# ─────────────────────────────────────────────────────────────────────────────
set -e

if [ -n "$DATABASE_URL" ]; then
  export DATABASE_URL=$(printf '%s' "$DATABASE_URL" | sed 's#^postgresql://#postgresql+asyncpg://#')
fi

exec "$@"
