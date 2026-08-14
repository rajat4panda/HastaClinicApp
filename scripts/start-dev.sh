#!/usr/bin/env bash
# Quick start for local development
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

[[ ! -f .env ]] && cp .env.example .env && echo "Copied .env.example → .env"
docker compose up --build
