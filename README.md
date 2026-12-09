# LibWalk

Browse a Zotero library by research facet. An LLM summarizes every paper per facet (goal, method, datasets, data and
regime, findings) and labels what it contributes, its topic (from a hand-kept topic tree) and the model components it
works on. The summaries are embedded and clustered per facet. A web app shows the clusters on a map, the papers by
topic with filters, an editor for the topic tree, a status page (what the pipeline has not done yet, items without a
PDF, likely duplicates) and an assistant that answers with the library's tools (and about the
papers you select with Cmd/Ctrl+click); an MCP server offers the same tools to other LLMs.

Design decisions, measurements and gotchas are in [CLAUDE.md](CLAUDE.md).

## Setup on a new machine

The repository is public. Secrets (API keys, the UI password) live only in environment variables, never in a file of
the repository: export them in your shell, or put them in a `.env` file next to `docker-compose.yml` for Docker
(gitignored). After cloning, enable the pre-commit hook, which refuses commits that contain a secret's value, an
API-key-like string, `.env`, `config/local.toml` or the library's data:

```bash
git clone git@github.com:maxiimilian/lib_walk.git && cd lib_walk
git config core.hooksPath .githooks
```

1. **Python** (3.12+, [uv](https://docs.astral.sh/uv/)): `uv sync`. torch comes from PyTorch's CUDA 12.6 index; on a
   machine without a GPU it runs on the CPU as well, or use Docker (below), whose image has the CPU build.
2. **Web app** (Node 24): `cd web && npm install && npm run build`.
3. **Data**: the papers' files, matched by the glob `paths.pdfs` in the config: a copy of Zotero's WebDAV storage
   (`data/1_lib/*.zip`, the default) or the storage folder of a local Zotero (`~/Zotero/storage/*/*.pdf`). Titles,
   authors and years come from the Zotero web API (step 0, `ZOTERO_API_KEY`; set `zotero.library_id` to your user
   id), or from a `zotero.sqlite` with `zotero.metadata = "sqlite"`. Outputs go to `data/`. The hand-kept
   `data/topic_tree.yaml` and `data/components.yaml` (YAML lists of names and definitions, edited by hand; the tree
   also in the app's editor) are the only files of `data/` in the repository.
4. **Config**: create `config/local.toml` (not committed) with the settings that differ on this machine, usually by
   extending a profile:

   ```toml
   extends = "vps"            # or "workstation", "docker"; see config/*.toml

   [llm.openrouter]
   model = "qwen/..."         # an OpenRouter model with structured outputs
   chat_model = "..."         # the assistant's model, one with tool calls
   ```

   `uv run python config.py` shows the merged settings. Secrets are environment variables named in the config
   (`OPENROUTER_API_KEY`, `CLUSTER_UI_PASSWORD`, `ZOTERO_API_KEY`).
5. **LLM**: a local server (`[llm.local]`, e.g. `./start_vllm_qwen.sh`, settings in `[vllm]`, needs a GPU with ~40 GB),
   OpenRouter (`[llm.openrouter]`, one key in `OPENROUTER_API_KEY`), or both. `[llm]` picks one for the pipeline
   (`steps`) and the assistant's default (`chat`); in the app the assistant can switch between them (⚙), and the map's
   group names use the assistant's choice. Every LLM call goes through the server; the browser never sees a key.

## Running

```bash
uv run python pipeline.py              # steps 0-4 and 6 on new papers; each skips what it has done
uv run python step_5_cluster_ui.py     # the web app on [server] host:port (default http://127.0.0.1:8050)
uv run python mcp_server.py --http     # MCP for LLM clients outside the app on [mcp] host:port/mcp (stdio without --http)
```

| Step | What it does |
|---|---|
| 0 `step_0_zotero_sync.py` | Copies the library's metadata from the Zotero web API; later runs fetch only the changes |
| 1 `step_1_pdf_to_md.py` | PDFs to DoclingDocument JSON: docling-serve with a VLM on GPUs, or docling in-process on a CPU (`docling.mode`) |
| 2 `step_2_build_vocab.py` | Terms per paper and a controlled vocabulary, so summaries name concepts the same way |
| 3 `step_3_summarize.py` | Facet summaries |
| 3b `step_3b_contribution.py` | New method or not, kind of knowledge, method roles |
| 3c `step_3c_topics.py` | Topic and subtopic from `data/topic_tree.yaml` (`--draft` proposes a first tree) |
| 3d `step_3d_components.py` | Model components from `data/components.yaml` |
| 4 `step_4_embed.py` | bge-m3 embeddings (cached), consensus clustering trees and 2-D layouts per facet |
| 6 `step_6_zotero_collections.py` | The topic tree and the model components as Zotero collections, "Topic tree (auto)" and "Model components (auto)", kept up to date through the web API (`ZOTERO_API_KEY` with write access; `--dry-run` shows the changes). It changes nothing outside these collections. |
| 5 `step_5_cluster_ui.py` | The web app and its API |

Restart the web app and the MCP server after steps 3c, 3d or 4, so they read the new data. Start the web app with
`ZOTERO_API_KEY` set to use the "Project" menu: it highlights the papers of one of your paper projects (the
collections under `zotero.projects_root`) and adds papers to it. On a public server set
`CLUSTER_UI_PASSWORD`: the app then asks for it (user `zotero`, `[server] user`).

## Docker (optional)

One CPU image serves the web app, the MCP server and the pipeline; the data directory, the topic tree, the component
list and the Hugging Face model cache come from the host, settings from `config/docker.toml` (or `ZC_CONFIG`).

```bash
HOST_UID=$(id -u) HOST_GID=$(id -g) docker compose up -d ui                        # web app on :8050 (UI_PORT)
HOST_UID=$(id -u) HOST_GID=$(id -g) docker compose --profile mcp up -d mcp         # MCP server on :8060/mcp
HOST_UID=$(id -u) HOST_GID=$(id -g) docker compose --profile pipeline run --rm pipeline --from 3
docker compose --profile gpu up -d vllm                                  # Qwen in a container (CUDA 13 driver)
```

The LLM steps need an LLM the containers can reach: the `vllm` service, a vLLM on the host
(`llm.local.base_url = "http://host.docker.internal:8001/v1"` and `vllm.host = "0.0.0.0"`), or OpenRouter. The app's
assistant runs in the `ui` container and needs no MCP server; the `mcp` profile is for LLM clients outside the app.

## Tests

```bash
uv run --with pytest pytest -q tests
```
