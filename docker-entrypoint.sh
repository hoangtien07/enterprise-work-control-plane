#!/bin/sh
# Optional secrets file: /app/.env rides the deploy context but is
# gitignored — real deploys should use `fly secrets set` instead.
# Parse KEY=VALUE lines literally — sourcing would execute shell syntax
# embedded in a value.
if [ -f /app/.env ]; then
    while IFS='=' read -r k v; do
        k="${k#export }"
        case "$k" in
            ''|'#'*|[!A-Za-z_]*|*[!A-Za-z0-9_]*) continue ;;
        esac
        export "$k=$v"
    done < /app/.env
fi
# Honor a command override (`docker run img <cmd>`) instead of swallowing
# it; default to the app server.
if [ "$#" -gt 0 ]; then
    exec "$@"
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8080}"
