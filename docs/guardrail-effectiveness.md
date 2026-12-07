# Guardrail Effectiveness Scorecard

Living record of whether the repo's gates actually catch real defects.
Decisions about *which* tools to adopt live in `.agents/context/` (0009 evaluated
the original stack, 0025 dispositions the 200-item catalog delta); this file
records *what they caught*.

- `last-reviewed: 2026-12-03`
- Gate locations: `verify_all.py` step numbers, CI job names in
  `.github/workflows/`, or script paths under `scripts/`.

## How to update

When a gate catches a real defect (CI failure that required a code fix, a
fuzz finding, a mutation survivor that revealed a weak test), add or update
its row **in the same PR** and bump `last-reviewed`. Use honest evidence:
commit SHAs, CI run URLs, or "clean — N runs, 0 findings". A gate with no
recorded catch is Tier B ("awaiting first catch"), not proof of value.

## Tier A — incident-backed

| Gate | Location | Evidence |
|------|----------|----------|
| Schemathesis (`fuzz_api.py`, `api-fuzz` CI job) | CI `api-fuzz`; `scripts/fuzz_api.py` | Caught 3 real defects on pre-existing endpoints (CI run 45292755929 + local repro): `GET /api/jobs?tag=` → `IndexError`→500 via empty `clean_tags` result; `GET /api/calendar.ics?to=0.5` → 200 accepting a unix timestamp Pydantic coerced before ISO validation; `GET /api/export/applications?format=csv` → undocumented `text/csv` content-type (ST105). Fixed in `19dd7fe` with regression tests. Second catch (CI run 46189013807): `POST /api/match/rank` with `jobIds=[2**63]` → unbounded `JsonInt` list items overflowed Postgres BIGINT → 500 (ST101); fixed by bounding items via `JsonId` (`ge=1, le=ID_MAX`) so the schema emits real `minimum`/`maximum` and rejects with 422.  Third catch (CI run 46197868399): flaky ST302 false positive — `DELETE /api/contacts/{id}` cascade-removes the `application_contacts` link (ADR 0018), so a later detach correctly 404s; Schemathesis cannot observe cross-endpoint cascades. Accepted via committed `schemathesis-baseline.json` wired into `fuzz_api.py --baseline` (triage new hits with `--baseline-update`, never `--baseline-prune` — random seeds mean accepted flakes do not reproduce every run). Fourth catch (CI run 47928256247): `GET /api/touchpoints?to=0` → 200 — lax-mode Pydantic `date` coerced the numeric string to a unix timestamp (same class as the earlier `calendar.ics` fix). Fixed by gating `from`/`to` through the `iso_date` validator; the same change added the OpenAPI links + seed data the stateful warnings pointed at (apply-run `{run_id}` ops, facts `{key}` ops, application→apply/tailor/contacts chains, `requestBody` link for `jobId`). Follow-up on the same run's schema-mismatch warnings: `tags` request fields accepted any string in the schema while the domain rejected non-slugs — tightened to a shared `TagSlug` (`min_length=1`, slug `pattern`, `TAG_MAX_LENGTH`) so boundary validation matches the documented contract; blank tags now 422 instead of being silently dropped. Remaining warnings are apply-run ops gated behind `awaiting_fill`/`ready_for_review` states only the apply processor/LLM pipeline produces — unreachable in the fuzz env. |
| mypy strict (+pydantic plugin) | `verify_all.py` step 3 | Caught 4 type errors during the skill-labels feature (`Field` annotation, `dict[str, object]` vs `dict[str, str]` narrowing, wrong enum type in test) before merge — fixed in the same change set. |
| Black formatter | `verify_all.py` step 2 | Caught 3 unformatted files post-edit (`export.py`, two contract tests) on the fuzz-fix change — mechanical but prevents drift. |
| `alembic check` drift gate | `scripts/check_migration_drift.py` (inside `audit_deep.py`) | Validates ORM ↔ migration parity on every deep audit; caught nothing on record but is the only automated check that would catch a model/migration mismatch before deploy. |
| Single-migration gate | `verify_all.py` step 8 (`check_single_migration.py`) | Enforces ADR 0014 (one unmerged revision); has blocked multi-migration PRs by design — count as preventive, not incident. |
| Migration lint (AST) | `verify_all.py` step 7 (`check_migrations.py`) | Bans unsafe ops (non-nullable add_column w/o default, non-concurrent indexes, raw `op.execute`); preventive — no incident on record. |
| Import-linter + AST architecture | `verify_all.py` steps 4–5 | Enforces `api → services → infrastructure → domain`; no layer violation on record. Preventive. |
| Clone detection (pylint `duplicate-code`) | `verify_all.py` step 15 | No incident on record in this repo; the frontend twin (`jscpd`) caught real duplication during the skills-page work — same rule family. |
| Module-length cap | `verify_all.py` step 16 | Preventive; forces splits before files become unreviewable. No incident on record. |
| Coverage floor (≥90% branch, all suites) | `verify_all.py` step 12 | Preventive floor; has not been lowered to pass — verify_all reports 91.7%. No incident on record. |
| Trivy image scan | CI `image-scan` | Scans built image CRITICAL/HIGH, exit 1. Dockerfile comment records a real catch: `zlib1g` CVE-2026-85091 in the `python:3.12-slim` base forced an `apt-get upgrade` layer — evidence the gate works. |
| Syft SBOM | CI `image-scan` | Produces CycloneDX artifact per build; no vuln incident on record (it's an inventory, not a detector). |
| Gitleaks | pre-commit + CI `secrets-scan` | No leaked-secret incident on record; cheap insurance, runs on every commit and PR. |
| zizmor workflow lint | CI `workflow-security` | Lints workflow security misconfigurations; clean on record. Preventive. |
| bandit / semgrep / pip-audit / deptry / vulture | `verify_all.py` steps 9–14 | Static/security/dependency scanners; clean bill on record — semgrep's 6 surgical rules encode repo-specific invariants (no raw SQL f-strings, no eval/pickle, no `os.environ` outside config). |
| `openapi.json` snapshot | `verify_all.py` step 17 | Caught drift repeatedly during the skills-labels work (route/schema changes regenerated the spec) — mechanical but keeps the published contract honest. |
| Case-sensitivity check | `verify_all.py` step 6 | Preventive (Windows dev vs Linux CI filename casing); no incident on record. |
| `uv lock --check` | `verify_all.py` step 18 | Preventive lockfile drift gate; clean on record. |

## Tier B — awaiting first catch

Gates adopted but with no recorded defect catch yet. They are kept because
their cost is low and their failure mode is silent:

| Gate | Location | Status |
|------|----------|--------|
| pytest-xdist parallel run | `verify_all.py` step 12 | Speed gate; per-worker ephemeral PG containers. No correctness catch expected — it's infrastructure. |
| testcontainers real-Postgres integration | `tests/integration/` | Would catch ORM/SQL bugs unit tests can't; no incident on record. |
| Hypothesis property tests | `tests/unit/domain/test_validation.py` | Adopted (ADR 0025): 8 property tests over `domain/validation.py` normalizers — tag sortedness/dedup/idempotence, NUL stripping, blank handling, locale shape. First runs clean; value is catching future normalizer regressions example tests miss. |
| polyfactory typed factories | dev dep | Same gap as before — declared, unused directly. |
| OpenTelemetry instrumentation | `infrastructure/telemetry.py` | No-op unless `OTEL_EXPORTER_OTLP_ENDPOINT` set; unverifiable locally, value is production tracing. |
| locust nightly load | `.github/workflows/load.yml` | Scheduled smoke (20 users/90s, `continue-on-error`); baseline not yet established — first runs will set it. |
| chaos_db.py | `scripts/` | Manual tool; verified once during development (partition → 503 in ~7s per ADR 0009). Not a CI gate. |
| pgbench_smoke.py | `scripts/` | Manual saturation smoke; same status as chaos_db. |
| audit_deep.py restore drill | `scripts/audit_deep.py` | Caught a real bug in itself: `pg_restore` arg had an inline comment baked into the dump path (`3dc576f`). Caught again when the Postgres pin moved to `16.15-alpine`: the persistent dev volume had been initialized by floating `16-alpine` = **16.16**, whose attribute-versioning (`pg_attver`, CVE-2026-6460 backpatch) pg_dump emits as a reloption that 16.15 rejects on replay — `ERROR: unrecognized parameter "pg_attver"`. Pin bumped to `16.16-alpine` (latest 16.x, understands attver). Lesson: minor-pin Postgres images and keep client tools ≥ server minor for dump/restore. |
| `/api/readyz` deep readiness | `api/routes/health.py` | Compose/Render health checks depend on it; no incident on record. |
| Query-count fixture | `tests/integration/test_query_counts.py` | Bounds N+1 regressions (GET ≤2, POST ≤3 queries); no incident on record. |
| Memory budget contract test | `tests/contract/test_memory_budget.py` | 64 MiB tracemalloc ceiling; no incident on record. |
| Uvicorn `--limit-max-requests` recycling | Dockerfile CMD / compose | Observed working locally: long-lived container recycled at ~1058 requests during a fuzz run — by design, not a bug. |
| Connection timeouts (`connect_timeout`, `tcp_user_timeout`) | `infrastructure/database.py` | Fail-fast on severed DB; verified by chaos_db during development. |
| Pool bounds + `statement_timeout` | `infrastructure/database.py` | Preventive resource ceilings; no incident on record. |
| diff-cover patch coverage | CI `patch-coverage` (PRs) | Adopted (ADR 0025) report-only (`--fail-under=0`) pending a baseline; raises to ~80% on changed lines once numbers stabilize. |
| oasdiff breaking-change check | CI `openapi-diff` (PRs) | Adopted (ADR 0025): `oasdiff breaking --fail-on ERR` vs `origin/main`, checksum-verified v1.37.0 binary. Upgrades ADR 0009 row 52 to gated. |
| hadolint Dockerfile lint | CI `dockerfile-lint` | Adopted (ADR 0025); immediately caught DL3002 (container ran as root) — fixed with non-root `app` user in the same change. |
| Dependabot (`uv`, `github-actions`, `docker`) | `.github/dependabot.yml` | Adopted (ADR 0025); weekly grouped minor/patch PRs. First catch pending. |
| Weekly full mutmut | `.github/workflows/mutation-full.yml` | Adopted (ADR 0025): absolute score over all `src/`, non-blocking, score reported to job summary. First run pending. |
| FK-index invariant | `tests/unit/infrastructure/test_model_indexes.py` | Adopted (ADR 0028): first run caught a real gap — `applications.portfolio_id` FK had no index; fixed via `ix_applications_portfolio_id` in model + migration `0008_profile_facts`. |
| pytest-randomly (`test-shuffle` CI job) | `.github/workflows/ci.yml` | Adopted (ADR 0028): randomizes unit+contract order to expose shared-state coupling; deterministic gates pin `-p no:randomly`. First run pending. |
| Extended ruff families + pylint design checkers | `pyproject.toml` `select`, `verify_all.py` module-length step | Adopted (ADR 0028): 18 new zero-violation ruff families; pylint signature/return consistency checkers. Six real violations fixed in the same change (incl. `format` query-param shadowing → `export_format` alias, dead `baseline` param removal). |
| OpenAPI `links` + `SessionCommitRoute` | `api/routes/*`, `api/session_route.py` | Fixed the Schemathesis ST302 "created resource not found" class: FastAPI ≥0.118 yield-dep teardown raced immediate reads; commit now happens inside the route handler before the response leaves. 9,941 fuzz cases clean post-fix. |
| New-code regression-test gate | `verify_all.py` / `verify_pre_push.py` step; `scripts/check_new_code_tests.py` | Adopted (ADR 0043): diff-scoped — changed `src/`/`scripts/` files need a mapped `tests/**/test_*.py` with a real assertion in the same diff, plus `.regression-gate-allowlist.json` for live-infra ops scripts. First run pending. |
| Diff-size blast-radius gate | `verify_all.py` / `verify_pre_push.py` step; `scripts/check_diff_size.py` | Adopted 2026-12-07: fails when the merge-base diff vs `origin/main` exceeds 120 files unless a commit carries the `large-change` marker; warns above 40. Mirrors career-hub `check-diff-size.mjs`; pairs with the `epic-chunk` skill. First run pending. |
| PreToolUse guard hook | `.devin/hooks.v1.json` → `scripts/guard_hook.py`; `.devin/config.json` permissions | Adopted 2026-12-07: blocks writes to secret `.env*` files (except `*.example`) and destructive git ops (force-push to main/master, `reset --hard`, `clean -f`, worktree-discarding `checkout`/`restore`); config adds committed `deny`/`ask` permission rules (`.devin/` partially un-ignored for these two files). Port of career-hub `guard-hook.mjs`. First run pending. |

## N/A — catalog items ruled out

The 200-item guardrail catalog (`cassiossousa` research, Nov 2026) is ~85%
JavaScript/frontend tooling — ESLint plugins, bundlers, MUI, TanStack,
Jest/RTL/Cypress, Lighthouse, Storybook, feature flags, CSS frameworks —
none applicable to a Python/FastAPI backend. Backend-relevant items already
adopted are in the tables above; items deliberately rejected (GraphQL,
tenancy, soft-delete, state machines, rate limiting, idempotency keys,
sqlfluff, pgtap, pghero, tach, dishka, returns, respx, freezegun,
pytest-asyncio, k6, Sentry-class SaaS trackers, semantic-release/commitlint)
are dispositioned with triggers in **ADR 0025**.

## Known gaps tracked for closure

- Schemathesis "Missing test data" warning: `DELETE /api/applications/{id}/contacts/{contact_id}`
  still starves — detach needs an application with an *attached* contact, which no link
  sequence produces yet (attach→detach chaining). Non-blocking.
- `polyfactory` declared but unused directly.
- diff-cover runs report-only (`--fail-under=0`) until a patch-coverage baseline exists;
  raise toward ~80% on changed lines.
- No frontend-side catalog pass — ~85% of the 200-item list belongs to `career-hub`.
