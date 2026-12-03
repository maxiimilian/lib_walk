#!/bin/bash
# Serves Qwen3.8-27B for step 2 (term extraction and vocabulary canonicalization)
# and step 3 (summaries; the context length fits its MAX_PAPER_TOKENS).
# Runs in the same environment as start_vllm.sh, but not at the same time: both
# reserve most of every GPU's memory. Stop the docling vLLM server once step 1 is done.
#
# The FP8 checkpoint (~29 GB) fits one replica per A6000, so data parallelism runs
# one copy per GPU. Ampere has no FP8 tensor cores; vLLM runs it as FP8 weights with
# 16-bit compute. Its linear-attention layers need a fixed state block per sequence,
# which caps --max-num-seqs (the default 256 does not fit next to the KV cache).
# FlashInfer's sampler is JIT-compiled with the system nvcc, which is too old for
# its flags; vLLM's built-in sampler needs no compilation.
#
# Extra arguments override the flags below, e.g. to use only GPU 2:
#   CUDA_VISIBLE_DEVICES=2 ./start_vllm_qwen.sh --data-parallel-size 1
cd "$(dirname "$0")/vllm_server" && \
VLLM_USE_FLASHINFER_SAMPLER=0 \
    uv run vllm serve Qwen/Qwen3.8-27B-FP8 \
        --served-model-name qwen3.8-27b \
        --host 127.0.0.1 --port 8001 \
        --data-parallel-size 3 \
        --language-model-only \
        --max-model-len 32768 \
        --max-num-seqs 128 \
        --default-chat-template-kwargs '{"enable_thinking": false}' \
        --gpu-memory-utilization 0.85 \
        "$@"
