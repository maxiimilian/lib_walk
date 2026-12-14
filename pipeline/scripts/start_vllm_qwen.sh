#!/bin/bash
# Serves the LLM for steps 2-3d and the cluster names: Qwen3.8-27B by default, settings in [vllm] of the config.
# Runs in the vllm_server environment, and not next to start_vllm.sh: both reserve most of each GPU's memory.
#
# The FP8 checkpoint (~29 GB) fits one replica per A6000, so data parallelism runs one copy per GPU. Ampere has
# no FP8 tensor cores; vLLM runs it as FP8 weights with 16-bit compute. Its linear-attention layers need a fixed
# state block per sequence, which caps max_num_seqs (the default 256 does not fit next to the KV cache).
# FlashInfer's sampler is JIT-compiled with the system nvcc, which is too old for its flags; vLLM's built-in
# sampler needs no compilation. Tool calls (the app's assistant) come in Qwen3.8's XML format, which the qwen3_coder
# parser reads. Extra arguments go to `vllm serve`. An explicit CUDA_VISIBLE_DEVICES wins
# over vllm.gpus.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"  # pipeline/
eval "$(uv run --quiet --project "$ROOT" python -m libwalk_core.config shell vllm)" || exit 1
cd "$ROOT/vllm_server" && \
CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES-$VLLM_GPUS}" \
VLLM_USE_FLASHINFER_SAMPLER=0 \
    uv run vllm serve "$VLLM_MODEL" \
        --served-model-name "$VLLM_SERVED_NAME" \
        --host "$VLLM_HOST" --port "$VLLM_PORT" \
        --data-parallel-size "$VLLM_DATA_PARALLEL" \
        --language-model-only \
        --max-model-len "$VLLM_MAX_MODEL_LEN" \
        --max-num-seqs "$VLLM_MAX_NUM_SEQS" \
        --default-chat-template-kwargs '{"enable_thinking": false}' \
        --enable-auto-tool-choice --tool-call-parser qwen3_coder \
        --gpu-memory-utilization "$VLLM_GPU_MEMORY_UTILIZATION" \
        "$@"
