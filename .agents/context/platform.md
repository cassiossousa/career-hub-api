---
area: platform
paths: src/job_tracker_api/infrastructure/ src/job_tracker_api/api/ src/job_tracker_api/main.py alembic/ scripts/ schemathesis.toml schemathesis-baseline.json pyproject.toml
last-reviewed: b117ec7179a02cf9e903fedc1c16d983d6efee36
---

# Platform: config, persistence, gates, deploy

## What this is

The runtime shell every feature sits on: env config, Postgres engine/session, Alembic migrations, FastAPI app assembly, and the heavyweight verification gates. Product behavior lives in the area files; this file is about *how the backend is wired and kept honest*.

## Config (`infrastructure/config.py`)

- `Settings` (pydantic-settings) is the ONLY module allowed to read `os.environ`/`os.getenv`. `get_settings()` is `lru_cache`d; `get_database_url()` exists solely so Alembic runs without `API_KEY`.
- `API_KEY` is a required `SecretStr` ≥ 32 chars — fail closed. Bearer auth uses constant-time `compare_digest` (interim anti-abuse only, not confidentiality).
- Notable knobs: `INGESTION_LIVE_FETCH=false` makes ingestion fetchers record honest `failed` runs instead of live scraping (fuzz_api uses this); board/API-key source config (`INGESTION_GREENHOUSE_BOARDS`, `INGESTION_LEVER_COMPANIES`, `INGESTION_GOOGLE_JOBS_*` — the last is a SerpApi `SecretStr`) is read by `build_ingestion_service(session, settings)` so API and worker can never drift; match-aware ingestion knobs (`INGESTION_EMPREGOS_KEYWORDS`, `INGESTION_GOOGLE_JOBS_MATCH_QUERY`, `INGESTION_SOLIDES_PROFILE_CONTEXT`, `INGESTION_SOLIDES_SEARCH_QUERIES`) and opt-in `llm_requirement_extraction_enabled` feed the same builder (see automation.md); `DB_CONNECT_TIMEOUT_SECONDS` + `tcp_user_timeout` make a severed DB fail fast; `UVICORN_MAX_REQUESTS`(+jitter) recycles workers. GitHub feed knobs (ADR 0041): `GITHUB_USERNAME` (empty disables the feed), `GITHUB_TOKEN` (`SecretStr`, optional → unauthenticated rate limits), `GITHUB_PROJECTS_CACHE_TTL_SECONDS` (default 1800).
- `normalize_database_url` rewrites `postgres://`/`postgresql://` to `postgresql+psycopg://` (psycopg 3).

## Engine & session (`infrastructure/database.py`)

- `pool_pre_ping`, `pool_size=5`, `max_overflow=10`, `pool_recycle=1800`; request-scoped `sessionmaker(expire_on_commit=False)`.
- Server-side `statement_timeout=5s` and `idle_in_transaction_session_timeout=10s` via libpq `options`.
- Transaction boundary: request-scoped session commits in teardown; a Semgrep rule forbids `.commit()` outside `api/dependencies.py`. Route handlers are sync `def` on purpose (Starlette threadpool) — don't convert to `async def` without an async-driver plan.

## Layered architecture (enforced by import-linter + `scripts/check_architecture.py`)

`api/ → services/ → infrastructure/ → domain/`, strictly downward, no cycles. `api/` never imports models/repositories/sqlalchemy; `services/` depends on domain Protocols only (wired via `services/factory.py` + `services/factory_apply.py` (apply-run builders, module-cap split); LLM-backed builders in `services/factory_llm.py`); `domain/` is pure stdlib Python. ORM↔domain translation happens inside `infrastructure/repositories/` — never leak `JobModel`/`ApplicationModel`/etc. into schemas or domain types. `check_architecture.py` also mirrors unit tests to source modules: `test_<module>.py` may carry ONE topic suffix (`test_<module>_<topic>.py`) for split suites — deeper suffixes fail the check.

## Alembic discipline

