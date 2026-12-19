#!/bin/bash
# Builds the UI and starts the app's server (libwalk-server, under gunicorn): the UI on [server] host:port and the MCP
# server over HTTP on [mcp] host:port, from one process that holds the embedding model once (ZC_CONFIG picks a
# profile). Ctrl+C stops it. Keys (OPENROUTER_API_KEY, ZOTERO_API_KEY, ...) come from .env at the repository's root,
# which the server reads itself.
set -e
cd "$(dirname "$0")"  # app/

uv sync
(cd web && npm ci && npm run build)

exec uv run --no-sync libwalk-server
