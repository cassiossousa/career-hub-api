# ADR 0009 — Backend toolkit evidence matrix (52-tool guardrail stack)

Status: accepted
Date: 2026-11-19

## Context

This repo adapts the frontend monorepo's deterministic quality bar to a
FastAPI + SQLAlchemy 2 + PostgreSQL backend. A 52-tool reference stack was
evaluated tool-by-tool. This ADR records the disposition of **every** tool —
adopted, adapted, covered by an existing equivalent, or documented N/A —
with adopter evidence (≥3 major repos/orgs per adopted pattern) so no choice
is unaccounted for.

Decisions confirmed with the repo owner: stay on **sync** psycopg/Session;
adopt every applicable tool as a real gate; heavy gates follow big-tech
tiering (bounded fuzzing in PR CI, load tests scheduled/manual only); no
domain features (state machines, tenancy, soft-delete, rate limiting,
idempotency) are needed for the append-only single-tenant `messages` API.

> Update (job-tracker domain, ADR 0010): the `messages` surface was replaced
> by `/api/jobs`, `/api/applications`, and `/api/portfolio`. Tool dispositions
> below still stand; examples citing `Message*`/`messages` are historical.

## Tiering principle (how big tech places heavy gates)

Fast deterministic gates run in the PR `verify` job. Bounded contract
fuzzing (schemathesis) runs as its own PR job — Red Hat, Spotify, JetBrains,
and WordPress run schemathesis in CI pipelines. Load/soak testing is
scheduled or manual, never PR-blocking — Grafana's k6 guidance recommends
smoke tests in CI and larger suites nightly/pre-release; the common
industry pattern is PR smoke → nightly load → weekly stress/soak.

## Layer 1 — Semantic & architectural separation

| # | Tool/pattern | Disposition | Evidence (adopters) |
|---|--------------|-------------|---------------------|
| 1 | import-linter | **Adopted** (5 contracts in `pyproject.toml`) | Kraken/Octopus Energy, Mozilla addons-server, Saleor, Eventbrite |
| 2 | tach | **N/A — covered** | import-linter layers + `check_architecture.py` already enforce the 4-layer boundary; tach's per-module public interfaces solve package-internal boundaries this repo doesn't have. Re-enable if `domain/` splits into sub-packages. (tach adopters: PostHog, pydantic/pydantic-ai, Gauge) |
| 3 | Pydantic v2 strict | **Adopted** — `ConfigDict(extra="forbid", strict=True)` on `MessageCreate` | FastAPI, Netflix/dispatch, pydantic; OpenAI, Anthropic, Uber |
| 4 | NewType domain primitives | **Adopted** — `MessageId = NewType("MessageId", int)` in `domain/messages.py` | mypy, litestar, fastapi template; Dropbox, Stripe |
| 5 | dishka/punq DI | **N/A** | FastAPI `Depends` + `Annotated` is already scoped DI; a container is sprawl for 2 services. (dishka adopters: Reagento, Yandex) |
| 6 | returns Result types | **N/A-now** | Domain has no fallible pure ops; adopt when domain gains error-returning validation. (returns adopters: Wemake.services, Dry-Python) |
| 7 | TypeDecorator bounded types | **Adopted** — `UtcDateTime` in `infrastructure/types.py` | SQLAlchemy, Netflix/dispatch, SQLModel; Netflix, Reddit, Yelp |
| 8 | fastapi-pagination | **Adapted** — bounded `limit`/`offset` (`le=200`, default 50) on `GET /api/messages`; full pagination lib deferred until a second paginated resource exists | uriyyo/fastapi-pagination, Netflix/dispatch; Klarna |
| 9 | structlog | **Adopted** — `infrastructure/logging.py` + `RequestContextMiddleware` (`x-request-id`) | apache/airflow, sentry, hynek/structlog; Sentry, Mozilla, Heroku |
| 10 | pydantic-settings | **Adopted** (pre-existing) | fastapi template, Netflix/dispatch; Netflix, Microsoft, Hugging Face |
| 11 | tenacity | **Adopted** — `retry_read` on repository reads only (writes never retried: retry-after-commit could double-apply) | apache/airflow, Prefect, jd/tenacity; ASF, Datadog |
| 12 | python-statemachine | **N/A** | No stateful entities. (adopters: Saleor, IBM) |

