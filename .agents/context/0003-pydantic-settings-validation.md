# ADR 0003: Pydantic 2 models + pydantic-settings for config

Status: Accepted
Date: 2025-01-01

## Context

We need runtime-validated env config (DB URL, API key, CORS origins, docs
flag) and strict request/response contracts with a consistent error envelope.

## Decision

- **Pydantic 2** `BaseModel` for all API schemas (`extra="forbid"` on input,
  `serialization_alias` for the camelCase `createdAt` contract).
- **pydantic-settings** `BaseSettings` as the single env loader, confined to
  `infrastructure/config.py` — the only module allowed to read `os.environ`.
- Secrets are `SecretStr`; `API_KEY` is required and ≥ 32 chars, validated at
  startup (fail closed).
- `Settings()` uses empty-string defaults plus a `model_validator` presence
  check so strict mypy accepts construction while missing env still fails
  validation at runtime.

## Rationale and prior art

Pydantic is the validation backbone of the modern Python stack. Per
pydantic.dev, 24 of the 25 largest NASDAQ companies rely on Pydantic in
production, and its docs list **AWS** (gluon-ts), the **NSA** (WALKOFF),
**Uber** (Ludwig), **Microsoft**, and **Jupyter** among users. FastAPI itself
is built on Pydantic.

The strict-mypy + `pydantic.mypy` plugin combination is the officially
recommended way to type-check Pydantic models.

## Consequences

- Request validation errors are normalized into our error envelope by
  `api/errors.py`; raw `input` values are never echoed back.
- `createdAt` stays camelCase via `serialization_alias` (response-only),
  keeping Python attribute names snake_case.
