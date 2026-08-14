#!/bin/sh
# ─────────────────────────────────────────────────────────────────────────────
# Render start script for hasta-backend (the FastAPI web service).
#
# Exists as its own file instead of an inline dockerCommand so render.yaml
# never has to embed quoted shell commands — Render rejected the earlier
# version that packed `sh -c "alembic upgrade head && exec uvicorn ..."`
# directly into the dockerCommand field at service-creation time.
#
# render.yaml just points at this file with: dockerCommand: sh render/start-web.sh
# ─────────────────────────────────────────────────────────────────────────────
set -e

# Render's Postgres gives postgresql://..., this app's async SQLAlchemy
# engine needs postgresql+asyncpg://...
if [ -n "$DATABASE_URL" ]; then
  export DATABASE_URL=$(printf '%s' "$DATABASE_URL" | sed 's#^postgresql://#postgresql+asyncpg://#')
fi

echo "[render] running alembic upgrade head..."
alembic upgrade head

echo "[render] starting uvicorn..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2 --access-log --log-level info