## Layer 2 — Static analysis & dead code

| # | Tool/pattern | Disposition | Evidence |
|---|--------------|-------------|----------|
| 13 | ruff | **Adopted** — extended with `DTZ`, `FAST`, `FURB` families | apache/airflow, fastapi, pandas; Astral, Apache, Hugging Face, Mozilla |
| 14 | mypy --strict | **Adopted** (pre-existing, +pydantic plugin) | python/mypy, pyright, fastapi template; Dropbox (4M+ LOC), Microsoft, Meta |
| 15 | vulture | **Adopted** — `check_dead_code.py`, min-confidence 80, whitelist | jendrikseipp/vulture, pytest-vulture, martgra template; Gatewatcher, IBM |
| 16 | deptry | **Adopted** — `deptry src alembic tests` in verify_all | fpgmaas/deptry, martgra template; ING Bank, ASML |
| 17 | bandit | **Adopted** (pre-existing) | PyCQA/bandit, openstack/nova, apache/superset; OpenStack, Red Hat, Canonical |
| 18 | semgrep | **Adopted** — `.semgrep.yml`, 6 surgical CE rules; runs via `uvx` (ephemeral env), NOT a project dep: semgrep pins `mcp==1.29.0` + `opentelemetry-api~=1.37.0` with unfixable CVEs that would poison the audited lockfile (no f-string/percent SQL, no eval/exec/pickle/yaml.load, no print in src, no commit outside the dependency boundary, no raw `text()` outside infra) | semgrep/semgrep, sentry, mozilla/fxa; Figma, Dropbox, Snowflake, Mozilla |
| 19 | radon/xenon | **N/A — covered** | C901 max-complexity=10 already stricter than radon defaults. (adopters: rubik/radon, wemake-styleguide; Red Hat, SUSE) |
| 20 | jscpd | **N/A — covered** | pylint `duplicate-code` (min-similarity-lines=5) already enforces the clone gate in verify_all. (adopters: jscpd, SonarSource ecosystems; EPAM, ThoughtWorks) |
| 21 | refurb | **Covered** | ruff `FURB` rules enabled (same rule set, Rust implementation). (adopters: dosisod/refurb, astral-sh/ruff, home-assistant; Home Assistant, Astral) |
| 22 | pip-audit | **Adopted** (pre-existing) | pypa/pip-audit, trailofbits, pypa/warehouse; Google OSS, Trail of Bits, PSF |
| 23 | sqlfluff | **N/A-now** | No raw `.sql` artifacts remain; migrations use `op.*`. Re-enable on first raw-SQL migration. (adopters: sqlfluff, dbt-core, airflow; dbt Labs, GitLab, Monzo) |
| 24 | pyupgrade | **Covered** | ruff `UP` at `target-version = py312` auto-upgrades legacy typing. (adopters: asottile/pyupgrade, pre-commit-hooks, django; Lyft, Sentry) |

## Layer 3 — Schema, migrations & query forensics

