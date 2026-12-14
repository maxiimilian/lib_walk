#!/bin/bash
# Serves the docling VLM (granite-docling) for docling-serve's VLM pipeline (step 1, docling.mode = "server").
# One replica per GPU via data parallelism; flags follow the docling GPU guide
# (https://docling-project.github.io/docling/usage/gpu/). Settings: [docling_serve] vlm_* in the config.
# FlashInfer's sampler is JIT-compiled with the system nvcc, which is too old for its flags; vLLM's built-in
# sampler needs no compilation.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"  # pipeline/
eval "$(uv run --quiet --project "$ROOT" python -m libwalk_core.config shell docling_serve)" || exit 1
cd "$ROOT/vllm_server" && \
CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES-$DOCLING_SERVE_VLM_GPUS}" \
VLLM_USE_FLASHINFER_SAMPLER=0 \
    uv run vllm serve ibm-granite/granite-docling-258M \
        --host 127.0.0.1 --port "$DOCLING_SERVE_VLM_PORT" \
        --data-parallel-size "$DOCLING_SERVE_VLM_DATA_PARALLEL" \
        --max-num-seqs 512 \
        --max-num-batched-tokens 8192 \
        --enable-chunked-prefill \
        --gpu-memory-utilization 0.8 \
        "$@"