- `alembic/` is the only DDL authority; no bootstrap DDL at startup. `env.py` reads `DATABASE_URL` via `get_database_url()`.
- **At most ONE unmerged migration vs `origin/main`** (`scripts/check_single_migration.py`); land the pending one before authoring the next (ADR 0014).
- `scripts/check_migrations.py` lints revisions (non-nullable add_column needs default; drops/type changes/non-concurrent indexes need `# migration-lint: allow <reason>`).
- Deploys run `alembic upgrade head` (Render `preDeployCommand`; Compose runs migrations before Uvicorn).
- **Startup migration runner** (`infrastructure/migrations.py`): `main.py`, `apply_worker.py`, and `ingestion_worker.py` all call `run_pending_migrations()` at process start — `alembic upgrade head` serialized by a Postgres advisory lock (`MIGRATION_LOCK_KEY`), AUTOCOMMIT + `statement_timeout=0` so lock waits aren't killed. Any deploy path that skips preDeployCommand self-heals; failures are fail-closed.
- `/api/readyz` now checks BOTH `SELECT 1` and `assert_schema_at_head` (alembic_version present and at head) — a migrated-code/old-schema mismatch returns 503, not silent 500s.

## Gates (see AGENTS.md §4 for the full list — don't duplicate)

`uv run python scripts/verify_all.py` is the deterministic gate: ruff, black, strict mypy (pydantic plugin), import-linter, AST arch check, case check, new-code regression-test gate (ADR 0043), or-chain/data-literal/complexity/lint-suppression AST gates, alembic lint, single-migration, vulture, deptry, semgrep, all pytest suites with ≥90% branch coverage on `src/`, a `tests/scripts --cov=scripts` artifact, the diff-coverage patch gate (ADR 0044 — 100% of changed executable lines under `src/`+`scripts/`), bandit, pip-audit, clone detection, 400-line module cap on src/scripts/alembic (raised from 240 to match career-hub; tests/ exempt from C0302) + pylint design checkers, `openapi.json` snapshot, `uv lock --check`, diff-size gate (`scripts/check_diff_size.py` — warn >40 files, fail >120 vs merge-base unless a commit carries large-change). After runtime-behavior changes also run `scripts/audit_deep.py` (Docker compose smoke + backup/restore drill). `scripts/check_mutation_diff.py` runs mutmut on changed `src/` (POSIX/CI only). The API fuzz gate (`scripts/fuzz_api.py`, CI `api-fuzz`) runs Schemathesis against a booted API with stateful generation (OpenAPI links, seed fixtures for deeper link chains); repo-root `schemathesis-baseline.json` holds accepted known-false-positive failures (cascade-delete false positive, plus GET /api/github/projects 503 when GITHUB_USERNAME is unset — documented response per ADR 0041, plus touchpoints date-coercion edge case, plus query-param coercion false positives like offset=+0.0 where pydantic's lax coercion is acceptable) — triage new hits with `--baseline-update`, never `--baseline-prune` (random seeds mean accepted flakes don't reproduce every run). `scripts/fuzz_api_run.py` accepts `SCHEMATHESIS_SEED` for deterministic reproduction of failures. In `schemathesis.toml`, `baseline` must stay a top-level key before any `[section]`; TOML keys after a section header belong to that section and the fuzz job fails at config load. `docs/guardrail-effectiveness.md` logs what each gate caught — update it when a gate catches a real defect. Non-gate measurement tooling: `scripts/match_eval.py` (match-score distributions, needs a live DB — see jobs-and-matching.md).