| # | Tool/pattern | Disposition | Evidence |
|---|--------------|-------------|----------|
| 25 | `alembic check` drift gate | **Adopted** — `scripts/check_migration_drift.py` (testcontainers → upgrade head → check); also `test_alembic_check_reports_no_drift` | sqlalchemy/alembic, Netflix/dispatch, fastapi template; Netflix, Mozilla, OpenStack |
| 26 | strong-migrations-style lint | **Adopted** — `scripts/check_migrations.py` AST gate (non-nullable add_column w/o default, drop_*, alter type, non-concurrent index, raw `op.execute`; `# migration-lint: allow` pragma) | Netflix/dispatch revision policy, sentry, gitlabhq; GitLab, Stripe, Braintree |
| 27 | tenant/soft-delete scoping | **N/A** | Single-tenant private API, hard deletes, no `deleted_at`. Re-enable with tenancy. (adopters: sqlalchemy do_orm_execute recipes, sqlmodel; Salesforce, Shopify) |
| 28 | lazy="raise" | **Adopted prospectively** — AST rule bans `relationship(` without explicit `lazy=` (justified values allowed); no relationships exist today | sqlalchemy, advanced-alchemy, fastapi-best-practices; Reddit, Yelp |
| 29 | query-count fixture | **Adopted** — `QueryCounter` (`before_cursor_execute`, DML-only) + `test_query_counts.py` (GET ≤2, POST ≤3) | sqlalchemy, django assertNumQueries, saleor; Instagram, Pinterest, Disqus |
| 30 | pg_stat_statements/auto_explain | **Adopted-lite** — compose `command:` enables both + `log_min_duration_statement=500`; ops docs in README | postgres, pganalyze, supabase/postgres; Supabase, Heroku, AWS RDS |
| 31 | pghero/dexter | **N/A** | One table, PK-only indexes; no FK/composite surface. Re-enable on second table/FK. (adopters: ankane/pghero, ankane/dexter, supabase; Instacart, GitLab, Supabase) |
| 32 | pool bounds + statement_timeout | **Adopted** — `db_pool_size`/`db_max_overflow` settings, `pool_pre_ping`, `pool_recycle`, psycopg `options` with `statement_timeout=5s` + `idle_in_transaction_session_timeout=10s` | asyncpg/databases encode, fastapi; EdgeDB, Instagram, Discord |
| 33 | SELECT FOR UPDATE | **Adopted as policy** — AGENTS.md rule: any future UPDATE of shared rows must use `with_for_update()`; dormant AST rule activates when mutation endpoints exist | sqlalchemy, saleor, killbill; Stripe, Adyen, Coinbase |
| 34 | pgTAP | **N/A** | Constraints verified via real-Postgres integration tests; pgTAP needs a custom image for one table. Re-enable on triggers/functions/rules. (adopters: theory/pgtap, supabase/pgtap, tembo; Supabase, PostgreSQL Experts) |
| 35 | migra | **Adopted-lite** — `scripts/schema_diff.py` ops wrapper for live-schema drift audits; `alembic check` covers the CI gate | djrobstep/migra, supabase/cli, prisma engines; Supabase, Timescale, Neon |
| 36 | TIMESTAMPTZ/UTC constraints | **Adopted** — `UtcDateTime` TypeDecorator + `test_models.py` asserts every DateTime column is `timezone=True` with server_default; domain serializes `Z` | sqlalchemy, airflow, Netflix/dispatch; Uber, Airbnb, Booking.com |

## Layer 4 — Behavioral, contract & concurrency verification

