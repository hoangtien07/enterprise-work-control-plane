#!/bin/sh
# Optional secrets file: /app/.env rides the deploy context but is
# gitignored — real deploys should use `fly secrets set` instead.
set -a
[ -f /app/.env ] && . /app/.env
set +a
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8080}"
