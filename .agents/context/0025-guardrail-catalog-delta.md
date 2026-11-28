# ADR 0025: Guardrail Catalog Delta (200-item reference list)

## Status

Accepted — 2026-11.

## Context

A 200-item catalog of guardrail tools and practices was evaluated for
adoption (ESLint plugins, bundlers, MUI, TanStack, Jest/RTL/Cypress,
Lighthouse, Storybook, feature flags, CSS frameworks, plus backend,
security, CI/CD, observability, and release-safety items). ~85% of the
catalog targets JavaScript/frontend stacks and is N/A for this
Python/FastAPI backend. ADR 0009 already dispositioned a 52-tool
backend-relevant stack with adopter evidence; this ADR records the delta
— which catalog items are already covered, which are genuinely new, and
which are rejected with re-enable triggers — so future agents stop
re-suggesting covered or inapplicable tools.

The living record of *effectiveness* (what each gate actually caught) is
`docs/guardrail-effectiveness.md`, updated whenever a gate fires.

## Disposition summary

### Already adopted (no action)

| Catalog area | Repo equivalent |
|---|---|
| Type checking (#11–16, #137) | mypy `--strict` + pydantic plugin over src/alembic/tests/scripts |
| Lint/format (#1–10) | ruff (E,F,W,I,UP,B,SIM,RUF,S,C90,PT,T20,DTZ,FAST,FURB) + black |
| Dead code / deps (#15–16, #101) | vulture, deptry, pip-audit |
| Security scanning (#103–110) | bandit, semgrep (6 surgical rules), gitleaks (pre-commit + CI), Trivy image scan, Syft SBOM |
| Boundary enforcement (#141–145-adjacent) | import-linter contracts + `check_architecture.py` AST gate |
| Duplication (#19-adjacent) | pylint `duplicate-code` in verify_all (jscpd equivalent) |
| Testing (#61–80 backend subset) | pytest + pytest-xdist + testcontainers + coverage.py ≥90% branch; schemathesis fuzz; mutmut; hypothesis/polyfactory (declared; direct use pending — see gaps) |
| Load/perf (#81–90, #90) | locust nightly (`load.yml`), pgbench_smoke, memory-budget contract test |
| Observability (#91–100) | OpenTelemetry no-op instrumentation (`telemetry.py`); structlog + request-id middleware |
| API contract (#139–140) | OpenAPI snapshot (`export_openapi.py --check`), Pydantic strict schemas, error envelope contract tests |
| DB guardrails (#131–136) | Alembic-only DDL, migration lint, single-migration gate, drift check, pool/timeout budgets, query-count fixture |
| CI/CD hygiene (#111–120) | SHA-pinned actions, zizmor, `persist-credentials: false`, least-privilege permissions, pre-commit hooks |
| Release/ops safety (#191–200) | `/api/readyz`, uvicorn request recycling, backup→wipe→restore drill in `audit_deep.py`, incident runbook, ADR/AGENTS.md discipline |
| Agent workflow (#171–180) | AGENTS.md constitution, `.agents/skills/` (clean-backend-change, migration-safety, test-falsification, ci-gates) |

### Genuinely new — adopted as gaps close

| Gap | Catalog ref | Disposition |
|---|---|---|
| Dependency-update automation | #117–118 | **Adopt** Dependabot (`uv`, `github-actions`, `docker` ecosystems). Renovate rejected — Dependabot is native and sufficient for one repo. |
| Patch/diff coverage | coverage pattern | **Adopt** diff-cover PR gate; informational baseline first, then ~80% on changed lines. Global 90% floor unchanged. |
| OpenAPI breaking-change detection | #139 | **Adopt** oasdiff `breaking` vs `main` on PRs (upgrades ADR 0009 row 52 from adapted to gated). ERR-level blocks; WARN reported. |
| Dockerfile lint | container guardrails | **Adopt** hadolint CI job. |
| Schemathesis stateful/schema warnings | #71–80 | **Fix** — OpenAPI `links` for offers/contacts path-param ops; align 3 over-strict schemas. |
| Scheduled full mutation run | #98 | **Adopt** weekly mutmut job (absolute score tracking; diff-scoped gate unchanged). |
| Workflow hygiene | #112, #150 | **Adopt** `concurrency` + `timeout-minutes`; `.editorconfig`. |
| Image tag pinning | #119–120 | **Adopt** compose minor pin + evaluate digest pin; Dependabot `docker` proposes bumps. |
| OpenSSF Scorecard | supply-chain | **Rejected** — repo is private; Scorecard checks require public visibility to be meaningful |
| Property tests on domain normalizers | #71 | **Adopt** hypothesis tests for `domain/validation.py`, `job_filters.py`, `matching*.py` — deps already declared; alternative is dropping the pins. |

### Rejected — N/A with re-enable trigger

| Item | Why N/A | Re-enable when |
|---|---|---|
| All JS/TS tooling (~170 items: ESLint plugins, bundlers, MUI, TanStack, Jest/RTL, Cypress, Lighthouse, Storybook, feature flags, CSS frameworks, GraphQL clients) | Python/FastAPI backend; frontend lives in the separate `career-hub` repo | Never here — belongs to career-hub's own catalog pass |
| GraphQL (#59–60, #140) | REST + OpenAPI contract is frozen (ADR 0007) | A second consumer needing graph queries |
| Tenancy, soft-delete, state machines (#27, #34-adjacent) | Single-tenant append-only API (ADR 0009) | Multi-tenancy or workflow entities |
| Rate limiting, idempotency keys, slowapi (#51) | Single API-key client; dedup already on natural keys | Public/multi-client exposure |
| sqlfluff, pgtap, pghero, migra (#23, #31, #34, #35) | No raw SQL artifacts; one-table schema; `alembic check` covers drift | Raw `.sql` migrations, triggers/functions, second table with FKs |
| tach (#2) | import-linter + AST gate cover the 4-layer boundary | `domain/` splits into sub-packages needing per-module public interfaces |
| dishka/punq DI (#5), returns Result (#6), respx (#43), freezegun/time-machine (#44), pytest-asyncio (#37) | FastAPI Depends suffices; sync stack; no fallible pure ops/outbound HTTP/clock windows yet | Documented triggers per ADR 0009 rows |
| k6 (#90) | locust adopted instead (ADR 0009 row 49) | locust shows a ceiling k6 handles better |
| Sentry/Datadog/New Relic/LogRocket/Bugsnag/Rollbar/Grafana Faro (#91–100) | OTel traces + structlog cover observability; SaaS error trackers need account/DSN decisions | Owner chooses an error-tracking vendor |
| commitlint, semantic-release, publint, pkg-pr-new (#35–37, #39–40) | Package is not published (pip-audit: "not on PyPI"); history is already conventional-style | First PyPI/npm publish |
| Renovate (#117) | Dependabot chosen instead | Dependabot uv support proves insufficient |
| TypeDoc/Docusaurus/VitePress/MDX docs sites (#164–170) | ADRs + AGENTS.md + runbooks suffice at this scale | Docs outgrow markdown-in-repo |
| WCAG/i18n/Intl/CSS-logical-properties (#151–160) | Backend returns locale-keyed labels; rendering is career-hub's concern | N/A here |
| jscodeshift/ts-morph/comby/EditorConfig-for-TS (#141–150) | Python AST tooling is `check_architecture.py` + ruff; `.editorconfig` adopted separately | N/A |

## Consequences

- Phase-0 deliverables: `docs/guardrail-effectiveness.md` (living scorecard)
  and this ADR. The scorecard's "Known gaps" section mirrors the
  "genuinely new" table above — close gaps by landing the gate AND
  recording its first catch in the scorecard.
- Every future tool suggestion for this repo should be checked against
  this ADR and ADR 0009 before implementation; if neither covers it,
  add a row here with evidence (≥3 adopters) per the ADR 0009 standard.
