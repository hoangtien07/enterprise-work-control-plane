#!/bin/sh
# Secrets come from `fly secrets set` (runtime env) — never from a file
# baked into the image. Honor a command override (`docker run img <cmd>`);
# default to the app server.
if [ "$#" -gt 0 ]; then
    exec "$@"
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8080}"
