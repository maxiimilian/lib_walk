# libwalk-core

What the pipeline and the app share. A library: it has no command of its own, except for printing the config.

| Module | What |
|---|---|
| `config.py` | Reads `config/*.yaml` and `.env`; every path under `data/`; GPUs for torch (`devices`) |
| `llm.py` | The named LLMs (`llms` in the config): a local OpenAI-style server or OpenRouter, structured answers, token counts |
| `bundle.py` | The bundle's file names: what the app reads of the pipeline |
| `library.py` | Facets, facet texts, labels under current names |
| `topic_tree.py`, `components.py`, `yaml_io.py` | The hand-kept lists in `data/curated/` |
| `tokens.py` | The LLM's tokenizer, for cutting texts to fit |
| `zotero_api.py` | The Zotero web API (pyzotero) |

## Config

`config/default.yaml`, then the profile `ZC_CONFIG` names (`workstation`, `laptop`, `vps`, or a path), or else
`config/local.yaml` (not committed, e.g. `extends: laptop`). Later files override key by key. Secrets never go into
these files: a setting ending in `_env` names the environment variable that holds one, and those variables can be in
`.env` at the repository's root (not committed; variables already set win).

```bash
uv run --project core python -m libwalk_core.config                 # the merged settings and their files
uv run --project core python -m libwalk_core.config get vllm.port   # one value
eval "$(uv run --project core python -m libwalk_core.config shell vllm)"   # a section as shell variables
```

## Tests

```bash
uv run --with pytest pytest -q tests
```