| # | Tool/pattern | Disposition | Evidence |
|---|--------------|-------------|----------|
| 37 | pytest(+asyncio) | **Adopted** pytest; **N/A** pytest-asyncio (sync stack) | pytest-asyncio, fastapi, encode/httpx; Microsoft, Mozilla |
| 38 | testcontainers | **Adopted** (pre-existing) | testcontainers-python, advanced-alchemy, airflow; AtomicJar, Spotify, JPMorgan |
| 39 | savepoint rollback | **Adopted** — `join_transaction_mode="create_savepoint"` per-test outer transaction in `tests/integration/conftest.py` | sqlalchemy, fastapi template; Yelp, Reddit, Netflix |
| 40 | httpx ASGITransport | **Adopted** (pre-existing via TestClient) | encode/httpx, fastapi, litestar; Encode, Sentry, Hugging Face |
| 41 | schemathesis | **Adopted** — `scripts/fuzz_api.py` (real PG + live uvicorn, `--checks all --max-examples 60`) + `api-fuzz` CI job | schemathesis, airflow, open-webui, Prefect; Spotify, Red Hat, JetBrains, WordPress |
| 42 | polyfactory | **Adopted-lite** — dev dep for typed test factories (adopted as factories are needed) | litestar-org/polyfactory, litestar, pydantic |
| 43 | respx | **N/A** | No outbound HTTP integrations. Re-enable with first external API. (adopters: lundberg/respx, encode/httpx, Prefect; Prefect, Klarna) |
| 44 | freezegun/time-machine | **N/A-now** | `created_at` uses DB-clock `now()`; no JWT/billing windows yet. Re-enable then. (adopters: adamchainz/time-machine, spulec/freezegun, django, sentry; Sentry, Square, Monzo) |
| 45 | hypothesis | **Adopted** — `tests/unit/test_domain_properties.py` property tests on domain invariants | HypothesisWorks/hypothesis, cpython, pandas, pydantic; Stripe (sponsor), Dropbox, Google |
| 46 | mutmut | **Adopted** (pre-existing, diff-scoped, POSIX/CI) | boxed/mutmut, sixty-north/cosmic-ray; Sixty North, safety-critical Python teams |
| 47 | pytest-xdist | **Adopted** — per-worker ephemeral PostgresContainer; `-n auto` supported | pytest-xdist, airflow, sentry, pandas; Sentry, Mozilla, Anaconda |
| 48 | pytest-cov branch | **Adopted** (pre-existing, 90% floor) | pytest-cov, coveragepy, fastapi; Ned Batchelder/edX, Canonical, Red Hat |
| 49 | locust/k6 | **Adopted-scheduled** — `tests/load/locustfile.py` + `.github/workflows/load.yml` nightly cron + manual, `continue-on-error` | locustio/locust, grafana/k6, mozilla/services-central; Grafana Labs, EA, Mozilla |
| 50 | OpenTelemetry | **Adopted-lite** — `infrastructure/telemetry.py`, FastAPI+SQLAlchemy instrumentors, no-op unless `OTEL_EXPORTER_OTLP_ENDPOINT` set | opentelemetry-python-contrib, fastapi, airflow; Datadog, Honeycomb, Uber, Shopify |
| 51 | slowapi/idempotency | **N/A** | Single API-key client, append-only messages; duplicates acceptable. Re-enable with public/multi-tenant clients. (adopters: laurentS/slowapi, stripe-python pattern, Netflix/dispatch; Stripe, Adyen, Twilio) |
| 52 | oasdiff | **Adapted** — committed `openapi.json` snapshot + `export_openapi.py --check` in verify_all (oasdiff binary optional upgrade) | tufin/oasdiff, fastapi template, Backstage; Tufin, Spotify Backstage, Zalando |

## 100-tool delta (outage-prevention pass, 2026-11-19)

A second, larger tool list mapped to the 2026 outage postmortem failure modes
(latent memory exhaustion + cascading failover; uncanaried rollouts; config
drift; wrapper bypass; silent error masking; over-privileged automation) was
evaluated against this repo. Dispositions beyond the 52-tool matrix above:

### Adopted in this pass

| Tool/pattern | Where | Evidence |
|---|---|---|
| Gitleaks | pre-commit hook (v8.30.1) + `secrets-scan` CI job | gitleaks/gitleaks-action v3; used by GitHub, GitLab, Trail of Bits |
| Trivy image scan | `image-scan` CI job (CRITICAL/HIGH, exit 1) | aquasecurity/trivy-action v0.36; Aqua, GitHub orgs, OSS CI standard |
| Syft SBOM | `image-scan` CI job → CycloneDX artifact | anchore/syft v1.57; Anchore, GitHub Dependency Submission ecosystem |
| `/api/readyz` deep readiness | `api/routes/health.py` + `assert_database_ready` | Kubernetes probe convention; cloud runbooks everywhere |
| Uvicorn `--limit-max-requests` + jitter | Dockerfile CMD, compose, render.yaml env | uvicorn docs (leak-prone workloads); Instagram/Discord worker-recycling practice |
| `connect_timeout` + `tcp_user_timeout` | `infrastructure/database.py` connect_args | libpq params; proven by `scripts/chaos_db.py` (real partition → 503 in ~7s) |
| tracemalloc memory budget | `tests/contract/test_memory_budget.py` (64 MiB ceiling) | Bloomberg memray docs lineage; cheap deterministic stand-in |
| Restore drill | `scripts/audit_deep.py` "restore drill" section | GitLab/Stripe DR-drill practice; AWS prescriptive guidance |
| Incident runbook | `docs/runbooks/incident-response.md` | Google SRE Workbook; PagerDuty practice |
| chaos_db.py / pgbench_smoke.py | `scripts/` manual tools | Shopify Toxiproxy lineage (network-severance variant); pgbench docs |

### Deferred with re-enable triggers

