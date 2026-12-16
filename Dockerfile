# syntax=docker/dockerfile:1
FROM python:3.15-slim AS deps

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never

COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.15-slim

# Pull Debian security fixes the slim base hasn't picked up yet
# (e.g. zlib1g CVE-2026-85091) so the Trivy image-scan gate stays green.
# APT_REFRESH busts the layer cache: `apt-get upgrade` resolves against the
# Debian archive at build time, so a cached RUN layer freezes package versions
# and lets newly-published fixes (e.g. openssl 3.5.10-1~deb13u1) go stale.
# CI passes the run id; local/compose builds keep the default.
ARG APT_REFRESH=0
RUN echo "apt refresh marker: ${APT_REFRESH}" \
    && apt-get update \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir --upgrade "setuptools>=78.1.1" \
    && groupadd --system app \
    && useradd --system --gid app --no-create-home app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

COPY --from=deps /app/.venv /app/.venv
COPY alembic ./alembic
COPY alembic.ini ./

USER app

EXPOSE 8000

# Migrations run at process start (infrastructure/migrations.py, advisory-
# locked `alembic upgrade head`) and via preDeployCommand/compose as well.
# See .agents/context/0008-deployment-operations.md
CMD ["sh", "-c", "uvicorn job_tracker_api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-1} --limit-max-requests ${UVICORN_MAX_REQUESTS:-1000} --limit-max-requests-jitter ${UVICORN_MAX_REQUESTS_JITTER:-100}"]
