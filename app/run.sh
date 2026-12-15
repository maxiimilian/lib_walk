#!/bin/bash
# Builds the UI and starts both servers: the UI's (libwalk-server) and the MCP server over HTTP (libwalk-mcp --http),
# on the addresses in the config ([server] and [mcp]; ZC_CONFIG picks a profile). Ctrl+C stops both, and if one
# exits, the other is stopped too. Keys (OPENROUTER_API_KEY, ZOTERO_API_KEY, ...) come from .env at the
# repository's root, which the servers read themselves.
set -e
cd "$(dirname "$0")"  # app/

uv sync
(cd web && npm ci && npm run build)

pids=()
trap 'trap - EXIT; kill "${pids[@]}" 2>/dev/null || true; wait' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

uv run --no-sync libwalk-server & pids+=($!)
uv run --no-sync libwalk-mcp --http & pids+=($!)

# Until one of them exits (macOS's bash 3.2 has no `wait -n`)
while kill -0 "${pids[0]}" 2>/dev/null && kill -0 "${pids[1]}" 2>/dev/null; do sleep 1; done
echo "A server exited, stopping the other" >&2
exit 1