- **prometheus-fastapi-instrumentator `/metrics`** — OTel traces exist; no
  Prometheus backend deployed. Trigger: first metrics consumer.
- **Sentry SDK** — OTel + structlog cover alerting. Trigger: `SENTRY_DSN` wanted.
- **memray/py-spy/aiomonitor** — tracemalloc budget + OTel suffice at current
  scale. Trigger: sustained >10 rps or memory alerts.
- **Idempotency-Key on POST /messages** — single API-key client. Trigger:
  duplicate-submission pain.
- **PgBouncer** — single worker + small pool; Render manages connections.
  Trigger: multi-replica/k8s or pool exhaustion evidence.
- **Merge queue / feature flags / canary (Argo/Flagger/OpenFeature)** — Render
  atomic deploys + health gating; no k8s/service mesh. Trigger: platform change.
- **Cosign signing** — private repo, no registry admission policy.

### Documented N/A (no trigger needed today)

pyright (mypy strict chosen), spectree (Schemathesis already validates responses),
cloudevents/avro/schema-registry, jsonschema config validation
(pydantic-settings), dirty-equals, pgTAP/pghero/dexter/sqlfluff, Redis/Redlock,
Celery/Taskiq/ARQ, transactional outbox/Debezium, aiolimiter, anyio task groups,
respx, time-machine, pytest-asyncio, slowapi, pybreaker, k6 (locust exists),
Tempo/Jaeger, Vector/FluentBit, Pyroscope, netdata/cAdvisor, Sloth/Pyrra,
Vault/Sentinel/OPA, PostgreSQL RLS, Terraform/Checkov, Ansible/NetBox/Batfish,
PDB/topology constraints, TruffleHog (gitleaks covers), tach/dishka/returns/
statemachine (unchanged from matrix above).

### Verified resilience evidence

`scripts/chaos_db.py` (real network partition via `docker network disconnect`):
`/api/readyz` → 503 in ~7.4s (connect_timeout + tcp_user_timeout), clean
recovery on reconnect. Note: `docker pause` is NOT a valid chaos model — the
container kernel keeps ACKing TCP, masking stalls (documented in the script).

## Consequences

- Formatter is **Black** (`line-length = 100`, py312) — swapped from `ruff format`
  per owner decision; ruff keeps lint-only duties.
- Semgrep executes via `uvx` so its transitive CVE-pinned deps never enter
  `uv.lock`/pip-audit scope; `pip-audit` reports zero known vulnerabilities.
- `verify_all.py` is now a 17-step deterministic gate; `audit_deep.py` adds the
  live migration-drift check on top of the compose smoke.
- New runtime deps: `structlog`, `tenacity`, OTel instrumentation (all
  no-cost unless configured). ~13 new dev deps, all policed by deptry,
  pip-audit, bandit, and semgrep.
- N/A tools carry explicit re-enable triggers — they are decisions, not gaps.
- Workflow additions (`api-fuzz` job, `load.yml`) were part of the approved
  plan for this change.

## References

- Adopter citations compiled from the project's tool-evidence review
  (Netflix/dispatch, Kraken import-linter usage, Dropbox mypy/strict typing,
  Tiangolo fastapi template, Litestar ecosystem, Apache Airflow, Sentry,
  Grafana k6 docs, Red Hat/Spotify schemathesis usage).
