#!/bin/bash
# For working on the UI: starts the app server (libwalk-server, the API on [server] host:port) and Vite's dev server,
# which serves the UI with live reload on http://localhost:5173 and forwards /api to localhost:8050. Ctrl+C stops both,
# and if one exits, the other is stopped too. Changes to the Python code need a restart. Without the MCP server
# (--no-mcp), which the UI does not use. Keys come from .env at the repository's root, which the server reads itself.
set -e
cd "$(dirname "$0")"  # app/

uv sync
# Install the packages when they are missing or package-lock.json has changed since
[ web/node_modules/.package-lock.json -nt web/package-lock.json ] || (cd web && npm ci)

pids=()
trap 'trap - EXIT; kill "${pids[@]}" 2>/dev/null || true; wait' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

uv run --no-sync libwalk-server --no-mcp & pids+=($!)
# Vite itself rather than `npm run dev`, whose shell would not pass the signal on
(cd web && exec ./node_modules/.bin/vite) & pids+=($!)

# Until one of them exits (macOS's bash 3.2 has no `wait -n`)
while kill -0 "${pids[0]}" 2>/dev/null && kill -0 "${pids[1]}" 2>/dev/null; do sleep 1; done
echo "A server exited, stopping the other" >&2
exit 1
