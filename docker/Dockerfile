# One CPU image for the UI server, the MCP server and the pipeline (docker-compose.yml). torch comes from the CPU
# index: the CUDA build in uv.lock is several GB and needs a GPU. The LLM runs elsewhere: the compose service
# `vllm` (profile gpu), a vLLM on the host, or OpenRouter; see config/docker.toml.

FROM node:24-bookworm-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.13-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.9.10 /uv /bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /app
# libgl/libglib: docling's image handling (opencv)
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock ./
# The locked dependencies without torch and its CUDA packages, then torch of the same version for the CPU.
# --no-deps: the export is complete and pinned; resolving again would pull PyTorch's CUDA build from PyPI.
RUN uv export --frozen --no-dev --no-emit-project --no-hashes -o /tmp/locked.txt \
 && grep -vE '^(torch|torchvision|triton|nvidia-[a-z0-9-]+|cuda-[a-z0-9-]+)==' /tmp/locked.txt > /tmp/cpu.txt \
 && TORCH=$(grep -oE '^torch==[0-9.]+' /tmp/locked.txt | cut -d= -f3) \
 && VISION=$(grep -oE '^torchvision==[0-9.]+' /tmp/locked.txt | cut -d= -f3) \
 && uv venv /opt/venv \
 && uv pip install --no-cache --no-deps -r /tmp/cpu.txt \
 && uv pip install --no-cache --no-deps --index-url https://download.pytorch.org/whl/cpu "torch==$TORCH" "torchvision==$VISION"
COPY *.py tree_editor.html topic_tree.md components.md ./
COPY config/default.toml config/docker.toml config/vps.toml config/workstation.toml ./config/
COPY --from=web /web/dist ./web/dist
# numba (UMAP) caches compiled code next to its sources unless told otherwise; the container user cannot write there
ENV ZC_CONFIG=docker HF_HOME=/hf NUMBA_CACHE_DIR=/tmp/numba
EXPOSE 8050 8060
CMD ["python", "step_5_cluster_ui.py"]
