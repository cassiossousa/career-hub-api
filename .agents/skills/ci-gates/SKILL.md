---
name: ci-gates
description: Complete CI-equivalent verification for career-hub-api — run every gate CI runs, in order, before claiming any API, service, domain, or migration change is done.
---

# CI Gates — career-hub-api

CI (`.github/workflows/ci.yml`) runs these jobs on every push/PR. Run the local
equivalents before finishing; `verify_all.py` is the backbone but does NOT cover
mutation testing, deep Docker audit, migration round-trip, or API fuzzing.

Pre-push runs the narrower `scripts/verify_pre_push.py` (static/type/migration/
openapi/lock checks plus unit+contract tests). It does not replace the ordered
checklist below — `verify_all.py` is still mandatory before claiming done.

## Guardrail effectiveness log

`docs/guardrail-effectiveness.md` tracks what each gate actually caught.
When one of these gates catches a real defect, update/add its row in the
same PR and bump `last-reviewed`. Before proposing any new tool or gate,
check ADR 0009 + ADR 0025 — covered and N/A items are already dispositioned.

## Ordered checklist

1. **Format first** (verify_all step 2 will fail otherwise):
   `uv run black <changed files>` and `uv run ruff check <changed files>`.
   Black is the formatter — never `ruff format`.

2. **Targeted tests while iterating** (fast feedback):
   `uv run pytest tests/unit/domain/test_<module>.py tests/unit/services/test_<module>.py tests/contract/test_<module>_api.py -x -q`
   Integration tests need Docker (Testcontainers):
   `uv run pytest tests/integration/test_<module>.py -m integration -x -q`

3. **Full deterministic gate** (19 steps: ruff, black, strict mypy, import-linter,
   AST architecture, case check, migration lint, single-migration gate,
   single-use gate, vulture, deptry, semgrep, all tests with ≥90% branch
   coverage, bandit, pip-audit, clone detection, module-length cap,
   `openapi.json` snapshot, `uv lock --check`):
   `uv run python scripts/verify_all.py`

4. **Mutation testing** — required when `src/` changed (CI runs it; mutmut is
   POSIX-only so it self-skips on native Windows — still run it, exit 0 is fine):
   `uv run python scripts/check_mutation_diff.py`

5. **Deep Docker audit** — required when runtime behavior, config, Dockerfile,
   compose, or deploy files changed. Rebuilds the stack, health-checks, runs an
   authenticated round-trip, validates deploy config, checks Alembic drift
   (ORM ↔ migration), and does a backup→wipe→restore drill:
   `uv run python scripts/audit_deep.py`
   Set `AUDIT_DEEP_KEEP_UP=1` to leave the stack running afterwards. Note: it
   overrides `API_KEY` with a smoke key — recreate the api container with
   `docker compose up -d` afterwards if you need the real `.env` key locally.

6. **API fuzzing** — CI's `api-fuzz` job runs Schemathesis (`--checks all`,
   60 examples/op) against ephemeral Postgres + live uvicorn:
   `uv run python scripts/fuzz_api.py`
   Or against the running compose stack:
   `API_KEY=<key> uv run python scripts/fuzz_api.py --base-url http://127.0.0.1:8000`
   New endpoints MUST NOT introduce ST101 (5xx), ST201 (schema-violating request
   accepted), or ST105 (undocumented content-type). Common traps:
   - Query params typed `datetime` accept unix timestamps like `?to=0.5` — gate
     strings with a `BeforeValidator` requiring ISO-8601.
   - Routes returning `Response` directly document only `application/json` —
     declare every emitted media type in `responses={200: {"content": ...}}`.
   - Blank optional filters must normalize to "unset", never crash (e.g. an
     empty `clean_tags` result indexed with `[0]`).

7. **OpenAPI snapshot** — after ANY route/schema change run
   `uv run python scripts/export_openapi.py` and commit `openapi.json`
   (verify_all step 17 fails on drift).

## Migration additions

- Exactly ONE unmerged `alembic/versions/*.py` may exist vs `origin/main`
  (`check_single_migration.py` enforces it).
- ORM models must mirror the migration for the `alembic check` drift gate inside
  `audit_deep.py` — including `server_default` for JSONB/`'{}'` columns.
- Every migration needs a working `downgrade()`; CI's `migration-roundtrip` job
  runs `uv run python scripts/check_migration_roundtrip.py` (Docker required).

## Coverage

`verify_all.py` enforces ≥90% branch coverage across unit + contract +
integration in one pytest run. New domain logic needs unit tests; new routes
need contract tests (auth, 422 bounds, error envelope, OpenAPI); persistence
needs integration tests against real Postgres.
