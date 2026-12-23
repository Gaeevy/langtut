FROM python:3.13-slim AS base
FROM ghcr.io/astral-sh/uv:0.13.16 AS uv

FROM base AS builder
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
COPY .python-version pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-managed-python --no-cache

FROM base
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1
COPY --from=builder /app/.venv .venv
COPY app/ app/
COPY config/ config/
COPY scripts/migrate_auth.py scripts/
COPY settings.toml asgi.py serve.py ./
RUN mkdir -p /app/data
CMD ["python", "serve.py"]
