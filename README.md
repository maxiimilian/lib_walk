# LibWalk

Browse a Zotero library by research facet. An LLM summarizes every paper per facet (goal, method, datasets, data and
regime, findings) and labels what it contributes, its topic (from a hand-kept topic tree) and the model components it
works on. The summaries are embedded and clustered per facet. A web app shows the clusters on a map, the papers by
topic with filters, a status page (what the pipeline has not done yet, items without a
PDF, likely duplicates) and an assistant that answers with the library's tools (and about the
papers you select with Cmd/Ctrl+click); an MCP server offers the same tools to other LLMs.

Design decisions, measurements and gotchas are in [CLAUDE.md](CLAUDE.md).

## Layout

| Directory | What | Runs on |
|---|---|---|
| `pipeline/` | The ingestion pipeline (`lw`): PDFs to summaries, labels, embeddings, and the bundle the app reads | a laptop or a GPU workstation, on demand |
| `app/` | The web app's server (`libwalk-server`, UI in `app/web/`) and the MCP server (`libwalk-mcp`) | the server (VPS), in Docker or with uv |
| `core/` | What both share: the config, facets and labels, the hand-kept lists, the bundle's format, the LLM client | — |
| `data/curated/` | The hand-kept lists: `topic_tree.yaml`, `components.yaml`, `renames.json`, `not_duplicates.yaml` | edited on the server, committed |
| `config/` | Settings per machine (`default.yaml` and profiles; `local.yaml` per checkout, not committed) | — |

`pipeline/` and `app/` are separate uv projects, each with its own environment: the app installs no docling, UMAP or
CUDA, and torch only in its CPU build.

How the data moves: the server is the hub. A pipeline run (`lw run`) locks the hub, pulls the hand-kept lists and the
pipeline's working state from it (summaries, labels, the papers' text, embeddings; ~260 MB, only what changed), runs
the steps on new papers, builds the bundle (~30 MB: papers, labels, embeddings, vocabulary, pipeline status) and
publishes it to `data/bundles/<time>/` on the server, then points `data/bundle` there. The app reloads within seconds,
without a restart, and so it does when a hand-kept list is edited. PDFs and converted documents never travel: each
machine reads its own copy of the Zotero storage.

## Setup

The repository is public. Secrets (API keys, the UI password) live only in environment variables, never in a file of
the repository: export them in your shell, or put them in `app/.env` for Docker (gitignored). After cloning, enable
the pre-commit hook, which refuses commits that contain a secret's value, an API-key-like string, `.env`,
`config/local.yaml` or the library's data:

```bash
git clone git@github.com:maxiimilian/lib_walk.git && cd lib_walk
git config core.hooksPath .githooks
```

Every machine gets a `config/local.yaml` (not committed) with what differs there, usually by extending a profile.
`uv run --project core python -m libwalk_core.config` shows the merged settings.

### The server (app)

```yaml
# config/local.yaml
extends: vps
llms:
  sonnet:                     # another LLM for the assistant, one with tool calls
    provider: openrouter
    model: anthropic/claude-sonnet-5.5
llm:
  chat: sonnet
mcp:
  allowed_hosts: [vps]        # the names MCP clients use for this server (Tailscale)
```

```bash
cat > app/.env <<'EOF'
ZC_CONFIG=local
UI_BIND=127.0.0.1             # where your reverse proxy reaches the UI (port 8050)
MCP_BIND=100.x.y.z            # this server's Tailscale address: MCP only there (port 8060)
HOST_UID=1000
HOST_GID=1000
OPENROUTER_API_KEY=...
ZOTERO_API_KEY=...            # the Project menu
EOF
docker compose -f app/compose.yml up -d --build
```

Without Docker: `cd app && uv sync && (cd web && npm ci && npm run build)`, then `uv run libwalk-server` and
`uv run libwalk-mcp --http`, with `extends: vps`, `server.host` set to 127.0.0.1 and `mcp.host` to the Tailscale address. `CLUSTER_UI_PASSWORD`
makes the app ask for a password (user `zotero`), if your proxy does not.

The app shows nothing until the first bundle arrives. Edit the topic tree and the component list in `data/curated/` here and
commit them; the app shows an edit on the next page load, and the next pipeline run uses it.

### A pipeline machine

```yaml
# config/local.yaml
extends: laptop               # or workstation (Qwen on its GPU)
hub:
  host: max@vps               # ssh to the server (Tailscale)
```

The laptop profile runs the LLM steps on the library's model, Qwen3.8, through OpenRouter (`llms.qwen-openrouter`).

```bash
cd pipeline && uv sync
export OPENROUTER_API_KEY=... ZOTERO_API_KEY=...
uv run lw run                 # pull, steps 0-4 and 6 on new papers, bundle, publish
```

The laptop profile converts PDFs with docling in-process and reads them from the local Zotero's storage
(`~/Zotero/storage/*/*.pdf`; Zotero must download files at sync time). The workstation's runs `./scripts/start_vllm_qwen.sh`
for Qwen and `./scripts/start_docling.sh` with `./scripts/start_vllm.sh` for docling-serve. Summaries written by
another LLM word things differently, so keep one model for the library's steps.

## The pipeline

```bash
lw run [--from 3 | --only 3c 3d] [--local]   # with the hub around it (--local: without)
lw step 3 --limit 20                         # one step with its options (lw step 3 --help)
lw bundle | lw pull | lw publish             # the parts of a run on their own
lw hub | lw unlock                           # the hub's bundles and lock; clear a lock a broken run left
```

| Step | What it does |
|---|---|
| 0 | Copies the library's metadata from the Zotero web API; later runs fetch only the changes |
| 1 | PDFs to DoclingDocument JSON (docling-serve with a VLM on GPUs, or docling in-process, `docling.mode`) and each paper's text, which later steps read |
| 2 | Terms per paper and a controlled vocabulary, so summaries name concepts the same way |
| 3 | Facet summaries |
| 3b | New method or not, kind of knowledge, method roles |
| 3c | Topic and subtopic from `data/curated/topic_tree.yaml` (`--draft` proposes a first tree) |
| 3d | Model components from `data/curated/components.yaml` |
| 4 | bge-m3 embeddings (cached), consensus clustering trees and 2-D layouts per facet |
| 6 | The topic tree and the model components as Zotero collections, "Topic tree (auto)" and "Model components (auto)" (`ZOTERO_API_KEY` with write access; `--dry-run` shows the changes). It changes nothing outside these collections. |

## Tests

```bash
(cd core && uv run --with pytest pytest -q tests)
(cd pipeline && uv run --with pytest pytest -q tests)
(cd app && uv run --with pytest pytest -q tests)
```
