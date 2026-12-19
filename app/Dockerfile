# The app: the UI server (gunicorn) with the MCP server in the same process, on the CPU (torch's CPU build, from app/uv.lock). Built from the
# repository's root, as it needs core/ and config/:  docker compose -f app/compose.yml build
FROM node:24-bookworm-slim AS web
WORKDIR /web
COPY app/web/package.json app/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY app/web/ ./
RUN npm run build

FROM python:3.13-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.9.10 /uv /bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /src
COPY core/ core/
COPY app/pyproject.toml app/uv.lock app/
# The dependencies first, so a code change does not reinstall them
RUN cd app && uv sync --frozen --no-dev --no-install-project --no-cache
COPY app/src/ app/src/
RUN cd app && uv sync --frozen --no-dev --no-cache
COPY config/default.yaml config/vps.yaml config/
COPY --from=web /web/dist app/web/dist
# curated/, data/ and config/ are mounted from the host's checkout (compose.yml); the config's paths are relative to /src
ENV LIBWALK_ROOT=/src ZC_CONFIG=vps HF_HOME=/hf
# A new volume mounted here takes over this mode, so the containers can write to it as any user (compose.yml: HOST_UID)
RUN mkdir -m 1777 /hf
EXPOSE 8050 8060
CMD ["libwalk-server"]
