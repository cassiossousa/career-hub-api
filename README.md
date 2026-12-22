---
title: career-hub-api
repo: https://github.com/cassiossousa/career-hub-api
featured: true
category: backend
technologies:
  - Python
  - FastAPI
  - SQLAlchemy
  - PostgreSQL
  - Alembic
  - Docker
  - pytest
summary:
  - "Private job-tracker API: FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL backend"
  - "Job postings, application pipeline, tailored resumes and cover letters, skills catalog, ingestion pipeline"
  - "Deterministic match scoring and salary benchmarks; public portfolio endpoints"
highlights:
  - Layered architecture via import-linter contracts and AST gates
  - Alembic migrations with advisory locks and readiness drift checks
  - 90% branch coverage across unit, contract, and integration suites
  - Public GitHub projects API powering the portfolio site
---

[English](README.md) | [Português (pt-BR)](README.pt-BR.md)

# career-hub-api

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
.agents/context/         Agent context + architecture decision records
```

Layer rules are enforced by `import-linter` contracts (`pyproject.toml`), a custom AST check (`scripts/check_architecture.py`), and strict mypy. See `AGENTS.md` for the full engineering constitution and `.agents/context/` for the rationale behind each big decision.

## Endpoints

| Method | Path                     | Auth     | Notes                                     |
|--------|--------------------------|----------|-------------------------------------------|
| GET    | `/api/health`            | public   | liveness probe                            |
| GET    | `/api/readyz`            | public   | deep readiness (503 if DB down)           |
| GET    | `/api/jobs`              | Bearer   | list/filter/sort/paginate job postings    |
| POST   | `/api/jobs`              | Bearer   | create a job posting (201)                |
| GET    | `/api/jobs/stats`        | Bearer   | aggregate counts for the dashboard        |
| GET    | `/api/jobs/{id}`         | Bearer   | fetch one job                             |
| PATCH  | `/api/jobs/{id}`         | Bearer   | partial update (incl. `tags`)            |
| GET    | `/api/filter-presets`    | Bearer   | list saved filter presets (paginated)    |
| POST   | `/api/filter-presets`    | Bearer   | save a named filter preset (201)         |
| GET    | `/api/filter-presets/{id}` | Bearer | fetch one preset                       |
| PATCH  | `/api/filter-presets/{id}` | Bearer | update name/scope/payload              |
| DELETE | `/api/filter-presets/{id}` | Bearer | delete a preset (204)                  |
| GET    | `/api/applications`      | Bearer   | list applications (`status`, `jobId`, `tag`, `followUp` filters) |
| POST   | `/api/applications`      | Bearer   | track an application (201, one per job)   |
| GET    | `/api/applications/{id}` | Bearer   | fetch one application                     |
| PATCH  | `/api/applications/{id}` | Bearer   | update status/notes/followUpAt/tags       |
| GET    | `/api/applications/{id}/events` | Bearer | timeline audit log (newest first)  |
| GET    | `/api/applications/{id}/interviews` | Bearer | scheduled interview rounds   |
| POST   | `/api/applications/{id}/interviews` | Bearer | schedule an interview round (201) |
| GET    | `/api/interviews/{id}`         | Bearer   | fetch one interview                   |
| PATCH  | `/api/interviews/{id}`         | Bearer   | reschedule/update outcome             |
| DELETE | `/api/interviews/{id}`         | Bearer   | delete an interview (204)             |
| GET    | `/api/calendar.ics`            | Bearer   | iCalendar feed: interviews + follow-ups |
| GET    | `/api/contacts`                | Bearer   | list contact directory (paginated)      |
| POST   | `/api/contacts`                | Bearer   | create a contact (201)                  |
| GET    | `/api/contacts/{id}`           | Bearer   | fetch one contact                       |
| PATCH  | `/api/contacts/{id}`           | Bearer   | partial update                          |
| DELETE | `/api/contacts/{id}`           | Bearer   | delete a contact (204)                  |
| GET    | `/api/applications/{id}/contacts` | Bearer | contacts linked to an application    |
| POST   | `/api/applications/{id}/contacts/{contactId}` | Bearer | link a contact (`?primary=true`) (201) |
| DELETE | `/api/applications/{id}/contacts/{contactId}` | Bearer | unlink a contact (204)              |
| GET    | `/api/applications/{id}/offers` | Bearer   | offers recorded for an application   |
| POST   | `/api/applications/{id}/offers` | Bearer   | record an offer (201)                |
| GET    | `/api/offers`               | Bearer   | all offers (`status` filter)         |
| GET    | `/api/offers/{id}`          | Bearer   | fetch one offer                      |
| PATCH  | `/api/offers/{id}`          | Bearer   | update status/compensation           |
| DELETE | `/api/offers/{id}`          | Bearer   | delete an offer (204)                |
| GET    | `/api/applications/{id}/cover-letter` | Bearer | cover letter (404 if none)   |
| PUT    | `/api/applications/{id}/cover-letter` | Bearer | upsert cover letter (plain text) |
| DELETE | `/api/applications/{id}/cover-letter` | Bearer | delete cover letter (204)      |
| GET    | `/api/applications/{id}/resume` | Bearer | tailored resume document (JSON)     |
| PUT    | `/api/applications/{id}/resume` | Bearer | upsert resume; locked once submitted |
| GET    | `/api/resumes`           | Bearer   | list resume documents                     |
| POST   | `/api/resumes`           | Bearer   | create resume for an application (201)    |
| GET    | `/api/resumes/{id}`      | Bearer   | fetch one resume document                 |
| PUT    | `/api/resumes/{id}`      | Bearer   | replace document; locked once submitted   |
| GET    | `/api/portfolio`         | Bearer   | per-locale portfolio documents + filters  |
| PUT    | `/api/portfolio`         | Bearer   | upsert one locale's document (`{locale, ...}`) |
| GET    | `/api/skills`            | Bearer   | list technical-skill catalog (`group` filter) |
| POST   | `/api/skills`            | Bearer   | catalog a skill -> group (201)             |
| GET    | `/api/skills/{id}`       | Bearer   | fetch one skill                            |
| PATCH  | `/api/skills/{id}`       | Bearer   | update name/group                          |
| DELETE | `/api/skills/{id}`       | Bearer   | delete a skill (204)                       |
| GET    | `/api/applications/{id}/resume/skills` | Bearer | derived grouped skills + evidence |
| GET    | `/api/export/applications` | Bearer | export pipeline as CSV/JSON (`format`, app filters, 10k cap) |
| GET    | `/api/jobs/{id}/match`   | Bearer   | runtime match score vs resume/portfolio   |
| GET    | `/api/applications/{id}/match` | Bearer | match score for that application's job |
| POST   | `/api/match`             | Bearer   | inline `{job, resume}` match score        |
| POST   | `/api/ingestion/runs`    | Bearer   | trigger scraper runs (`source` optional = all ingestible) |
| GET    | `/api/ingestion/runs`    | Bearer   | list ingestion runs, newest first          |
| GET    | `/api/ingestion/runs/{id}` | Bearer | fetch one ingestion run                   |
| POST   | `/api/ingestion/reevaluate` | Bearer | recompute `filterResult` vs portfolio filters |

Match scores are always computed at request time by a deterministic matcher
(`keyword`, `tfidf`, or `hybrid` — default `hybrid`) against the application's
tailored resume when present, else the portfolio documents — and are NEVER
stored (ADR 0015). `GET` match endpoints accept `algorithm`, `locale`, and
(for jobs) `applicationId` query params; responses include the score plus a
full breakdown (`components`, `matchedTerms`, `missingTerms`,
`requirements[]`).

All `/api/*` endpoints except health/readyz require `Authorization: Bearer $API_KEY` (constant-time compare). Errors use the envelope `{"error": {"code", "message", "details"}}`. Request/response JSON is camelCase; datetimes serialize as UTC `Z`.

Ingestion scrapes job boards into `jobs` through a shared `IngestionService`: `POST /api/ingestion/runs` triggers one source or all ingestible sources on demand; `python -m job_tracker_api.ingestion_worker [--interval SECONDS]` runs the same service on a schedule (compose profile `ingestion`; production scheduling is a GitHub Actions cron in `.github/workflows/ingestion.yml` that calls `POST /api/ingestion/runs` every 6h). Every run is audited in `ingestion_runs`; dedup/upsert matches on `url` or `(source, externalId)`; ingested jobs get `filterResult` stamped against portfolio filters. Only deterministic public feeds are implemented for real (RemoteOK + WeWorkRemotely under `remote`); sources without a stable feed record honest `failed` runs (ADR 0024).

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

### Local apply-fill loop (Almost Apply)

To exercise the browser-extension fill flow locally, seed a demo run and
start the apply worker:

```bash
docker compose --profile apply up -d apply-worker   # drains queued runs
API_KEY=... python scripts/seed_dev.py              # seeds job+run, parks it at awaiting_fill
```

`scripts/seed_dev.py` creates a portfolio doc, non-PII profile facts, one
Sólides job + application, and an apply run; pass a real vacancy URL as the
first argument to fill a real form. Point the extension's options page at
`API_URL` + `API_KEY`, then use the popup's **Start fill**.

## Verification gates

```bash
uv run python scripts/verify_all.py        # 18-step gate: lint, types, arch, dead code, deptry, semgrep (via uvx), black,
                                           # migration lint, single-migration gate, tests+coverage, security scans, openapi snapshot
uv run python scripts/audit_deep.py        # compose smoke + API round-trip + deploy config + alembic drift + restore drill
uv run python scripts/check_migration_roundtrip.py  # CI-only: upgrade -> downgrade base -> replay -> drift check (needs Docker)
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
