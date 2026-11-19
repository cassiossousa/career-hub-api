# job-tracker-api

Private job-tracker API. FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL, deployed as a single container (Render) or via Docker Compose locally.

## Architecture

```
src/job_tracker_api/
  api/            HTTP layer: routes, schemas, auth dependency, error envelope, middleware
  domain/         Pure business rules — stdlib only, no framework/DB imports
  services/       Orchestration — depends on domain + repository protocols
  infrastructure/ Settings, SQLAlchemy engine/session, models, repositories
alembic/          Schema migrations (only place DDL lives)
scripts/          verify_all, audit_deep, backup/restore, arch checks
tests/            unit / contract / integration (Testcontainers PostgreSQL)
docs/adr/         Architecture decision records
```

Layer rules are enforced by `import-linter` contracts (`pyproject.toml`), a custom AST check (`scripts/check_architecture.py`), and strict mypy. See `AGENTS.md` for the full engineering constitution and `docs/adr/` for the rationale behind each big decision.

## Endpoints

| Method | Path                     | Auth     | Notes                                     |
|--------|--------------------------|----------|-------------------------------------------|
| GET    | `/api/health`            | public   | liveness probe                            |
| GET    | `/api/readyz`            | public   | deep readiness (503 if DB down)           |
| GET    | `/api/jobs`              | Bearer   | list/filter/sort/paginate job postings    |
| POST   | `/api/jobs`              | Bearer   | create a job posting (201)                |
| GET    | `/api/jobs/stats`        | Bearer   | aggregate counts for the dashboard        |
| GET    | `/api/jobs/{id}`         | Bearer   | fetch one job                             |
| PATCH  | `/api/jobs/{id}`         | Bearer   | partial update                            |
| GET    | `/api/applications`      | Bearer   | list applications                         |
| POST   | `/api/applications`      | Bearer   | track an application (201, one per job)   |
| GET    | `/api/applications/{id}` | Bearer   | fetch one application                     |
| PATCH  | `/api/applications/{id}` | Bearer   | update status/notes                       |
| GET    | `/api/applications/{id}/resume` | Bearer | tailored resume document (JSON)     |
| PUT    | `/api/applications/{id}/resume` | Bearer | upsert resume; locked once submitted |
| GET    | `/api/resumes`           | Bearer   | list resume documents                     |
| POST   | `/api/resumes`           | Bearer   | create resume for an application (201)    |
| GET    | `/api/resumes/{id}`      | Bearer   | fetch one resume document                 |
| PUT    | `/api/resumes/{id}`      | Bearer   | replace document; locked once submitted   |
| GET    | `/api/portfolio`         | Bearer   | per-locale portfolio documents + filters  |
| PUT    | `/api/portfolio`         | Bearer   | upsert one locale's document (`{locale, ...}`) |
| GET    | `/api/jobs/{id}/match`   | Bearer   | runtime match score vs resume/portfolio   |
| GET    | `/api/applications/{id}/match` | Bearer | match score for that application's job |
| POST   | `/api/match`             | Bearer   | inline `{job, resume}` match score        |

Match scores are always computed at request time by a deterministic matcher
(`keyword`, `tfidf`, or `hybrid` — default `hybrid`) against the application's
tailored resume when present, else the portfolio documents — and are NEVER
stored (ADR 0015). `GET` match endpoints accept `algorithm`, `locale`, and
(for jobs) `applicationId` query params; responses include the score plus a
full breakdown (`components`, `matchedTerms`, `missingTerms`,
`requirements[]`).

All `/api/*` endpoints except health/readyz require `Authorization: Bearer $API_KEY` (constant-time compare). Errors use the envelope `{"error": {"code", "message", "details"}}`. Request/response JSON is camelCase; datetimes serialize as UTC `Z`.

The Radar stores and ranks opportunities — it never submits applications for you. Job dedup is enforced on `url` or `(source, externalId)`; a job can have at most one application. Each application can carry one tailored resume document (structured JSON in a single `locale` — summary, basics, experience, education, skills, projects, certifications, languages); it stays editable while the application is `saved` and freezes with a `submittedAt` stamp once you move it forward, so you can always check exactly what you sent. The portfolio holds one document per locale plus shared job-match `filters`; `PUT /api/portfolio` takes `{locale, ...content, filters?}` and merges just that locale. Import a portfolio document with `uv run python scripts/import_portfolio.py portfolio.json` (see `API_URL`/`API_KEY` env vars).

## Local development

Prereqs: Python 3.12, [uv](https://docs.astral.sh/uv/), Docker (for integration tests and the full audit).

```bash
uv sync --locked          # create .venv from uv.lock
cp .env.example .env      # set API_KEY and DATABASE_URL
uv run uvicorn job_tracker_api.main:app --reload
```

With Docker Compose (api + postgres):

```bash
docker compose up --build
```

Migrations run explicitly — never at app startup:

```bash
uv run alembic upgrade head
```

## Verification gates

```bash
uv run python scripts/verify_all.py        # 18-step gate: lint, types, arch, dead code, deptry, semgrep (via uvx), black,
                                           # migration lint, single-migration gate, tests+coverage, security scans, openapi snapshot
uv run python scripts/audit_deep.py        # compose smoke + API round-trip + deploy config + alembic drift + restore drill
uv run python scripts/fuzz_api.py          # bounded schemathesis fuzzing (needs Docker)
uv run python scripts/check_mutation_diff.py  # mutmut on changed files (WSL/Linux/CI)

Manual resilience tools (runbook: docs/runbooks/incident-response.md):
  uv run python scripts/chaos_db.py          # sever api<->db network, assert fail-fast + recovery
  uv run python scripts/pgbench_smoke.py     # pgbench saturation smoke (throwaway db)

Load smoke (nightly in CI, manual locally):
  docker compose --env-file .env.example up -d --build
  uv run locust -f tests/load/locustfile.py --host http://127.0.0.1:8000     --users 20 --spawn-rate 5 --run-time 90s --headless     --env LOCUST_API_KEY=$API_KEY
```

CI (`.github/workflows/ci.yml`) runs all of the above on every push/PR, plus zizmor on the workflows themselves. Pre-commit runs ruff; pre-push runs `verify_all.py`.

## Configuration

All settings come from env vars via `pydantic-settings` (`src/job_tracker_api/infrastructure/config.py`) — see `.env.example`. `API_KEY` is required in production; `ENVIRONMENT=production` enables HSTS and disables docs.

## Operations

- **Backup:** `uv run python scripts/backup_prod_db.py` (pg_dump, env-driven)
- **Restore:** `uv run python scripts/restore_prod_db.py`
- **Migrations on deploy:** Render `preDeployCommand` runs `alembic upgrade head` before the new version serves traffic.