**Parallel execution (in progress)**: `verify_all.py` gained a `--parallel` flag (CI now uses it) that schedules independent steps concurrently via `scripts/verify_plan.py` (a dependency-aware scheduler ported from career-hub's `orchestrator/script-plan-scheduler.mjs`). Steps declare `depends_on` by name; the scheduler validates the plan (rejects cycles/unknown deps), launches ready steps up to a CPU-bounded concurrency limit (default 8), and marks dependents "not run" when prerequisites fail. `scripts/verify_log.py` provides docker-style structured logging (`[TIMESTAMP] [LEVEL] [COMPONENT] message` with TTY colors). `verify_steps.py` was refactored to support both sequential and parallel modes, with streaming subprocess output and an 8KB tail for error triage. Coverage runs use distinct `COVERAGE_FILE` env vars (`.coverage.all-suites`, `.coverage.scripts`) to avoid interleaving data. Tests in `tests/scripts/test_verify_steps.py` and `tests/scripts/test_verify_plan.py` cover the new behavior.

## Hooks (pre-commit, pre-push)

- **Pre-commit** (`.pre-commit-config.yaml`): Ruff lint --fix + Black on staged files, gitleaks secret scan, commitizen conventional-commit check on the `commit-msg` stage, new-code regression-test gate (`check_new_code_tests.py --staged` — judges only `git diff --cached` so a commit touching production targets without a mapped test fails before it lands).
- **Pre-push**: `no-direct-push-main` (`scripts/check_no_direct_push_main.py`) rejects ALL pushes to `main` — changes must merge through PRs only. This private repo cannot use GitHub branch protection on the free plan (rulesets/protection APIs return 403), so the hook is the local enforcement (reads pre-commit's `PRE_COMMIT_*` env vars, resolves the live remote tip via `git ls-remote`, and rejects any push that would update `main`). Replaced the older `check_no_force_push_main.py` which only blocked force-pushes. Then `verify_pre_push.py` — a balanced subset (static/type/migration/openapi/lock checks plus unit+contract tests, no coverage integration suite). `verify_all.py` remains the mandatory DoD and CI gate.
- **Guard hook** (`.devin/hooks.v1.json` + `scripts/guard_hook.py`): PreToolUse guard blocks `.env*` writes (except `*.example`) and destructive git operations (`git push --force`, `git branch -D main`, etc.) to prevent accidental credential leaks or history rewrites. The hook is stdlib-only to work when the project env isn't active.

## CI workflows

- **Main workflow** (`.github/workflows/ci.yml`): Runs `verify_all.py --parallel` plus API fuzz, mutation testing on POSIX, and deployment checks. CodeQL was removed because SARIF upload requires GitHub Advanced Security on private repos (free plan restriction).

## Deploy topology

- **Render**: `render.yaml`; `preDeployCommand` = alembic upgrade head; health check hits `/api/readyz` (deep: `SELECT 1` + schema-at-head) — NOT `/api/health`. `render.yaml` also defines a `job-tracker-apply-worker` **cron** service running `python -m job_tracker_api.apply_worker` every 15 min — the drain-once entrypoint (`--interval` unset/≤0) fits the politeness caps; no always-on worker instance.
- **Compose**: `docker-compose.yml` (api + db; `ingestion` profile for the worker). Both api and ingestion services pass the `INGESTION_*` source env vars through, plus the `GITHUB_*` feed vars on the api service; `render.yaml` declares them `sync: false` on the web service for dashboard-set values. `audit_deep.py` does `docker compose config`/`up --build`/health-poll/API round-trip/drift check/backup→wipe→restore drill. NEVER boot ad-hoc containers outside sanctioned gates — check `docker compose ps` first.
- Docs (`/docs`) disabled in production unless `ENABLE_DOCS=true`; HSTS only in production; CORS exact origins.

## Pointers

- ADRs: `.agents/context/0001`–`0046` (`adr-index.md` indexes them); config/validation rationale in 0003, pool sizing in 0009, module-length cap in 0028, apply-worker deploy/politeness in 0032/0034, resume schema v2 in 0035, board fetchers/dedup in 0036, ATS-grade scoring/requirement extraction in 0038 (research: `docs/ats-match-research.md`), extension fill-assist in 0039, public portfolio site + GitHub projects feed in 0040/0041, recruiter touchpoints in 0045, salary benchmarking in 0046.
- Agent context hooks: `scripts/context_hook.py` is the thin entry; handlers/git helpers live in `scripts/context_hook_lib.py` — stdlib-only, must keep working when the project env isn't active (module-cap split, port of career-hub's `context-hook.mjs`).
- Skills: `.agents/skills/{ci-gates,clean-backend-change,migration-safety,multi-part-change,test-falsification,epic-chunk,review-council}` plus four GitHub-prose skills mirrored byte-identically with career-hub (`pr-description-writing`, `pr-thread-replies`, `pr-review-lens`, `code-comment-style`) and the `pr-writer` + `reviewer` subagent profiles under `.agents/agents/` — see `AGENTS.md` §1. `epic-chunk` decomposes large changes (>~15 files) into independently verifiable chunks; `review-council` runs blind parallel reviewer panels for high-stakes reviews.
- Instrumentation: structlog JSON + `x-request-id`; OpenTelemetry no-op unless `OTEL_EXPORTER_OTLP_ENDPOINT` set.
