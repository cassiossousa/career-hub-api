# ADR 0007: API contract, auth, and request-handling decisions

Status: Accepted
Date: 2025-01-01

## Context

The API surface is private job-tracker data (not a public guestbook). We need
a strict, documented contract with interim abuse protection while real user
auth is future work.

## Decision

- **Auth:** `Authorization: Bearer <API_KEY>` via `HTTPBearer(auto_error=False)`
  + `secrets.compare_digest`. `/api/health` is the only public route.
  `API_KEY` is a required `SecretStr` >= 32 chars — fail closed.
- **Caveat:** a browser-embedded API key is extractable; this is interim
  anti-abuse, not confidentiality. Real user auth is planned future work.
- **Body limit:** pure-ASGI middleware buffers request bodies and returns 413
  above **256 KiB**. Raised from the original 16 KiB messages-era cap: job
  descriptions (20k chars) and portfolio JSONB documents legitimately exceed
  16 KiB; the cap remains a sanity bound on this authenticated private API.
- **Validation:** Pydantic `extra="forbid"`, camelCase aliases, strict
  scalar types; domain enums/ISO datetimes are coerced at the boundary via
  `BeforeValidator` (`str_enum`, `iso_datetime`, `iso_date` in
  `api/schemas/common.py`). Malformed JSON -> 400; schema errors -> 422; all
  errors use `{"error":{"code","message","details"}}` without echoing
  raw input.
- **`createdAt`:** camelCase UTC ISO-8601 with `Z` via `serialization_alias`
  (response-only; Python side stays snake_case).
- **Dependencies:** `Annotated[X, Depends(...)]` style — satisfies bugbear
  B008 without any lint exception.
- **Sync routes:** handlers are `def` (not `async def`) so SQLAlchemy work
  runs in Starlette's threadpool; no async DB driver needed.
- **Security headers** on every response: `nosniff`, `DENY` frame,
  `no-referrer`, restrictive `Permissions-Policy`, `Cache-Control: no-store`,
  HSTS only in production.
- **CORS:** exact origins from `CORS_ALLOWED_ORIGINS` only; never `*`;
  disabled when unset.
- **Docs:** `/docs`, `/redoc`, `/openapi.json` enabled outside production;
  disabled in production unless `ENABLE_DOCS=true`.
- **OpenAPI fidelity:** the app runs with `separate_input_output_schemas=False`
  so request and response share one validation-mode schema per model.
  `ApiModel`'s wildcard `field_serializer` returns `object`, which pydantic
  would otherwise use as the serialization JSON schema for every field —
  degrading all response properties to `{}` in `openapi.json` and making the
  spec unusable for client codegen. Do not re-enable separate schemas without
  first removing the serializer's return-type poisoning (see
  `tests/contract/test_openapi.py::test_openapi_properties_are_typed`).
- **No rate limiting yet** — documented as future work (Redis/Postgres
  backed) if abuse appears.

## Rationale and prior art

- Bearer tokens + `compare_digest`: RFC 6750 / RFC 9110 semantics; constant-
  time comparison avoids timing oracles (Python `secrets` docs).
- 256 KiB cap: OWASP API Security Top 10 (API4: Unrestricted Resource
  Consumption) — bound request size before parsing; sized to fit the largest
  schema-valid payloads (portfolio document, job with requirements).
- `Annotated` Depends: FastAPI's recommended modern style; avoids B008 false
  positives while keeping bugbear fully enabled.
- Sync handlers + threadpool: Starlette docs' guidance for sync
  ORM/database work; avoids async-SQLAlchemy complexity for no benefit at
  this scale.

## Consequences

- The contract is frozen by contract tests (`tests/contract`) and OpenAPI
  assertions; breaking changes require an ADR amendment.

## Amendment 2025-06 (job-tracker domain)

The messages surface was removed entirely. The contract now covers
`/api/jobs` (+`/stats`), `/api/applications`, and the singleton
`/api/portfolio`. Pagination is bounded (`limit` 1-200, `offset` 0-1_000_000)
and all list endpoints return `{items, total}` envelopes. See ADR 0010 for
the domain model. `/api/messages` must not be reintroduced.
