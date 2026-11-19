# ADR 0001: FastAPI + Uvicorn as the HTTP runtime

Status: Accepted
Date: 2025-01-01

## Context

The previous implementation was Flask + synchronous psycopg with schema
bootstrapped at startup. We needed typed request/response contracts, automatic
OpenAPI documentation, dependency injection, and an async-capable server while
keeping the codebase small and strictly typed.

## Decision

- **FastAPI** (on Starlette + Pydantic) as the web framework.
- **Uvicorn** (`uvicorn[standard]`) as the ASGI server, run directly — no
  Gunicorn in front. Uvicorn's `--workers` flag covers multi-process
  deployment inside the container.

## Rationale and prior art

FastAPI is the de-facto standard for typed Python APIs. Public production
usage documented on the official FastAPI site includes:

- **Microsoft** — "planning to use it for all of my team's ML services …
  integrated into the core Windows product and some Office products"
  (Kabir Khan, Microsoft).
- **Uber** — adopted FastAPI for Ludwig's REST prediction server.
- **Netflix** — built the open-source Dispatch incident-orchestration
  framework (Python + FastAPI + Vue.js + PostgreSQL).
- **Cisco** — "a key component in our API-first development strategy".

Uvicorn is the reference ASGI server maintained by the Encode/Starlette
community and is what FastAPI's own deployment docs recommend.

## Consequences

- Sync route handlers run in Starlette's threadpool, so synchronous
  SQLAlchemy sessions are safe without `async` database drivers (see ADR 0007).
- OpenAPI is generated from Pydantic models; docs are gated by environment
  (see ADR 0007).
- `main.py` builds the app at import time; `create_app(settings)` remains the
  testable factory.
