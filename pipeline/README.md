# libwalk-pipeline

Turns the Zotero library into what the app shows: per paper the text, facet summaries, contribution, topic and
model-component labels, then embeddings and clustering trees per facet, packed into a bundle. Runs on demand: on the GPU
workstation (the whole library) or on a laptop (a few new papers). Every step skips work it has done, so a run without
new papers only checks. API keys come from `.env` at the repository's root.

```bash
uv sync
uv run lw run                                  # steps 0-4 and 6 on new papers, then the bundle
uv run lw run --from 3                         # from step 3 (--only 3c 3d: just these)
uv run lw step 3e --draft-list                 # a first method list, data/curated/methods.yaml (once)
uv run lw step 1 --dry-run                     # the new PDFs a run would convert
uv run lw step 3 --limit 20                    # one step with its options (lw step 3 --help)
uv run lw bundle                               # build the bundle from what the steps wrote, and use it
uv run lw pull workstation [curated work bundle]   # from another checkout (all three by default)
uv run lw push vps [curated work bundle]       # to another checkout
uv run lw run --pull workstation --push vps    # around a run
uv run lw bundles [vps]                        # the bundles here or there
```

| Step | Writes (under `data/work/`) | Needs |
|---|---|---|
| 0 | `0_zotero.json`: the library's metadata from the Zotero web API | `ZOTERO_API_KEY` |
| 1 | `1_text/`: each paper's text from its PDF (`paths.pdfs`); the DoclingDocument goes to `data/local/1_docling/` | docling-serve (`docling.mode: server`) or nothing (`local`) |
| 2 | `2_vocab/`: terms per paper and a frozen vocabulary | the LLM (`llm.steps`) |
| 3 | `3_summaries/`: facet summaries | the LLM |
| 3b | `3b_contributions/`: new method or not, kind of knowledge, method roles | the LLM |
| 3e | `3e_methods/`: step 3b's methods split into single methods, aligned to `data/curated/methods.yaml`, and methods found in the text (runs before 3c) | the LLM |
| 3c | `3c_topics/`: a primary subtopic and up to three tags from `data/curated/topic_tree.yaml` (domains, topics, subtopics) | the LLM |
| 3d | `3d_components/`: model components from `data/curated/components.yaml` (grouped by domain) | the LLM |
| 4 | `4_embeddings/`: bge-m3 embeddings, consensus trees, 2-D layouts, `papers.json` | a GPU or MPS helps |
| 6 | the Zotero collections "TOPICS (auto)" and "MODEL COMPONENTS (auto)" | `ZOTERO_API_KEY` with write access |

Steps 2-3e stop early if the LLM does not answer. Summaries by another model word things differently, so the library
keeps one model, Qwen3.8: from the workstation's vLLM (`llms.qwen`) or through OpenRouter (`llms.qwen_or`).

## Leaving out PDFs

`data/curated/ignore.txt` lists PDFs every step skips, one attachment key per line, with a comment after `#`:

```
ABCD2345  # only the book's reference list
```

A paper already in the app leaves it with step 4 and the next bundle (`lw run --only 4`). What the steps wrote for it
stays in `data/work/`, so removing the line brings it back without new LLM calls.

## Moving data

`lw pull` and `lw push` (`sync.py`) exchange with a checkout on another machine, named under `remotes` in the config,
over SSH and rsync (on a Mac Homebrew's rsync): the hand-kept lists (`data/curated/`), the working state (`data/work/`,
~260 MB) and the bundle. Per file the newer copy wins and nothing is deleted; a bundle goes only if it is newer than the
receiver's. PDFs and converted documents (`data/local/`) stay where they are. There is no lock: do not run the same
papers on two machines at once.

Bundles (`bundles.py`) live in `data/bundles/<UTC time>/` behind the link `data/bundle`, which moves only once a bundle
is complete; the newest `bundles.keep` stay. After
removing a duplicate in Zotero, `lw run --only 0 4` is enough for a new one.

## On the workstation

`scripts/start_vllm_qwen.sh` serves Qwen for steps 2-3e and the app (GPU and port from `vllm` in the config);
`scripts/start_docling.sh` with `scripts/start_vllm.sh` serve step 1's VLM pipeline. The two vLLM servers cannot share a
GPU. vLLM runs from its own environment, `vllm_server/`.

## Tests

```bash
uv run --with pytest pytest -q tests
```
