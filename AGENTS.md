# AGENTS.md — Repository Engineering Constitution

You are working in a strictly typed Python backend. Your goal is to ship small,
deterministic, verifiable changes — NEVER large unverified file dumps.

This is a **backend API** (FastAPI + SQLAlchemy + PostgreSQL). See
See the ADRs in `.agents/context/` (`adr-index.md`) for the reasoning behind every major library/architecture choice, and DO update them whenever a new library or architecture decision is added/made to the project.

## 1. Architectural Boundaries

Layered architecture under `src/job_tracker_api/` (enforced by
`lint-imports` contracts in `pyproject.toml` AND `scripts/check_architecture.py`):

- `api/` — HTTP layer only: routers, Pydantic schemas, dependencies,
  middleware, error envelope. Handlers are thin: parse → delegate → serialize.
  May import `services/`, `infrastructure.config`, `infrastructure.database`
  (session-factory seam only). NEVER import `infrastructure.models` or
  `infrastructure.repositories`, and never import `sqlalchemy` directly.
- `services/` — application logic. Depends on domain protocols only; may use
  `services/factory.py` to wire infrastructure. Never imports `api/`,
  `fastapi`, `starlette`, `pydantic`, or `sqlalchemy`.
- `infrastructure/` — `config.py` (the ONLY module allowed to read
  `os.environ`/`os.getenv`), `database.py` (engine/session), `models.py`
  (ORM), `repositories.py` (persistence). Never imports `api/` or `services/`.
- `domain/` — pure Python: dataclasses, invariants, repository `Protocol`s.
  Stdlib imports plus intra-`domain/` imports ONLY (e.g. `jobs.py` may import
  `validation.py`). No framework or third-party imports.
- `main.py` — Uvicorn entrypoint; reads config via `get_settings()` only.

Dependency direction is strictly downward: `api → services → infrastructure →
domain`. Cycles are forbidden.

## Agent skills

Skills live in `.agents/skills/<name>/SKILL.md` — consult every skill whose
description matches the work at planning start and again before implementing.
`multi-part-change` is mandatory for any change that also touches the
`career-hub` monorepo (`apps/professional-portfolio`, `apps/job-tracker`,
`packages/ui`) or the API contract they consume: one agent per part,
backend → `openapi.json` sync → frontend sequencing. The file is mirrored
byte-identically in `career-hub/.agents/skills/multi-part-change/SKILL.md` —
edit both copies in the same change.

Four writing skills live alongside it, mirrored byte-identically in
`career-hub/.agents/` (skills + the `pr-writer` subagent under
`.agents/agents/`): `pr-description-writing` for every PR body create/draft/
rewrite, `pr-thread-replies` for answering review comments on the user's own
PR, `pr-review-lens` for reviewing someone else's PR/branch/diff, and
`code-comment-style` whenever adding or tightening code comments. They
govern GitHub-facing prose only — nothing they produce is published without
explicit user approval.

Two delegation skills are mirrored the same way (skills + the `reviewer`
subagent profile under `.agents/agents/`): `epic-chunk` decomposes any
change estimated at >~15 files into independently verifiable chunks with a
written DoD and file budget, and `review-council` runs blind parallel
reviewer panels plus a counselor synthesis for high-stakes reviews and
upfront ideation. Edit both copies in the same change.

`hill-climb` runs one measure→improve→record loop per registered hill in
`.agents/hills/` (the metrics registry — currently `file-length`,
`ingestion-sources`, `portfolio-quality`). It is not one of
the mirrored skills; its registry is agent/human-maintained and the
scout never writes there.

## 2. Hard Forbidden Anti-Patterns (Instant Rejection)

- **NO type escape hatches:** never write `Any`, `# type: ignore`,
  `cast()` to silence the checker, or `getattr` tricks. Narrow unknown data at
  runtime boundaries (Pydantic at the edge, `isinstance` for `app.state`).
- **NO env access outside `infrastructure/config.py`:** all configuration
  flows through `Settings` (pydantic-settings). `get_database_url()` exists
  solely so Alembic can run without `API_KEY`.
- **NO ORM leakage:** API schemas and domain types never expose SQLAlchemy
  models; repositories translate `JobModel`/`ApplicationModel`/`PortfolioModel`/
  `ResumeModel` ↔ domain entities internally.
- **NO schema changes outside Alembic:** `alembic/versions/` is the only
  place DDL lives. Never execute `schema.sql`-style bootstrap at startup.
- **NO multiple unmerged migrations:** at most ONE Alembic revision may be
  pending vs `origin/main` at a time — committed, staged, unstaged, or
  untracked. `scripts/check_single_migration.py` (a `verify_all.py` step)
  fails otherwise. Land the pending migration before authoring the next
  (ADR 0014). Instant rejection.
- **NO secrets or default credentials committed:** `.env` is gitignored;
  `.env.example` carries names/placeholders only. `API_KEY` is a required
  `SecretStr` ≥ 32 chars — fail closed.
