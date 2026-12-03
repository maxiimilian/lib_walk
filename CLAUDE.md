# zotero_cluster

Clusters a Zotero library of ~1150 papers (atmospheric turbulence, boundary-layer meteorology,
optical propagation, weather/climate ML, plus some textbooks) by research facet: what a paper
studies (goal), how (method), on what data and regime (data_and_regime), and what it found
(findings). Each paper gets an LLM-written summary per facet; clustering runs on embeddings of
those summaries only, one facet at a time, tuned by hand in an interactive UI.

## Pipeline

Each step is a standalone script with its settings as constants at the top. Steps skip work whose
output already exists, so they can be stopped and rerun.

| Step | Script | Input → output | Needs |
|---|---|---|---|
| 1 | `step_1_pdf_to_md.py` | `data/1_lib/*.zip` (Zotero WebDAV storage) → `data/2_lib_json/<key>.json` (DoclingDocument) | `start_vllm.sh` + `start_docling.sh` |
| 2 | `step_2_build_vocab.py` | docling JSON → `data/3_vocab/` (`raw_terms_cache.json`, `canonical_cache.json`, `vocabulary.json`) | `start_vllm_qwen.sh` |
| 3 | `step_3_summarize.py [--limit N]` | docling JSON + vocabulary → `data/4_summaries/<key>.json` (4 facet texts + canonical `terms`) | `start_vllm_qwen.sh` |
| 4 | `step_4_embed.py` | summaries → `data/5_embeddings/<facet>.npz` (bge-m3, UMAP 15-D and 2-D) + `papers.json` | GPU optional |
| 5 | `step_5_cluster_ui.py` | embeddings → Dash UI on :8050, saves `data/6_clusters/<facet>.json` | — |

- Step 1: granite-docling VLM pipeline. docling-serve renders pages, a vLLM server runs the VLM.
- Step 2: Qwen extracts up to 15 terms per facet per paper. Terms are pre-clustered with bge-m3 and
  Qwen canonicalizes each group into vocabulary entries (canonical, aliases, definition). Entries
  need at least 2 papers.
- Step 3: each prompt carries only the vocabulary entries for that paper's own step 2 terms. The
  full vocabulary is ~160k tokens. Papers are cut to 24k tokens, keeping the start and the end.
- Step 5: hierarchical clustering in the 15-D UMAP space with a log-scaled distance-threshold
  slider; plotted on the 2-D UMAP.

Paper keys are Zotero attachment keys (the zip names). There is no Zotero metadata. Titles are
guessed from the first long section header in the docling JSON.

## Running

```bash
./start_vllm_qwen.sh                                              # Qwen on all 3 GPUs, port 8001
CUDA_VISIBLE_DEVICES=2 ./start_vllm_qwen.sh --data-parallel-size 1 # Qwen on one GPU
uv run python step_3_summarize.py --limit 20
uv run python step_4_embed.py
uv run python step_5_cluster_ui.py                                # ssh -L 8050:localhost:8050 <host>
```

The granite-docling server (`start_vllm.sh`, port 8000) and the Qwen server both claim most of
each GPU's memory, so they cannot run at the same time.

## Environment

- Workstation: 3x RTX A6000 (48 GB, Ampere), NVIDIA driver 550 (CUDA ≤ 12.4). **Shared with other
  users.** Check `nvidia-smi` before starting GPU work, use free GPUs only, never touch other
  users' processes.
- Two uv projects:
  - Root: Python 3.14, docling, torch from the cu126 index.
  - `vllm_server/`: Python 3.13, vLLM 0.32 cu129 wheel, torch/torchaudio/torchcodec from the
    cu129 index. PyPI builds of those need CUDA 13.
- Models: `ibm-granite/granite-docling-258M` (step 1), `Qwen/Qwen3.8-27B-FP8` served as
  `qwen3.8-27b` (steps 2 and 3), `BAAI/bge-m3` (steps 2 and 4).

## Gotchas

- vLLM needs `VLLM_USE_FLASHINFER_SAMPLER=0`: the FlashInfer JIT fails with the system nvcc 12.4.
- Qwen3.8 has hybrid linear-attention layers whose state caps `--max-num-seqs`. 128 works; the
  default 256 fails at startup.
- Qwen thinking must be off (`enable_thinking: false`), or the answer comes back empty.
- vLLM enforces the JSON schema but does not show it to the model. Field instructions must be in
  the prompt (step 3 builds them from the pydantic field descriptions).
- docling-serve: scale with `DOCLING_SERVE_ENG_LOC_NUM_WORKERS`, never `UVICORN_WORKERS`. Several
  uvicorn processes break async task polling (404s).
- docling VLM output needs `skip_special_tokens: false` (DocTags), and the client must request
  `vlm_pipeline_preset="default"` to pick up the custom vLLM preset.
- `pkill -f "vllm serve"` also matches the shell running it. Use `pkill -f "[v]llm serve"`.
- Throughput: step 3 is bound by long prompts; on 3 GPUs it takes ~4.5 h for the library. Step 2
  extraction takes ~18 min.

## Known issues

- 11 PDFs fail inside docling every time (listed in the step 1 logs).
- Step 2 synonym groups often merge broader, narrower or sibling concepts (e.g. stable and unstable
  stratification, ERA-15 into ERA5). Step 3 tells the model to always use canonical names, which
  writes those merges into the summaries. Normalizing is still wanted: bge-m3 scores bare acronyms
  only ~0.3 against their expansions, while distinct concepts score > 0.8 against each other.
- Step 2 only reads the first 12k characters of each paper.
