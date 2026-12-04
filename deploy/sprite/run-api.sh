#!/usr/bin/env bash
# Sprite service: the FastAPI app on :8000 (the Sprite URL routes here).
# Settings come from ~/config/api.env (mode 600, never committed).
set -euo pipefail
cd "$HOME/app/apps/api"
set -a
. "$HOME/config/api.env"
set +a
export HF_HUB_DISABLE_XET=1 FASTEMBED_CACHE_PATH="$HOME/models"
for _ in $(seq 1 30); do
  pg_isready -q -h localhost && break
  sleep 1
done
exec .venv/bin/uvicorn shelfwise.main:app --host 0.0.0.0 --port 8000 --no-access-log
