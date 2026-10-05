"""`python -m ewcp.mcp` — MCP stdio server entrypoint."""

import sys

from ewcp.mcp.server import main

sys.exit(main())
