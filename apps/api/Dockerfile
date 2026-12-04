# syntax=docker/dockerfile:1.7
# Build from the repository root:  docker build -f apps/api/Dockerfile .
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    FASTEMBED_CACHE_PATH=/opt/models \
    HF_HUB_DISABLE_XET=1

RUN pip install --no-cache-dir "uv>=0.11,<0.12"
WORKDIR /app/apps/api

# Dependencies first, for layer caching.
COPY apps/api/pyproject.toml apps/api/uv.lock apps/api/README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project

COPY apps/api/shelfwise ./shelfwise
COPY apps/api/migrations ./migrations
COPY apps/api/alembic.ini ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

# Bake the embedding model into the image so the API needs no network at runtime.
RUN python -c "from shelfwise import embeddings; embeddings.warm_up()"

# Prompts, eval results (served on /metrics) and the data snapshot (used by the seed job).
COPY prompts /app/prompts
COPY evals /app/evals
COPY data /app/data

RUN useradd --system --uid 10001 shelfwise && chown -R shelfwise /opt/models
USER shelfwise

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=2)"
# No access log: it would write client IPs to stdout, and the data-handling statement says
# IPs are never stored. Searches are recorded in query_log instead, without IPs.
CMD ["uvicorn", "shelfwise.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-access-log"]
