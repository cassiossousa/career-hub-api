# Hills — agent-maintained metrics registry (job-tracker-api)

A **hill** is a measurable property of this repo with a fitness command, a
baseline, a target, and integrity rules. Hill-climbing = raise the metric
without gaming the measurement. This directory is the registry; the
`hill-climb` skill (`.agents/skills/hill-climb/SKILL.md`) is the primary
writer. Mirrors the career-hub monorepo's `.agents/hills/` program,
adapted to the Python backend's gates (`scripts/verify_all.py` is the
definition of done).

## Ownership

- Maintained by agents and humans. The **context scout never writes here**
  — its only write scope is `.agents/context/` (which also holds the
  `NNNN-*.md` ADRs). Do not move these files into `.agents/context/`.
- `.agents/context/index.md` links here for discoverability, but that file
  is scout-owned; the durable pointer lives in the root `AGENTS.md`.

## Per-hill file contract

Each `*.md` hill file (except `index.md`/`README.md`) carries:

- Header fields: `hill:`, `area:`, `last-measured:` (HEAD SHA + date).
- **Baseline** — the measured numbers and how they were produced.
- **Fitness command** — the deterministic command that produces the metric
  (all gates run under `uv run`; never bare `pytest`/`pylint`/`mypy`).
- **Target** — the value that counts as "climbed" (gate floor or
  aspirational).
- **Integrity rules** — what must never be edited to make the metric pass.
- **Environment** — prerequisites (Docker for integration tests /
  `audit_deep.py`, WSL for mutmut on Windows, sibling `career-hub` checkout
  for contract sync) or `local`.
- **Loop log** — append-only entries: `date | HEAD SHA | metric
  before→after | change | outcome` (`improved`, `at-ceiling`,
  `attempt-failed`, `needs-env`).

`index.md` is the summary table across all hills; keep it in sync after
every loop.

## Loop-run documentation

**Every loop run is documented.** Each `hill-climb` invocation produces
one file in `.agents/hills/loops/YYYY-MM-DD-<slug>.md` with per-hill
metric before→after, commit SHAs, outcomes, `needs-env` skips, and
registry self-improvements. Per-hill Loop log entries stay in the hill
files; the loop file is the run-level narrative.

## Global integrity rules

- **Never weaken a gate to pass.** Coverage floors (`--cov-fail-under`),
  pylint `--enable` checker lists, semgrep rules, vulture whitelist,
  mutmut exclusions, the single-migration policy, and the `openapi.json`
  snapshot are reviewed gate changes — explicit user approval required,
  diffed visibly in the change.
- **Never add hollow checks.** Tests must assert behavior/state (see
  `test-falsification` skill — mutmut variant); no tautological tests,
  no mocks asserting their own configuration.
- **No type escape hatches.** No `Any`, `# type: ignore`, `cast()`,
  `getattr` tricks — narrow at runtime boundaries (Pydantic at the edge,
  `isinstance` for `app.state`).
- **Layer boundaries are hills too.** `api → services → infrastructure →
  domain` is enforced by import-linter AND `check_architecture.py`;
  changes that require crossing a boundary need an ADR, not a workaround.
- **One commit per hill.** A loop may touch several hills but each hill's
  changes land in their own conventional commit.
- **Revert failed attempts.** If an improvement fails `verify_all.py`,
  revert it and log `attempt-failed`.

## Running a loop

Invoke the `hill-climb` skill. One invocation = one loop per registered
hill: measure → at most one bounded improvement → record. Hills whose
environment is missing are logged `needs-env` and skipped.
