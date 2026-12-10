# syntax=docker/dockerfile:1

# Stage 1: build the React app into static files. Only the output is copied forward.
FROM node:24.22.3-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# Stage 2: the Python API, which also serves the built web app.
FROM python:3.12-slim AS runtime

COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" \
    EMBEDDING_CACHE_DIR=/opt/models CONTENT_DIR=/app/content WEB_DIR=/app/web

WORKDIR /app
# Dependencies first (cached layer), then the project itself. --frozen fails if uv.lock is stale.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
RUN uv sync --frozen --no-dev

# Download the embedding model at build time, so containers start without fetching it.
RUN python -c "from founding.core.knowledge.embedding import get_embedder; get_embedder()" \
    && chmod -R a+rX /opt/models
ENV HF_HUB_OFFLINE=1

COPY content/ /app/content/
COPY --from=web /web/dist/ /app/web/

RUN useradd --create-home app && mkdir -p /data/blobs && chown app /data/blobs
USER app
EXPOSE 8000
