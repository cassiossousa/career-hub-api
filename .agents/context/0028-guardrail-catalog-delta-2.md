# ADR 0028: Guardrail Catalog Delta 2 (105-item FastAPI/PostgreSQL list)

## Status

Accepted — 2026-11.

## Context

A second external tool list (105 items across PostgreSQL/SQLAlchemy
forensics, async/concurrency resilience, API contract hardening,
complexity/hygiene, test determinism, profiling/telemetry, and
supply-chain/release hygiene) was evaluated against this repo. ADR 0009
and ADR 0025 already dispositioned most of the underlying tools; this ADR
records the delta so future agents stop re-suggesting covered items, and
records the small set of genuinely-new adoptions landed with this change.

The living record of *effectiveness* remains
`docs/guardrail-effectiveness.md`.

## Adopted in this pass

| Item | What landed | Evidence |
|---|---|---|
| pytest-randomly (#61) | dev dep + CI `test-shuffle` job (unit+contract, random order). `verify_all.py`/`verify_pre_push.py` pin `-p no:randomly` so deterministic gates keep fixed order | pytest-randomly; order-dependence is a real flake class (Sentry/Mozilla test-suite practice) |
| FK-index invariant (#3–4 partial) | `tests/unit/infrastructure/test_model_indexes.py` asserts every `ForeignKey` column is covered by PK/unique/leading index column over `Base.metadata` — the deterministic core of pghero/dexter's missing-index finding. **First catch: `applications.portfolio_id` was unindexed** → `ix_applications_portfolio_id` added to the model + pending migration `0008_profile_facts` (single-migration gate allowed folding it in) | pghero/dexter adopters: Instacart, GitLab, Supabase; sqlalchemy `Index` metadata |
| Extended pylint checkers (#54) | verify_all module-length step now also enables `arguments-differ`, `arguments-renamed`, `signature-differs`, `inconsistent-return-statements`, `unnecessary-pass`, `too-many-branches`, `too-many-statements` — all clean at adoption | pylint design checkers; complements ruff C90/mccabe |
| Ruff family expansion (#46–60 partial) | `select` += `A C4 ERA FLY G ICN INT ISC LOG PIE Q RET RSE SLF SLOT TD TID YTT` — every family ran clean or was fixed in the same change (C416×2, RET504, ISC001×4, A002 `format`→`export_format` alias, LOG004 `exc_info=exc`). `ERA001` now enforces the AGENTS ban on commented-out code | ruff rule families; fixes verified by verify_all |
| Hypothesis property tests (#74 gap closure) | ADR 0025 adopted hypothesis for `validation.py` only; extended to `job_filters.py` (precedence-chain invariants), `job_classification.py` (determinism/ASCII-case/title-precedence), and new `test_matching_text.py` (token subset/length/stopword/case invariants). **First run caught a strategy bug** (blank `PortfolioFilters.locations` rejected — filtered in the strategy) | HypothesisWorks/hypothesis; Stripe/Dropbox/Google usage per ADR 0009 |

## Evaluated and deferred (with triggers)

| Item(s) | Why deferred | Re-enable when |
|---|---|---|
| pylint `too-many-arguments`/`too-many-locals`/`too-many-return-statements` (#54) | 13 violations at pylint defaults, concentrated in FastAPI query-param handlers (jobs list: 12 params) and deterministic parsers where early returns are clearest. Refactoring now is churn without signal | A function genuinely crosses readability limits; revisit with per-function pragmas then |
| ruff `ARG` (#—) | 19 hits, mostly framework-mandated signatures (FastAPI `request`/`exc`, pytest fixture params, MockTransport lambdas) | Framework seams get explicit ignore conventions |
| ruff `TRY`/`EM`/`COM`/`TCH`/`PERF` | 192/185/569/237/11 violations — wholesale style migration, not gate signal | Dedicated style-sprint decision |
| time-machine/freezegun (#71) | followUp due/upcoming filters already tested with far-past/far-future fixtures; exact-boundary tests still race the DB clock (`server_default now()`) | A wall-clock-dependent flake or JWT/billing window appears |
| pgBadger/pg_activity/pgstattuple (#5–7) | Manual ops tools; no gate value at current scale | Log/lock analysis becomes recurring pain |
| pghero/dexter full (#3–4) | FK-index test covers the core finding; unused-index/duplicate detection stays manual | Second look when table count or write volume grows |
| pip-licenses (#97) | Private single-maintainer app; no compliance policy | First external distribution |
| Toxiproxy latency/bandwidth (#28) | `chaos_db.py` covers network severance; latency injection is a different fault model | Chaos testing expands beyond partition |
| Pact (#44) | Single known consumer lives in the career-hub repo | A second API consumer appears |
| aiomonitor/memray/py-spy/Scalene/viztracer/cProfile/pytest-memray (#17, 76–82) | Deferred bucket per ADR 0009 (tracemalloc 64 MiB budget adopted instead) | >10 rps sustained or memory alerts |
| prometheus-fastapi-instrumentator/Sentry/Grafana/Jaeger/Tempo (#84–89) | Deferred per ADR 0025 — OTel no-op + structlog cover observability | Metrics consumer / vendor decision |
| PgBouncer (#15) | Deferred per ADR 0009 — Render manages connections | Multi-replica/k8s or pool exhaustion evidence |
| Cosign (#96) | Deferred per ADR 0009 — private repo | Registry admission policy exists |
| `just`/`lefthook`/`act` (#103–105) | Convenience tooling; pre-commit + verify_pre_push already cover the hook surface | Developer-experience complaint |

## Covered by existing equivalent (no new tool)

| Item(s) | Equivalent |
|---|---|
| respx/VCR.py (#68–69) | `httpx.MockTransport` injected via `PoliteHttpClient(transport=...)` |
| tach/pydeps (#51–52) | import-linter contracts + `check_architecture.py` |
| sqlacodegen (#12) | `alembic check` drift gate |
| sqitch (#9) | Alembic sole DDL authority |
| sqlalchemy-utils (#13) | `UtcDateTime` TypeDecorator |
| sqlfluff/pgTAP (#10–11) | No raw SQL artifacts; ADR 0009 re-enable triggers stand |
| migra (#8) | `scripts/schema_diff.py` + `alembic check` |
| psycopg (#14) | `psycopg[binary]` already the driver |
| pg_stat_statements/auto_explain (#1–2) | Enabled in compose `command:` (ADR 0009 row 30) |
| tenacity (#18) | `retry_read` on repository reads |
| oasdiff (#31) | CI `openapi-diff` job (checksum-verified binary) |
| radon/xenon (#46–47) | ruff `C90` max-complexity=10 + pylint gates |
| refurb/pyupgrade/flake8-simplify/pytest-style/yesqa/jscpd (#49–50, 55–60) | ruff `FURB`/`UP`/`SIM`/`PT`/`RUF100` + pylint `duplicate-code` |
| Hurl (#45) | Schemathesis superset for this API |
| datamodel-code-generator/jsonschema (#33, 43) | Pydantic strict schemas are the source of truth |
| orjson/msgspec (#41–42) | No performance evidence; FastAPI default JSON |
| python-multipart (#40) | No upload endpoints (verified: no `UploadFile`/`Form`) |
| PyJWT/authlib/pwdlib/passlib (#37–39) | Bearer API key only; trigger = real user auth |
| dirty-equals/inline-snapshot/syrupy (#34–36) | ADR 0025 N/A; AGENTS bans tautological snapshot tests |
| factory_boy (#73) | Hand-rolled deterministic builders in `tests/support/fakes/builders.py` |
| k6 (#75) | locust adopted (ADR 0009 row 49) |
| Celery/Taskiq/ARQ/Dramatiq (#24–27) | `ingestion_worker` module + Render cron; sync stack |
| Redis/fakeredis/aiolimiter/slowapi/aiobreaker (#19–23) | Single API-key client, sync stack (ADR 0025) |
| anyio (#16) | Sync stack — no asyncio code paths |
| Toxiproxy/Chaos Mesh/Litmus (#28–30) | `chaos_db.py`; no k8s on Render |
| memray bucket / tracemalloc (#76–82) | `test_memory_budget.py` 64 MiB tracemalloc ceiling |
| structlog/loguru (#86–87) | structlog adopted; loguru rejected (duplicate) |
| psql/pg_dump/pg_restore (#90) | `audit_deep.py` restore drill + backup/restore scripts |
| Hadolint/Checkov/Trivy/Syft/Grype (#91–95) | hadolint + Trivy + Syft CI jobs; Checkov N/A (no IaC), Grype redundant with Trivy |
| gitleaks/TruffleHog/detect-secrets (#93–94) | gitleaks pre-commit + CI |
| commitlint/git-cliff (#98–99) | Package unpublished (ADR 0025) |
| git bisect/worktree (#100–101) | Developer practices, not gates |
| pytest-xdist/timeout/cov/mocking/VCR/testmon/rerunfailures/repeat (#62–67) | pytest-xdist + pytest-timeout + coverage.py adopted; unittest.mock + MockTransport suffice; rerunfailures would mask flakes |
| wily/pydeps/griffe (#48, 52–53) | Covered above / unpublished package |
| dirty-equals (#34) | ADR 0025 N/A |

## Rejected — duplicate of an existing gate

- **polyfactory (#72)**: dep removed — `tests/support/fakes/builders.py`
  provides deterministic hand-rolled factories; random generation conflicts
  with the determinism culture. Re-add only if a real randomized-fixture
  need appears.
- **time-machine (#71)**: dep removed — see deferred table.

## Consequences

- One new runtime-affecting artifact: `ix_applications_portfolio_id`
  (additive index, folded into pending migration `0008_profile_facts`
  because the single-migration gate permits only one unmerged revision).
- `pyproject.toml` ruff `select` grew by 18 zero-violation families; six
  real lint violations were fixed in the same change (all behavior-
  preserving; `format` query param preserved via `alias=`).
- `services/matching.py` lost a dead `baseline` parameter on
  `_best_portfolio_locale` (found by the new ruff `ARG` evaluation).
- CI gained the `test-shuffle` job; `verify_all.py` remains the
  deterministic 18-step gate (`-p no:randomly` pinned in its pytest step).
- Every disposition above cites the covering ADR 0009/0025 row or names an
  explicit re-enable trigger — same standard as prior catalog passes.
