#!/bin/bash
# Serves the docling VLM (granite-docling) for docling-serve's VLM pipeline.
# One replica per GPU via data parallelism; flags follow the docling GPU guide
# (https://docling-project.github.io/docling/usage/gpu/).
# FlashInfer's sampler is JIT-compiled with the system nvcc, which is too old for
# its flags; vLLM's built-in sampler needs no compilation.
cd "$(dirname "$0")/vllm_server" && \
VLLM_USE_FLASHINFER_SAMPLER=0 \
    uv run vllm serve ibm-granite/granite-docling-258M \
        --host 127.0.0.1 --port 8000 \
        --data-parallel-size 3 \
        --max-num-seqs 512 \
        --max-num-batched-tokens 8192 \
        --enable-chunked-prefill \
        --gpu-memory-utilization 0.8