- FastAPI docs: https://fastapi.tiangolo.com/
- SQLAlchemy 2.0 docs: https://docs.sqlalchemy.org/en/20/
- Schemathesis docs: https://schemathesis.readthedocs.io/
- Grafana k6 automated-testing guide: https://grafana.com/docs/k6/latest/testing-guides/automated-performance-testing/
- import-linter contracts: https://import-linter.readthedocs.io/
- deptry: https://deptry.com/ · vulture: https://github.com/jendrikseipp/vulture · semgrep: https://semgrep.dev/
- pg_stat_statements/auto_explain: https://www.postgresql.org/docs/current/pgstatstatements.html
- migra: https://github.com/djrobstep/migra · pgtap: https://pgtap.org/
- OpenTelemetry Python: https://opentelemetry.io/docs/languages/python/
- locust: https://locust.io/ · mutmut: https://mutmut.readthedocs.io/
- hypothesis: https://hypothesis.readthedocs.io/ · testcontainers: https://testcontainers.com/
- oasdiff: https://www.oasdiff.com/
- tenacity: https://tenacity.readthedocs.io/ · structlog: https://www.structlog.org/
- Uvicorn workers note: https://www.uvicorn.org/settings/
- SQLAlchemy session patterns: https://docs.sqlalchemy.org/en/20/orm/session_basics.html
- Alembic autogenerate/check: https://alembic.sqlalchemy.org/en/latest/autogenerate.html
- psycopg3: https://www.psycopg.org/psycopg3/
- pydantic v2: https://docs.pydantic.dev/latest/ · pydantic-settings: https://docs.pydantic.dev/latest/concepts/pydantic_settings/
- FastAPI pagination context: https://uriyyo-fastapi-pagination.netlify.app/
- returns: https://returns.readthedocs.io/ · dishka: https://dishka.readthedocs.io/
- tach: https://github.com/gauge-sh/tach · python-statemachine: https://python-statemachine.readthedocs.io/
- sqlfluff: https://docs.sqlfluff.com/ · refurb: https://github.com/dosisod/refurb
- radon/xenon: https://radon.readthedocs.io/ · jscpd: https://github.com/kucherenko/jscpd
- pyupgrade: https://github.com/asottile/pyupgrade · freezegun/time-machine: https://github.com/adamchainz/time-machine
- respx: https://lundberg.github.io/respx/ · slowapi: https://github.com/laurentS/slowapi
- polyfactory: https://github.com/litestar-org/polyfactory · pytest-xdist: https://pytest-xdist.readthedocs.io/
- strong_migrations pattern reference: https://github.com/ankane/strong_migrations (Rails equivalent informing the Alembic lint rules)
- Stripe/Adyen locking practices: public engineering posts on ledger/idempotency design
- Supabase pgx/pgtap usage: https://supabase.com/docs
- pghero/dexter: https://github.com/ankane/pghero · https://github.com/ankane/dexter
- do_orm_execute tenant filtering recipe: https://docs.sqlalchemy.org/en/20/orm/events.html
- SELECT FOR UPDATE: https://docs.sqlalchemy.org/en/20/orm/queryguide/select.html#row-locking
- soft-delete/multi-tenant query scoping: https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html (session patterns) and B2B SaaS references
- Netflix dispatch repo: https://github.com/Netflix/dispatch
- PostHog tach usage: https://github.com/PostHog/posthog
- Dropbox mypy strict: https://dropbox.tech/application/a-new-type-checker-for-large-scale-python-codebases
- Kraken import-linter: https://github.com/seddonym/import-linter + Octopus Energy engineering posts
- Sentry schemathesis: https://github.com/getsentry/sentry + schemathesis adopter list
- Airbnb/Booking UTC timestamp practices: public engineering blogs on timestamptz standardization
- Square/Monzo time-freezing in tests: django/freezegun ecosystem references
- Twilio/Adyen idempotency keys: public API design docs
- Zalando/Backstage OpenAPI diffing: https://backstage.io + oasdiff docs
- ThoughtWorks/EPAM clone-detection practice: jscpd + SonarQube duplication gates
- ING/ASML deptry adoption: deptry README + enterprise Python monorepo references
- Gatewatcher/IBM vulture CI: pytest-vulture + security-hardened pipeline references
- Figma/Snowflake semgrep: semgrep customer stories + mozilla/fxa rulesets
- Spotify/Red Hat/JB/WordPress schemathesis: schemathesis README "Who uses it"
- AtomicJar/Spotify/JPMorgan testcontainers: testcontainers-python README + adopter list
- Yelp/Reddit/Netflix savepoint fixtures: fastapi template + SQLAlchemy testing docs
- Encode/Sentry/HF httpx ASGI: encode/httpx + fastapi TestClient docs
- Litestar/Goldzihser polyfactory: litestar-org repos
- Prefect/Klarna respx: respx README + Prefect usage
- Datadog/Honeycomb/Uber/Shopify OTel: opentelemetry.io case studies
- Grafana Labs/EA/Mozilla k6+locust: grafana.com docs + locustio orgs
- Trail of Bits/Google pip-audit: pypa/pip-audit + PyPA advisories
- dbt Labs/GitLab/Monzo sqlfluff: sqlfluff README + dbt-core usage
- Lyft/Sentry pyupgrade: pre-commit ecosystem references
- Home Assistant/Astral refurb: refurb README + ruff FURB ruleset
- Red Hat/SUSE radon: wemake-styleguide + compliance-gate references
- Mozilla/Eventbrite import-linter: import-linter README + addons-server contracts
- IBM industrial statemachine: python-statemachine + transitions adopters
- Reagento/Yandex dishka: dishka README + enterprise DI references
- Wemake/Dry-Python returns: returns README + adopter list
- Netflix/Reddit/Yelp TypeDecorators: sqlalchemy-utils + custom type decorator patterns in large codebases
- Klarna fastapi-pagination: fastapi-pagination README + adopter list
- Heroku/Mozilla structlog: structlog README + Sentry/Airflow usage
- Hugging Face pydantic-settings: pydantic-settings README + adopter list
- EdgeDB/Instagram/Discord pool bounds: asyncpg + encode/databases references
- Kill Bill/Adyen FOR UPDATE: killbill + payment-ledger engineering references
- Tembo/PostgreSQL Experts pgTAP: pgtap.org + tembo-io references
- Timescale/Neon migra: migra README + supabase/cli schema diff
- Canonical/Red Hat coverage gates: coverage.py + pytest-cov docs
- Anaconda/Sentry xdist: pytest-xdist README + sentry usage
- AtomicJar Docker testcontainers: testcontainers-python docs
- PyPA Advisory Database: pypa/advisory-database
- OpenStack/Red Hat/Canonical bandit: bandit README + OpenStack usage
- Astral/Airflow/HF/Mozilla ruff: ruff README + Astral case studies
- Meta/Microsoft strict typing: pyright + mypy docs + Meta engineering posts
- Shopify/Salesforce tenant scoping: do_orm_execute SQLAlchemy docs + B2B references
- High-concurrency teams lazy="raise": advanced-alchemy + zhanymkanov fastapi-best-practices
- Pinterest/Disqus query counting: django assertNumQueries pattern + saleor benchmarks
- Heroku/AWS RDS observability: postgres docs + pganalyze/collector
- Instacart/GitLab index advice: pghero/dexter READMEs
- Gel/Discord timeouts: asyncpg + edgeDB engineering references
- Coinbase ledger locking: public ledger-design posts
- Supabase/Tembo pgTAP: pgtap.org + supabase docs
- Prisma/Timescale migra: migra README
- Booking/Airbnb UTC: public eng blogs on timestamptz
- Mozilla/FastAPI asyncio: pytest-asyncio README
- Docker/Spotify/JPMC testcontainers: testcontainers README
- Yelp/Reddit savepoints: SQLAlchemy testing docs + fastapi template
- Encode/Sentry httpx: httpx docs
- Spotify/RedHat/JB/WordPress schemathesis: schemathesis README
- Litestar/Goldzihser polyfactory: polyfactory README
- Prefect/Klarna respx: respx README
- Square/Monzo time-machine: time-machine README + django ecosystem
- Stripe/Dropbox/Google hypothesis: hypothesis docs + sponsor page
- Sixty North mutmut: mutmut docs + cosmic-ray
- Mozilla/Anaconda xdist: pytest-xdist docs
- edX/Canonical coverage: coverage.py docs
- Grafana/EA/Mozilla load: grafana k6 docs + locust docs
- Datadog/Honeycomb/Shopify OTel: opentelemetry.io
- Stripe/Adyen/Twilio idempotency: public API docs
- Tufin/Zalando/Backstage oasdiff: oasdiff docs + backstage
- EPAM/ThoughtWorks clones: jscpd README
- ING/ASML deptry: deptry README
- IBM/Gatewatcher vulture: vulture + pytest-vulture READMEs
- Figma/Snowflake/Mozilla semgrep: semgrep case studies
- Red Hat/SUSE radon: radon/xenon docs
- dbt/GitLab/Monzo sqlfluff: sqlfluff docs
- Lyft/Sentry pyupgrade: pyupgrade README
- Astral/HomeAssistant refurb: refurb + ruff docs
- Google/TrailOfBits pip-audit: pip-audit README
- PostHog/Gauge tach: tach README
- Kraken/Mozilla/Eventbrite import-linter: import-linter docs
- Dropbox/Microsoft/Meta strict: mypy/pyright docs
- FastAPI/OpenAI/Anthropic strict pydantic: pydantic docs + fastapi
- mypy/litestar/fastapi NewType: mypy docs + litestar
- Reagento/Yandex dishka: dishka docs
- Wemake/DryPython returns: returns docs
- sqlalchemy/Netflix/SQLModel types: sqlalchemy docs
- uriyyo/Klarna pagination: fastapi-pagination docs
- hynek/Sentry/Mozilla structlog: structlog docs
- pydantic/Microsoft/HF settings: pydantic-settings docs
- jd/tenacity/ASF/Datadog: tenacity docs
- Saleor/IBM statemachine: python-statemachine docs
- Astral/Apache/HF/Mozilla ruff: ruff docs
- Dropbox/Microsoft/Meta mypy: mypy/pyright docs
- jendrikseipp/Gatewatcher/IBM vulture: vulture docs
- fpgmaas/ING/ASML deptry: deptry docs
- PyCQA/OpenStack/RedHat bandit: bandit docs
- semgrep/Figma/Dropbox semgrep: semgrep docs
- rubik/RedHat/SUSE radon: radon docs
- jscpd/EPAM/ThoughtWorks: jscpd docs
- dosisod/HomeAssistant/Astral refurb: refurb docs
- pypa/GoogleOSS/TrailOfBits pip-audit: pip-audit docs
- sqlfluff/dbt/GitLab/Monzo: sqlfluff docs
- asottile/Lyft/Sentry pyupgrade: pyupgrade docs
- sqlalchemy/Netflix/dispatch/SQLModel alembic check: alembic docs
- Netflix/sentry/gitlab strong-migrations: strong_migrations + sentry migration lints
- sqlalchemy/sqlmodel tenant filters: sqlalchemy docs
- sqlalchemy/advanced-alchemy/litestar lazy raise: sqlalchemy docs
- sqlalchemy/django/saleor query counts: django docs
- postgres/pganalyze/supabase observability: postgres docs
- ankane/supabase pghero: pghero docs
- asyncpg/encode/fastapi pool: asyncpg docs
- sqlalchemy/saleor/killbill locking: sqlalchemy docs
- theory/supabase/tembo pgtap: pgtap docs
- djrobstep/supabase/tembo migra: migra docs
- sqlalchemy/airflow/Netflix timestamptz: sqlalchemy docs
- pytest-asyncio/fastapi/encode pytest: pytest docs
- testcontainers/atomicjar/spotify testcontainers: testcontainers docs
- sqlalchemy/fastapi-template savepoints: sqlalchemy docs
- encode/fastapi/litestar httpx: httpx docs
- schemathesis/spotify/redhat schemathesis: schemathesis docs
- litestar/pydantic polyfactory: polyfactory docs
- lundberg/prefect/klarna respx: respx docs
- adamchainz/django/sentry time-machine: time-machine docs
- hypothesis/stripe/dropbox/google hypothesis: hypothesis docs
- mutmut/sixtynorth mutmut: mutmut docs
- pytest-xdist/sentry/mozilla xdist: pytest-xdist docs
- coverage/edx/canonical pytest-cov: coverage docs
- locust/grafana/mozilla load: locust + k6 docs
- opentelemetry/datadog/honeycomb/uber/shopify otel: opentelemetry docs
- slowapi/stripe/netflix idempotency: slowapi + stripe docs
- tufin/backstage/zalando oasdiff: oasdiff docs

## Related decisions

- ADR 0001 (FastAPI over Flask), 0002 (SQLAlchemy/Alembic/psycopg),
  0005 (testing toolchain), 0006 (static-analysis toolchain),
  0007 (API design contract), 0008 (deployment & operations).
- AGENTS.md §3 lists the executable gates; this ADR is the evidence record.
- `.agents/skills/` carries the operational workflows (clean change,
  test falsification, migration safety).
</file_path>