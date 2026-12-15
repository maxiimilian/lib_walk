# LibWalk

Browse a Zotero library by research facet. An LLM summarizes every paper per facet (goal, method, datasets, data and
regime, findings) and labels what it contributes, its place in a hand-kept topic tree (domains, topics, and
subtopics: a primary subtopic and up to three tags, like Zotero collections), and the model components it works on.
The summaries are embedded and clustered per facet. A web app shows the clusters on a map, the papers by topic with
filters, a status page (what the pipeline has not done yet, items without a PDF, likely duplicates), and an assistant
that answers with the library's tools (and about the papers you select with Cmd/Ctrl+click); an MCP server offers the
same tools to other LLMs.

Design decisions, measurements and gotchas are in [CLAUDE.md](CLAUDE.md).

## Layout

| Directory | What |
|---|---|
| [`pipeline/`](pipeline/README.md) | The ingestion pipeline (`lw`): PDFs to summaries, labels, embeddings, and the bundle the app reads |
| [`app/`](app/README.md) | The web app's server (`libwalk-server`, UI in `app/web/`) and the MCP server (`libwalk-mcp`) |
| [`core/`](core/README.md) | What both share: the config, facets and labels, the hand-kept lists, the bundle's format, the LLM client |
| `config/` | Settings: `default.yaml`, a profile per machine (`workstation`, `laptop`, `vps`), `local.yaml` per checkout (not committed) |
| `data/` | Everything else; only `data/curated/` is in git |

`pipeline/`, `app/` and `core/` are separate uv projects, each with its own environment: the app installs no docling,
UMAP or CUDA, and torch only in its CPU build.

```
data/
  curated/   the hand-kept lists: topic_tree.yaml, components.yaml, not_duplicates.yaml, renames.json,
             ignore.txt (in git)
  local/     stays on this machine: webdav/ (a copy of the Zotero WebDAV storage), zotero.sqlite, 1_docling/ (compressed)
  work/      the pipeline's state, by step: 0_zotero.json, 1_text/, 2_vocab/, 3_summaries/, ..., 4_embeddings/
  bundles/   what the app reads, by build time; bundle -> bundles/<the one in use>
  app/       what the app writes: saved clusters, cached group names
```

Machines exchange data only when asked: `lw pull <remote>` and `lw push <remote>` copy the hand-kept lists, the
working state and the bundle between two checkouts over SSH, the newer file winning. PDFs never travel: each machine
reads its own Zotero storage. The app reloads within seconds when a new bundle arrives or a hand-kept list changes.

## Setup

The repository is public. Secrets (API keys, the UI password) live only in environment variables or in `.env` at the
repository's root, which is gitignored. After cloning, enable the pre-commit hook, which refuses commits that contain a secret's value, an
API-key-like string, `.env`, `config/local.yaml` or the library's data:

```bash
git clone git@github.com:maxiimilian/lib_walk.git && cd lib_walk
git config core.hooksPath .githooks
```

The app, the MCP server, and every pipeline step read `.env`; a variable already set in the shell wins. Each is optional:

```bash
# .env
OPENROUTER_API_KEY=...              # LLMs on OpenRouter
OPENALEX_API_KEY=...                # optional, free: more literature searches per day by the assistant
ZOTERO_API_KEY=...                  # steps 0 and 6, the app's Project menu (write access for step 6 and the menu)
CLUSTER_UI_PASSWORD=...             # asks for a password in the app
```

Every checkout gets a `config/local.yaml` with what differs there, usually by extending a profile.
`uv run --project core python -m libwalk_core.config` shows the merged settings.

### Laptop (pipeline for new papers, and the app)

Needs uv, npm, and rsync from Homebrew (`brew install rsync`). Zotero must download files at sync time, so that the
PDFs are in `~/Zotero/storage`.

```yaml
# config/local.yaml
extends: laptop                     # docling in-process, Qwen through OpenRouter, the assistant on DeepSeek
remotes:
  workstation: {host: max@workstation, dir: projects/libwalk}   # ssh destination, the checkout there
  # vps: {host: max@vps, dir: lib_walk}
```

```bash
(cd pipeline && uv sync && uv run lw pull workstation)          # the library's state and bundle, once
(cd app && uv sync && (cd web && npm ci && npm run build) && uv run libwalk-server)   # http://127.0.0.1:8050
(cd pipeline && uv run lw run)                                  # new papers, then the bundle the app picks up
```

### Workstation (the whole library on a GPU)

`extends: workstation` (GPU 2 only, the WebDAV copy's zips, step 1 on docling-serve, Qwen from
`pipeline/scripts/start_vllm_qwen.sh`). See [pipeline/README.md](pipeline/README.md).

### Server (the app, later)

`extends: vps` and Docker; see [app/README.md](app/README.md). From the laptop: `lw push vps`.

## Tests

```bash
(cd core && uv run --with pytest pytest -q tests)
(cd pipeline && uv run --with pytest pytest -q tests)
(cd app && uv run --with pytest pytest -q tests)
```
