"""Deploy entrypoint — `uvicorn app.main:app`.

Dirs and tenant keys come from env (see fly.toml); local defaults keep
`uvicorn app.main:app` working out of the box in dev mode (no keys).
"""
import os

from ewcp.api.app import create_app

app = create_app(
    store_dir=os.environ.get("EWCP_STORE_DIR", "var/ewcp"),
    work_dir=os.environ.get("EWCP_WORK_DIR", "var/work"),
)