- **NO personal/sensitive data versioned:** CPF, RG, CNH (driver's license),
  birth date, phone, email, full home address (CEP, street, neighborhood,
  number), marital status, and demographic/personal answers are PII — they
  live only in the database (profile facts, resume, portfolio PUTs) and
  runtime API responses, NEVER in tracked files, fixtures, snapshots, tests,
  docs, or commit messages. Tests/fixtures use synthetic values only. Contact
  happens via public profiles (LinkedIn/GitHub), not a committed email.
- **NO em-dashes or AI-tool giveaways in tailored documents:** content
  written via `PUT /api/portfolio` and `PUT /api/resumes/{id}` (summaries,
  bullets, projects, skill items) must not contain em-dashes (—, –, ―) or
  obvious "written with AI" giveaways — no Cursor/Claude/AI-assistant tool
  names, no "used AI"/"AI-assisted development" phrasing. Rewrite in plain
  first-person professional prose instead.
- **NO tautological tests:** no snapshot-only tests, no mocks that assert
  their own configuration, no tests that pass when the logic is broken.
  Assert behavior and state.
- **NO unapproved dependencies:** every addition to `pyproject.toml` needs
  explicit approval; `uv.lock` is the committed lockfile (`requirements.txt`
  is gone — do not recreate it).
- **NO unapproved version bumps:** version bumps default to patch; only
  bump minor or major when the user explicitly approves.
- **NO weakening gates:** never edit thresholds, lint rules, coverage floors,
  baselines, or CI workflows to make a failure pass — fix the code instead.
  The only sanctioned exceptions are documented pressure valves (e.g.
  mutmut's POSIX-only limitation on Windows).
- **NO gate allowlists:** never add entries to `.regression-gate-allowlist.json`
  or create any other exemption/allowlist file to silence a gate — every
  changed `src/`/`scripts/` file must ship a mapped `tests/**/test_*.py`
  containing a real assertion in the same diff; update the test instead.
  Shrink-only baselines (`complexity_baseline.txt`,
  `data_literals_baseline.txt`, `lint_suppressions_baseline.txt`) are not
  allowlists and remain sanctioned.
- **NO Flask/Gunicorn/psycopg2-era leftovers:** the stack is FastAPI +
  Uvicorn + SQLAlchemy 2 + psycopg 3 + Alembic. Do not reintroduce
  `app.py`, `requirements.txt`, `schema.sql`, or startup schema execution.
- **NO ad-hoc container instances:** never run `docker compose up`,
  `docker run`, `docker build`, or manual pytest/audit invocations that
  spawn containers outside the sanctioned gates (`verify_all.py`,
  `audit_deep.py`, CI). Before anything that touches the stack, run
  `docker compose ps` — if it is already up, reuse it (`AUDIT_DEEP_KEEP_UP=1`,
  `fuzz_api.py --base-url http://127.0.0.1:8000`). Never boot a second
  concurrent instance. Instant rejection.
- **NO force-push to `main`:** never run `git push --force`,
  `--force-with-lease`, or any history-rewriting push against `main` in this
  repo or the sibling `career-hub` repo. All changes to `main` MUST merge
  through a pull request - never push commits directly to `main`; fix
  mistakes with a new commit on the PR branch, and restrict force-pushes to
  your own unshared feature branches. Instant rejection.
- **ALWAYS WORK ON A FEATURE BRANCH:** never commit or push directly on
  `main` - cut a `feat/`/`fix/`/`chore/`/`refactor/` branch before staging
  anything, land all work there, and open a PR. If you discover uncommitted
  work sitting on `main`, run `git checkout -b <branch>` first (dirty files
  carry over), and if a commit already landed on local `main`, move it with
  `git branch -f main origin/main` AFTER branching - never `git reset`/
  `rebase` while on `main`.

## 3. API Contract (frozen — see .agents/context/0007)

- `GET /api/health` — public liveness; returns `{status, timestamp}` (UTC `Z`).
- `GET /api/readyz` — public deep readiness; runs `SELECT 1` and returns 503
  with the standard error envelope when Postgres is unreachable. Compose,
  `render.yaml`, and `audit_deep.py` health checks use this — NOT `/api/health`.
- `GET|POST /api/jobs`, `GET|PATCH /api/jobs/{id}`, `GET /api/jobs/stats` —
  Bearer auth; job postings with filters (`source`, `level`, `area`,
  `location`, `remoteOnly`, `maxAgeDays`, `sort`, `tag`,
  `preset=profile`), bounded pagination, and dedup on `url` or
  `(source, externalId)` (409 on conflict). Jobs carry normalized slug
  `tags` on create/patch/response.
- `GET /api/export/applications?format=csv|json` — Bearer auth; bounded
  (10,000 rows, `X-Export-Truncated` header when capped) deterministic
  export of applications joined with job fields. Accepts the same
  filters as `GET /api/applications`; CSV is RFC 4180 + UTF-8 BOM, JSON
  is a flat array (ADR 0023).
- `GET|POST /api/filter-presets`, `GET|PATCH|DELETE /api/filter-presets/{id}` —
  Bearer auth; named, scoped (`jobs`|`applications`) blobs of list-filter
  parameters. Payload keys are whitelisted per scope and values restricted
  to JSON scalars; unique `name` → 409 on conflict (ADR 0022).
- `GET /api/jobs/{id}/match`, `GET /api/applications/{id}/match`,
  `POST /api/match`, `POST /api/match/rank` — Bearer auth; deterministic
  runtime match scores (`keyword`/`tfidf`/`hybrid`, default `hybrid`)
  against the application resume or portfolio documents. `/rank` bulk-
  scores ≤200 explicit job ids against one resolved baseline, sorted
  score-desc/id-asc. Scores are computed per request and NEVER stored —
  see ADR 0015.
- `GET /api/jobs/duplicates?limit=` — Bearer auth; read-only advisory
  scan grouping likely-duplicate postings across sources (bounded to the
  newest ≤500 jobs; never merges or closes rows — ADR 0036).
- `GET /api/jobs/{id}/salary-benchmark`,
  `GET /api/applications/{id}/salary-benchmark` — Bearer auth; runtime
  salary-expectation benchmarks: P25/P50/P75 over salary-disclosed peer
  postings scoped by area/level/remote/location, normalized across
  `salaryPeriod` (annual/monthly/hourly) and currency via FX
  (`?maxAgeDays`, `?currency`, `?period`). Returns `suggestedMin/Max/Mid`,
  `confidenceTier` (high ≥10, medium 4–9, low 1–3, none = 0), per-source
  breakdown, and `stats: null` on empty samples — computed per request,
  never stored (ADR 0046). Jobs carry `salaryPeriod`; apply-fill resolves
  `salary_expectation` as profile fact → job range → benchmark P50.
- `POST /api/ingestion/runs`, `GET /api/ingestion/runs[/{id}]`,
  `POST /api/ingestion/reevaluate` — Bearer auth; scraper pipeline
  triggers + run audit. The same `IngestionService` backs
  `python -m job_tracker_api.ingestion_worker` (compose profile
  `ingestion`, GitHub Actions schedule in `ingestion.yml`) — see ADR 0024. Fetchers live in
  `infrastructure/ingestion/`; unsupported sources record honest
  `failed` runs; dedup via `JobRepository.upsert_seen`. Zero-config
  sources (remote boards, Empregos, Cate SP, Gupy) are opt-in via
  `INGESTION_SOURCES` (default `solides`); Greenhouse/Lever/Ashby
  board fetchers activate only when `INGESTION_GREENHOUSE_BOARDS` /
  `INGESTION_LEVER_COMPANIES` / `INGESTION_ASHBY_ORGS` are configured;
  Google Jobs needs
  `INGESTION_GOOGLE_JOBS_API_KEY` + `INGESTION_GOOGLE_JOBS_QUERY`
  (SerpApi); Gupy ingests from its public portal feed (ADR 0024/0036).
- `GET|POST /api/applications`, `GET|PATCH /api/applications/{id}` — Bearer
  auth; one application per job, status pipeline `saved → applied →
  screening → interview → offer`, plus `rejected`/`withdrawn`. Applications
  carry `followUpAt` (tz-aware timestamp, `followUp=due|upcoming` list
  filters) and normalized slug `tags` (`tag=` list filter). Mutations
  append rows to the `application_events` timeline in the same
  transaction; `GET /api/applications/{id}/events` reads it (ADR 0016).
- `GET|POST /api/applications/{id}/interviews`,
  `GET|PATCH|DELETE /api/interviews/{id}` — Bearer auth; scheduled
  interview rounds per application (`mode`, `outcome`, nullable fields
  cleared via explicit null/blank on PATCH). `GET /api/calendar.ics`
  emits a deterministic RFC 5545 feed of interviews + follow-ups +
  touchpoints — `DTSTAMP` comes from row `updated_at`, never the wall
  clock (ADR 0017, ADR 0045).
- `GET|POST /api/touchpoints`, `GET|PATCH|DELETE /api/touchpoints/{id}`
  — Bearer auth; log of recruiter conversations/interviews that already
  happened. Standalone records (`occurred_on` required, `occurred_at`
  optional) with optional `contactId`/`applicationId`/`resumeId` links —
  `resumeId` must belong to the linked application; salary bounds require
  `salaryCurrency`. List filters: `kind`, `channel`, `outcome`,
  `contactId`, `applicationId`, `from`/`to`, `q`, `sort`, bounded
  pagination. All touchpoints feed `GET /api/calendar.ics` — timed when
  `occurredAt` is set, all-day on `occurredOn` otherwise (ADR 0045).
- `GET|POST /api/contacts`, `GET|PATCH|DELETE /api/contacts/{id}` plus
  `GET|POST|DELETE /api/applications/{id}/contacts[/{contactId}]` —
  Bearer auth; global contact directory linked per application with at
  most one `is_primary` (partial unique index + service demotion;
  `?primary=true` on attach). 409 on duplicate link (ADR 0018).
- `GET|POST /api/applications/{id}/offers`, `GET /api/offers?status=`,
  `GET|PATCH|DELETE /api/offers/{id}` — Bearer auth; compensation records
  per application (`currency` ISO-3, salary range, equity/benefits notes,
  `received|negotiating|accepted|declined|expired`). At most one `accepted`
  offer per application — second accept returns 409 (ADR 0019).
- `GET|PUT|DELETE /api/applications/{id}/cover-letter` — Bearer auth;
  one plain-text single-locale letter per application, PUT upserts,
  editable for the application's whole life (no lock-on-submit, ADR 0020).
- `GET|PUT /api/applications/{id}/resume` — Bearer auth; the application's
  tailored resume document (JSON, never Markdown, single-locale with a
  top-level `locale` field — see ADR 0012). Editable only while the
  application is `saved` (or before the resume exists); once the application
  leaves `saved` the resume is frozen — PUT returns 409 `resume_locked`.
  `submittedAt` is stamped write-once when the application is submitted.
- `GET /api/resumes`, `GET|PUT /api/resumes/{id}`, `POST /api/resumes` —
  Bearer auth; standalone view of the same per-application resume documents
  (`POST` takes `applicationId` + document, 409 if one exists). Resume
  documents carry `schemaVersion` — the shape is versioned in
  `domain/resume_schema.py` and self-migrates on read (ADR 0035).
- `GET /api/applications/{id}/tailoring`,
  `POST /api/applications/{id}/resume/tailor` — Bearer auth; deterministic
  tailoring suggestions always; the tailor endpoint is a dry-run LLM
  preview (opt-in `LLM_RESUME_TAILORING_ENABLED`, shared monthly token
  budget, anti-fabrication guard report) that persists NOTHING — the
  human saves via `PUT /resume` (ADR 0035).
- **Tailoring provenance (standing rule):** ANY resume or cover-letter
  tailoring — agent-driven, manual, dry-run, or test — MUST be registered
  on the application via `PATCH /api/applications/{id}` `notes` (emits
  `note_added`) describing what changed and why BEFORE the session ends.
  Silent tailoring is a violation; the notes are the audit trail when the
  LLM pipeline is bypassed.
- `GET|PUT /api/portfolio` — Bearer auth; singleton JSONB holding
  `documents` (one content doc per locale) + shared `filters`. PUT body is
  `{locale, ...content, filters?}` — merges that locale's document;
  `filters` absent preserves stored rules. Documents may carry `languages`
  (canonical `language` enum + free-text `proficiency` + per-locale `labels`
  overrides).
- `GET /api/portfolio/languages?locale=` — PUBLIC (no auth); display-resolved
  union of languages across all documents for the public portfolio site;
  `200 {languages: []}` when empty (ADR 0026).
- `GET /api/portfolio/site` — PUBLIC (no auth); `{documents: {locale: doc}}`
  for the public portfolio SPA: `PortfolioContent` fields camelCased,
  `projects` excluded (GitHub owns projects — ADR 0041), `languages`
  display-resolved per document locale, no `filters`/timestamps; 404 when
  no portfolio exists (ADR 0040).
- `GET /api/github/projects` — PUBLIC (no auth); featured/resume-topic
  repos of `GITHUB_USERNAME` normalized with README frontmatter/section
  extraction (same rules as the retired career-hub sync script). Optional
  `GITHUB_TOKEN` stays server-side; in-memory TTL cache serves stale on
  GitHub outage, 502 `upstream_unavailable` only on cold-cache failure,
  and 503 `service_unavailable` when `GITHUB_USERNAME` is unset
  (ADR 0041).
- `GET|POST /api/skills`, `GET|PATCH|DELETE /api/skills/{id}` — Bearer
  auth; canonical technical-skill -> `SkillCategory` group catalog
  (`?group=` filter, 409 on duplicate normalized name). Skills carry a
  `labels` JSONB map (locale -> display label; absent locale falls back to
  `name`), settable on create and replaceable via PATCH `labels`. Plus
  `GET|PUT /api/skill-group-labels[/{group}]` — per-locale labels for the
  six `SkillCategory` groups (PUT replaces the whole map). And
  `GET /api/applications/{id}/resume/skills` — derives the grouped
  Technical Skills section from the application's resume: skill tags on
  experience bullets and project `technologies` resolve through the
  catalog into `groups → items → evidence` (backing bullet/project per
  skill); uncataloged tags return under `unmatched` (ADR 0021).
- All request bodies: `extra="forbid"`, camelCase aliases, strict types.
- Auth: `Authorization: Bearer $API_KEY`, constant-time `compare_digest`.
  **Caveat:** a browser-embedded key is extractable — interim anti-abuse
  only, NOT confidentiality. Real user auth is planned future work.
- Errors: `{"error":{"code","message","details"}}` — 400 malformed JSON,
  401 missing/invalid key (`WWW-Authenticate: Bearer`), 404 not found,
  409 dedup conflict / `resume_locked`, 413 body > 256 KiB, 422 validation,
  500 generic. Never echo raw input values.
- Pagination is bounded: `limit` 1–200, `offset` 0–1_000_000 (`MAX_PAGE_OFFSET`)
  to prevent Postgres BIGINT overflow — oversized offsets return 422.
- Security headers on every response; HSTS only in production; CORS exact
  origins only (never `*`); docs disabled in production unless
  `ENABLE_DOCS=true`.

## 4. Mandatory Definition of Done

Before concluding ANY task, run the deterministic local gate and fix every
error — do not claim completion on partial runs:

```bash
uv run python scripts/verify_all.py
```

`verify_all.py` runs 28 steps, aborting on first failure: Ruff lint, Black
format check (Black is the formatter — Ruff format is NOT used; Black/ruff-format
are hardcoded to 4-space indent), strict mypy (with `pydantic.mypy` plugin),
import-linter contracts, the AST architecture check, case-sensitivity check,
the diff-size blast-radius gate (`check_diff_size.py` — fails when the
merge-base diff vs `origin/main` exceeds 120 files unless a commit carries
the `large-change` marker; warns above 40),
the new-code regression-test gate (`check_new_code_tests.py` — diff-scoped:
every changed `src/`/`scripts/` file needs a mapped `tests/**/test_*.py`
with a real assertion in the same diff — no allowlist exemptions —
ADR 0043), the or-chain gate (`check_or_chains.py` — no `or` BoolOp with >5 operands;
lookup tables belong in data contracts like `apply_slot_rules.json`), the
data-literal gate (`check_data_literals.py` — no new module-level collection
literals >15 elements in `src/`; baselined counts may only shrink), the
complexity gate (`check_complexity.py` — career-hub ESLint-pack parity:
cyclomatic ≤6, cognitive ≤8, depth ≤3, length ≤45, params ≤4 per function;
baselined counts may only shrink),
Alembic revision lint, the single-migration gate, the single-use import
gate (`check_single_use.py` — R1 helper modules need >=2 consumers, R2
single-consumer symbols must be inlined or merged), vulture dead-code, deptry,
Semgrep (via `uvx` — keeps
Semgrep's vulnerable transitive deps out of the project env so pip-audit stays
clean), ALL test suites (unit + contract + integration) in one pytest run with
branch-coverage ≥ 90% (pytest runs with `-p no:randomly` — order
randomization lives only in the CI `test-shuffle` job), Bandit, pip-audit,
clone detection, the module-length
cap plus pylint design checkers (`too-many-lines` 250 physical lines,
`arguments-differ`/`arguments-renamed`/`signature-differs`/
`inconsistent-return-statements`/`unnecessary-pass`/`too-many-branches`/
`too-many-statements` — see ADR 0028 for deferred threshold checkers), the
`openapi.json` snapshot check, and `uv lock --check`.

After AI-assisted generation or refactors touching runtime behavior, ALSO run:

```bash
uv run python scripts/audit_deep.py
```

`audit_deep.py` does the Docker/Compose smoke: `docker compose config`,
`up --build`, `/api/readyz` health poll, authenticated API round-trip
(including `POST /api/jobs` dedup → 409), deploy-config validation, Alembic
drift check, and a backup→wipe→`pg_restore`→API-verify drill, then tears down.
Set `AUDIT_DEEP_KEEP_UP=1` to leave the compose stack (and volumes) running —
useful when the stack is already up and you don't want duplicate containers.

Manual resilience tools (see `docs/runbooks/incident-response.md`):

```bash
uv run python scripts/chaos_db.py       # sever api<->db network; assert fail-fast 503 + recovery
uv run python scripts/pgbench_smoke.py  # pgbench saturation smoke on a throwaway DB
uv run python scripts/fuzz_api.py --base-url http://127.0.0.1:8000  # fuzz a live compose stack
```

### Fast local test loop (dev tool, not a gate)

```bash
uv run python scripts/test_changed.py            # pytest files related to working-tree changes
uv run python scripts/test_changed.py --with-integration   # include Docker-backed integration tests
```

Selects specs via a stdlib AST import graph over `src/job_tracker_api`; any
change whose blast radius is unprovable (conftest, `tests/support`, non-src
files) falls back to the full unit+contract suite. `verify_all.py` /
`verify_pre_push.py` still run everything — never wire this into them.

### Mutation testing (changed business logic only)

```bash
uv run python scripts/check_mutation_diff.py
```

Runs `mutmut` only when `src/` files changed vs the merge-base. **mutmut is
POSIX-only** — on native Windows it prints a skip notice and exits 0; the
authoritative run happens in CI (Linux) and WSL. `mutmut run` always exits 0,
so the gate parses `mutmut export-cicd-stats` and enforces a kill-rate floor.

### Guardrail effectiveness log

`docs/guardrail-effectiveness.md` is the living scorecard of what each gate
actually caught. When a gate catches a real defect (CI failure needing a
code fix, a fuzz finding, a mutation survivor exposing a weak test), update
or add its row in the same PR and bump `last-reviewed`. New tool/gate
suggestions must be checked against ADR 0009 and ADR 0025 first — do not
re-adopt covered or N/A items.

## 5. Database & Migration Discipline

- Alembic is the only schema authority. `alembic/env.py` reads `DATABASE_URL`
  via `get_database_url()` — never requires `API_KEY`.
- **At most one unmerged migration at a time** (ADR 0014):
  `scripts/check_single_migration.py` (a `verify_all.py` step) fails when the
  diff vs the merge-base with `origin/main` — including staged, unstaged, and
  untracked files — adds more than one `.py` under `alembic/versions/`.
  Land the pending migration before authoring the next.
- Data migrations that legitimately exceed the 250-line module cap carry
  `# pylint: disable=too-many-lines` — applied history is not refactored.
- Schema migrations are applied at process start by
  `infrastructure/migrations.py::run_pending_migrations` (entrypoints:
  `main.py`, `apply_worker.py`, `ingestion_worker.py`): it holds a Postgres
  advisory lock so concurrent workers serialize, then runs
  `alembic upgrade head` as a subprocess — idempotent, fail-closed. Render's
  `preDeployCommand`, the Compose command, and native
  `uv run alembic upgrade head` remain as belt-and-suspenders. `/api/readyz`
  additionally fails (503) when `alembic_version` is missing or not at head,
  so schema drift can never silently serve 500s again.
- Migration history was rewritten for the job-tracker schema (`0001_initial_job_tracker`).
  Deploying over a database that ran the old messages migration: take a backup,
  then `alembic stamp 0001_initial_job_tracker` only if the schema already
  matches, or drop/recreate if rows are disposable.
- Engine: `pool_pre_ping`, `pool_size=5`, `max_overflow=10`,
  `pool_recycle=1800`; request-scoped `sessionmaker(expire_on_commit=False)`.
  Connect args: `connect_timeout` (`DB_CONNECT_TIMEOUT_SECONDS`, default 3)
  and `tcp_user_timeout` — together they make a severed DB connection fail
  fast instead of hanging workers (verified by `scripts/chaos_db.py`).
- Uvicorn workers recycle after `UVICORN_MAX_REQUESTS` requests (default 1000)
  plus `UVICORN_MAX_REQUESTS_JITTER` (default 100) — bounds latent memory
  growth per worker. Set in Dockerfile CMD and `docker-compose.yml`.
- Route handlers are sync `def` on purpose — DB work runs in Starlette's
  threadpool; do NOT convert to `async def` without an async driver plan.

## 6. Testing Expectations

- `tests/unit/<layer>/` — pure unit tests mirroring `src/job_tracker_api/`:
  `domain/`, `services/`, `api/`, `infrastructure/`. File names map to the
  module under test (`test_jobs.py` → `jobs.py`). A unit test may only
  import its own layer plus layers below it — the same downward-only rule
  as `src/` — and every `test_*.py` must correspond to a real src module.
  Enforced by `scripts/check_architecture.py` (see ADR 0013), not just
  convention. Fake repositories/builders live in `tests/support/fakes/`
  (domain imports only) and are shared by unit and contract suites.
- `tests/contract` — HTTP surface via `TestClient`: auth, validation,
  error envelope, security headers, body limit, docs gating, OpenAPI.
- `tests/integration` — real `postgres:16.16-alpine` via Testcontainers +
  `alembic upgrade head`. **Fails hard if Docker is missing** — no silent
  skips. Marked `integration`. Runs inside the same coverage-measured pytest
  invocation as unit/contract (see `verify_all.py`), so persistence-layer
  coverage counts toward the floor.
- Coverage: branch coverage, 90% floor on `src/job_tracker_api` — raise it
  when coverage improves, never lower it to pass.
- **Bug & regression fixes:** when a bug or regression is provably found,
  write at least one unit test that proves it (fails on the broken code) and
  guards the fix, then fix the code — a fix without a failing-first test is
  incomplete.

## 7. CI, Hooks, and Platform Notes

- **CI** (`.github/workflows/ci.yml`): `verify` (the same steps as
  `verify_all.py`), `docker-smoke` (`audit_deep.py`),
  `migration-roundtrip` (`check_migration_roundtrip.py`), `mutation`
  (`check_mutation_diff.py`, Linux), `api-fuzz` (bounded Schemathesis),
  `workflow-security` (zizmor), `secrets-scan` (gitleaks), `image-scan`
  (Buildx build once → Trivy CRITICAL/HIGH + Syft CycloneDX SBOM artifact →
  GHCR push of `sha-<commit>`/`latest` only on green `main`),
  `dockerfile-lint`, plus PR-only `patch-coverage`/`openapi-diff` and a
  `main`-push-only `deploy-render` job (see Deploy below).
- **Deploy** (`deploy-render` job in `.github/workflows/ci.yml`): runs only
  after every push job succeeds on `main` and curls the Render deploy hooks
  with the immutable `ghcr.io/cassiossousa/career-hub-api:sha-<commit>`
  image. `render.yaml` services are image-backed (`runtime: image`); Git
  pushes do not deploy.
- **Pre-commit** (`.pre-commit-config.yaml`): Ruff lint --fix + Black on
  staged files, gitleaks secret scan, commitizen conventional-commit check
  on the `commit-msg` stage.
- **Pre-push**: `no-direct-push-main` (`scripts/check_no_direct_push_main.py`)
  rejects ALL pushes to `main` - changes merge through PRs only. This private
  repo cannot use GitHub branch protection on the free plan, so the hook is
  the local enforcement (coverage limits in its docstring). Then
  `verify_pre_push.py` — a
  balanced subset (static/type/migration/openapi/lock checks plus
  unit+contract tests, no coverage integration suite). `verify_all.py`
  remains the mandatory DoD and CI gate.
- **Windows limitations:** mutmut is POSIX-only (skips on win32); Testcontainers
  and `audit_deep.py` need Docker Desktop; everything else runs natively.
  Case-sensitivity is enforced by `scripts/check_case_sensitivity.py` because
  Windows' case-insensitive FS hides casing bugs that break Linux CI.
- **Compose stack is the runtime of choice:** before triggering anything that
  brings the stack up (`audit_deep.py`, `docker compose up`, a manual uvicorn),
  check `docker compose ps` first. If the stack is already running, reuse it —
  point live checks (`fuzz_api.py --base-url`, curl smoke) at
  `http://127.0.0.1:8000` and prefer it over booting a parallel `.venv`
  instance. Recreating/restarting the stack is fine when the change actually
  requires it (new image, migrations), but never run a second concurrent
  instance. `AUDIT_DEEP_KEEP_UP=1` leaves the stack up afterward for exactly
  this reuse.
- **Green-CI guarantee:** every change must merge green. Check PR-scoped CI
  steps against the files you changed. Never weaken CI, thresholds, baselines,
  or gate logic to pass — fix the underlying code. Workflow changes require
  an explicit user request.

## 8. Documentation

- `.agents/context/` — one ADR per major decision, each citing prior art (which
  organizations use the technology). Update ADRs when decisions change.
- `README.md` — setup, dev commands, API contract, auth caveat, Docker,
  Render, migrations, backup/restore, future work (user auth, rate limiting).
- Key source files carry a one-line pointer to their governing ADR.

## 9. Extended Guardrail Toolkit (ADR 0009)

Every tool disposition is recorded with adopter evidence in
`.agents/context/0009-toolkit-evidence-matrix.md`. Executable gates beyond the core
suite:

- `scripts/check_migrations.py` — Alembic revision lint (no non-nullable
  add_column without default, no drops/type changes/non-concurrent indexes
  without `# migration-lint: allow <reason>`).
- `scripts/check_dead_code.py` — vulture, min-confidence 80.
- `scripts/check_or_chains.py` — AST gate: no `ast.BoolOp`/`Or` with >5
  operands (long `or` chains hide lookup tables; use data contracts).
- `scripts/check_new_code_tests.py` — diff-scoped gate (ADR 0043): changed
  `src/job_tracker_api/**.py` (non-barrel) and `scripts/**.py` files need a
  mapped `tests/**/test_*.py` containing a real assertion in the same diff;
  no allowlist exemptions.
- `scripts/check_data_literals.py` — AST gate: no NEW module-level
  `Tuple`/`List`/`Set`/`Dict` literals >15 elements under `src/`
  (`scripts/data_literals_baseline.txt` counts may only shrink).
- `scripts/check_complexity.py` (+ `complexity_metrics.py`) — AST gate:
  per-function cyclomatic ≤6, cognitive ≤8 (SonarSource-style), nesting
  depth ≤3, length ≤45 lines, params ≤4 — the Python counterpart of the
  career-hub ESLint complexity pack. `scripts/complexity_baseline.txt`
  counts may only shrink.
- `deptry src alembic tests` — dependency usage vs `pyproject.toml`.
- `uvx --from semgrep semgrep scan --config .semgrep.yml` — 6 surgical rules incl. no
  `.commit()` outside `api/dependencies.py` (transaction boundary lives in
  the request-scoped session teardown).
- `scripts/check_migration_drift.py` — testcontainers Postgres →
  `alembic upgrade head` → `alembic check`.
- `scripts/check_migration_roundtrip.py` — CI-only testcontainers Postgres →
  `upgrade head` → `downgrade base` → `upgrade head` → schema-dump compare →
  `alembic check`.
- `scripts/fuzz_api.py` — bounded schemathesis run (60 examples) against a
  real Postgres + live uvicorn; CI `api-fuzz` job.
  `schemathesis.toml` (repo root) extends ST201's expected statuses with 413 —
  the documented body-cap rejection on every mutating route.
- `scripts/export_openapi.py --check` — committed `openapi.json` snapshot
  must match generated schema (update in the same change, like visual
  baselines).
- `tests/load/locustfile.py` + `.github/workflows/load.yml` — nightly/manual
  load smoke, non-blocking by design.
- `tests/unit/infrastructure/test_model_indexes.py` — every `ForeignKey`
  column must be index-covered (PK/unique/leading index column) over
  `Base.metadata`; the deterministic core of pghero/dexter's
  missing-index finding (ADR 0028).
- CI `test-shuffle` job — `pytest-randomly` over unit+contract; the only
  randomized-order run (deterministic gates pin `-p no:randomly`).
- Ruff `select` covers 30+ families incl. `A C4 ERA FLY G ICN INT ISC LOG
  PIE Q RET RSE SLF SLOT TD TID YTT`; deferred families (`ARG TRY EM COM
  TCH PERF` and pylint `too-many-arguments/locals/return-statements`) are
  dispositioned in `.agents/context/0028-guardrail-catalog-delta-2.md`.

### Concurrency & query rules

- Any future UPDATE/DELETE of shared rows MUST use `with_for_update()` —
  enforced by policy now, AST rule activates when mutation endpoints exist.
- Any future `relationship()` MUST declare explicit `lazy=` (`"raise"` or a
  justified eager strategy) — enforced by `check_architecture.py`.
- Integration tests run inside a per-test outer transaction with
  `join_transaction_mode="create_savepoint"`; never commit directly in tests.
- `QueryCounter` bounds: e.g. GET /api/jobs <= 3 DML, POST /api/jobs <= 4,
  GET /api/jobs/stats <= 2, PUT /api/applications/{id}/resume <= 5,
  GET /api/calendar.ics <= 8,
  GET /api/applications/{id}/contacts <= 2,
  GET /api/applications/{id}/offers <= 3.
  New endpoints must add equivalent assertions.
- Engine connects with `statement_timeout=5s` and
  `idle_in_transaction_session_timeout=10s` (settings:
  `DB_STATEMENT_TIMEOUT_MS`, `DB_IDLE_IN_TRANSACTION_TIMEOUT_MS`).

### Instrumentation

- Logging is structlog JSON with `x-request-id` on every response.
- OpenTelemetry is a no-op unless `OTEL_EXPORTER_OTLP_ENDPOINT` is set;
  FastAPI + SQLAlchemy instrumentors activate together.

## Frozen surfaces (2026-12 reorientation — no new work)

The real application channel is Sólides + manual/direct applications.
Everything below stays fully functional and re-enableable (env config,
existing endpoints, no code removal), but gets no new features or
refactors unless the user explicitly reopens it:

- ATS form-inspection adapters (`infrastructure/ats/`) — only used by
  non-Sólides applications.
- LLM stack (`services/apply_llm*.py`, `requirement_extract_llm*`,
  `resume_tailoring_llm*`, `factory_llm.py`, `infrastructure/llm.py`) —
  active only when `llm_*` env is configured; TEMPLATE fallback covers
  the no-LLM path.
- Salary benchmarking (`services/salary_benchmark.py`,
  `domain/salary_benchmark.py`, `domain/salary_norm.py`,
  `infrastructure/fx_rates.py`).
- Resume tailoring (`services/resume_tailoring*.py`).
- CRM depth: contacts, interviews + calendar.ics, offers, cover
  letters, touchpoints, job annotations, export, filter presets,
  jobs/duplicates.
- Non-Sólides ingestion fetchers remain code-complete but are
  opt-in via `INGESTION_SOURCES` (default `solides` only).

NOT frozen: never-submit invariant, apply-run state machine +
fill-plan/claim/report endpoints, profile facts, Sólides ingestion,
pipeline status/follow-ups/notes/tags, portfolio public endpoints,
skills catalog read path, all gates.

## Agent context

- `.agents/context/` holds committed, scout-maintained per-area markdown
  docs (index + area files with `last-reviewed:` SHAs) plus the ADRs
  (`NNNN-*.md`, indexed by `adr-index.md` — formerly `docs/adr/`). Read
  the relevant area file before editing that area — they capture product
  purpose, architecture, invariants, and pitfalls.
- `index.md` is auto-injected into agent sessions by lifecycle hooks:
  `.devin/hooks.v1.json` (committed) routes context events to
  `scripts/context_hook.py` (stdlib-only Python port of career-hub's
  `context-hook.mjs`; the `DEVIN_CONTEXT_HOOK=global` env flag dedupes
  the global `%APPDATA%\devin\config.json` dispatcher path) and carries a
  `PreToolUse` entry to `scripts/guard_hook.py` — the policy hook that
  blocks writes to secret `.env*` files (except `*.example`) and
  destructive/forbidden git ops. `.devin/config.json` (committed) holds
  the shared `permissions.deny`/`ask` rules; `.devin/config.local.json`
  stays gitignored for per-machine overrides.
- After meaningful changes run `/api-context-scout` (scout subagent,
  `.agents/agents/SCOUT.md`) or let the stop-hook nudge handle it; the
  scout may only write under `.agents/context/`.
- Scout scope follows the repo that changed: when the only changes came
  from career-hub, do NOT update this repo's `.agents/context/` (and
  vice versa — API-only sessions leave career-hub's context untouched).
- These files orient; they never replace the rules in this file or the
  ADR bodies (`NNNN-*.md` in `.agents/context/`). No secrets or env values
  belong in them.
- `.agents/hills/` is the sibling metrics registry (climbable hills,
  baselines, loop logs) — agent/human-maintained, NOT scout-owned; the
  `hill-climb` skill is its primary writer.
