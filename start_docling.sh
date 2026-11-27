#!/bin/bash
# docling-serve with the VLM pipeline offloaded to the vLLM server from start_vllm.sh,
# as recommended by https://docling-project.github.io/docling/usage/gpu/.
# The default VLM preset is replaced by one that calls vLLM's OpenAI-compatible API,
# so docling-serve itself only renders pages and assembles documents.
#
# Parallelism must come from the local engine's worker pool, not UVICORN_WORKERS:
# with >1 uvicorn process each one keeps its own task store, so async task
# status polls land on the wrong process and 404.
VLM_CONCURRENCY=64  # pages in flight per document

VLM_PRESET=$(cat <<JSON
{"granite_docling_vllm": {
  "model_spec": {
    "name": "Granite-Docling-258M",
    "default_repo_id": "ibm-granite/granite-docling-258M",
    "prompt": "Convert this page to docling.",
    "response_format": "doctags",
    "stop_strings": ["</doctag>", "<|end_of_text|>"]
  },
  "engine_options": {
    "engine_type": "api",
    "url": "http://localhost:8000/v1/chat/completions",
    "params": {
      "model": "ibm-granite/granite-docling-258M",
      "max_tokens": 4096,
      "skip_special_tokens": false
    },
    "concurrency": $VLM_CONCURRENCY,
    "timeout": 300
  }
}}
JSON
)

DOCLING_SERVE_ENG_LOC_NUM_WORKERS=6 \
DOCLING_SERVE_ENABLE_REMOTE_SERVICES=true \
DOCLING_SERVE_CUSTOM_VLM_PRESETS="$VLM_PRESET" \
DOCLING_SERVE_DEFAULT_VLM_PRESET=granite_docling_vllm \
DOCLING_PERF_PAGE_BATCH_SIZE=$VLM_CONCURRENCY \
DOCLING_DEVICE=cuda \
    uv run docling-serve run
