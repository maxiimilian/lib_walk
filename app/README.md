# libwalk-app

The web app and the MCP server. Both read the bundle the pipeline builds (`data/bundle`) and the hand-kept lists
(`data/curated/`), and reload within seconds when either changes. No GPU needed; torch comes in its CPU build.

- `libwalk-server` (`serve.py`, `server.py`): the UI and its API on `server.host:port` (8050), under gunicorn (one
  worker process with `server.threads` threads), and the MCP server over HTTP on `mcp.host:port` (8060) from the same
  process, so the embedding model (bge-m3, ~2.3 GB) is in memory once; `--no-mcp` leaves the MCP server out. Map of each facet's clusters, topic
  tree with filters, status page, and an assistant (`chat.py`) that uses the MCP tools with the LLM picked in its
  panel (any under `llms` in the config). Writes only to `data/app/` (saved clusters, cached group names) and, when
  asked, to `data/curated/not_duplicates.yaml` and Zotero collections.
- `libwalk-mcp` (`mcp_server.py`): the library's search tools for other LLM clients, over stdio (`.mcp.json` registers
  it for Claude Code), or alone with `--http` on `mcp.host:port` (8060), loading a model of its own.
- `web/`: the UI, React + TypeScript + Vite; build it after every change.

```bash
./run.sh                                       # all of it: sync, build the UI, start the server (Ctrl+C stops it)

# or one by one
uv sync
(cd web && npm ci && npm run build)            # the UI into web/dist
uv run libwalk-server                          # the UI and the MCP server over HTTP
./run_dev.sh                                   # the UI with live reload on :5173, with its API server on :8050
```

Optional environment: `OPENROUTER_API_KEY` (OpenRouter LLMs), `OPENALEX_API_KEY` (the assistant's literature search), `ZOTERO_API_KEY` (the Collections menu, adding papers to a
project or bookmark list), `CLUSTER_UI_PASSWORD` (asks for a password, user `zotero`). All of them go into `.env` at the
repository's root (see the [README](../README.md#setup) there).

To install the UI as an app: in Chrome or Edge the install icon in the address bar of http://localhost:8050, in Safari
File > Add to Dock, on a phone "Add to Home Screen". It opens without the server too, with the library as last loaded.
Installing from another machine needs https (e.g. the reverse proxy).

## On a server, in Docker

`compose.yml` and `Dockerfile` (built from the repository's root; the image builds the UI itself) run the server
(the UI and the MCP server, one container) with the `vps` profile. The checkout's `data/` and `config/` are mounted, so a bundle `lw push` sends shows at once.
Settings in `.env` at the repository's root (not committed):

```bash
UI_BIND=127.0.0.1                 # where a reverse proxy reaches the UI
MCP_BIND=100.x.y.z                # the server's Tailscale address
HOST_UID=1000
HOST_GID=1000
OPENROUTER_API_KEY=...
ZOTERO_API_KEY=...
OPENALEX_API_KEY=...
ZC_CONFIG=local                   # optional: a config/local.yaml with `extends: vps` and your own settings
```

```bash
docker compose --env-file .env -f app/compose.yml up -d --build --remove-orphans
```

## Tests

```bash
uv run --with pytest pytest -q tests
```
