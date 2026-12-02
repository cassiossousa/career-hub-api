---
name: hill-climb
description: Run one hill-climbing loop across every registered hill in .agents/hills/ — measure each fitness function, attempt one bounded improvement per hill, and record the result. Use for periodic repo-wide metric improvement passes.
argument-hint: '[hill-slug]'
---

# Hill-Climb Loop (job-tracker-api)

One invocation = **one loop per registered hill**: measure → at most one
bounded improvement → record. The registry lives in `.agents/hills/`
(`index.md` is the table; each hill file carries baseline, fitness
command, target, integrity rules, environment needs, and an append-only
loop log). Read `.agents/hills/README.md` first — its integrity rules are
non-negotiable. Mirrors the career-hub monorepo's program, adapted to
this repo's gates (`scripts/verify_all.py` is the definition of done).

If a hill-slug argument is given, run the loop for that hill only.

## Step 1 — Inventory & skill loading

1. Read `.agents/hills/index.md` and the target hill file(s).
2. Load every skill whose description matches the work before touching
   code: `test-falsification` for coverage/mutation hills,
   `clean-backend-change` for any backend edit, `migration-safety` for
   alembic work, `multi-part-change` if a hill touches the career-hub
   monorepo or the API contract clients consume, `ci-gates` before
   claiming any API/service/domain/migration change is done.

## Step 2 — Order & environment check

Process hills in this order: **failing gates → open climbable hills →
fast at-ceiling verifications → expensive/env-gated hills last**.

For each hill, verify prerequisites before running its fitness command
(Docker for integration coverage and `audit_deep.py`, WSL for mutmut on
Windows, sibling `career-hub` checkout for contract sync). Missing
prerequisites = append a `needs-env` loop-log line and move on — never
fake the artifact.

## Step 3 — Per-hill loop (exactly once each)

For each hill:

1. **Measure** — run the fitness command under `uv run`; parse the
   metric fresh. Never trust a stale baseline number.
2. **Ceiling check** — if the metric is already optimal (0 clones, 0
   vulture findings, floors exceeded with margin), record an
   `at-ceiling` verification entry. No make-work changes — EXCEPT hills
   whose file declares a standing rule (`dead-code` must always be
   zeroed, `file-length`/`gate-times`/`bundle`-equivalents get a
   reduction attempt every loop); those rules override the ceiling
   check.
3. **One improvement** — if there's a real gap, attempt ONE bounded
   change aimed at the largest measurable gap, respecting the hill's
   integrity rules and repo conventions (small diffs, layer boundaries,
   falsifiable tests, Alembic-only DDL). One commit per hill,
   conventional-commit format.
4. **Verify** — re-run the fitness command plus the narrowest relevant
   gate (`scripts/test_changed.py`, ruff/black/mypy on touched files).
   An attempt that fails gets reverted and logged `attempt-failed` —
   never forced through.
5. **Record** — append a Loop log entry to the hill file (date, HEAD
   SHA, metric before→after, change summary, outcome), update its
   `last-measured` header, and refresh its row in `index.md`.
6. **Self-improve** — if the fitness command mismeasures, is broken, or
   is needlessly slow, fix the hill file's command/notes. Gate *scripts*
   themselves are never silently edited — flag needed script fixes to
   the user instead.

## Step 4 — Finish

1. Document the run FIRST: write `.agents/hills/loops/
   YYYY-MM-DD-<slug>.md` with per-hill metric before→after, commit SHAs,
   outcomes, `needs-env` skips, and registry self-improvements.
2. Run `uv run python scripts/verify_all.py` before finishing — it is
   the CI-equivalent gate; also run `uv run python scripts/audit_deep.py`
   when runtime behavior, routing, or dependencies changed (Docker
   required; `AUDIT_DEEP_KEEP_UP=1` reuses an already-up stack).
3. Report a ≤15-line summary table: hill → metric before→after →
   outcome (`improved` / `at-ceiling` / `attempt-failed` / `needs-env`).
4. If meaningful architecture/product behavior changed, note that
   `/context-scout` should run — the scout owns `.agents/context/` and
   cannot touch `.agents/hills/`.

## Hard stops

- Never edit coverage floors, pylint checker lists, semgrep/bandit
  configs, vulture whitelist, mutmut exclusions, the single-migration
  policy, or `openapi.json` to make a hill pass — reviewed gate changes
  requiring explicit user approval, diffed visibly.
- Never add hollow tests, tautological assertions, or suppressions
  (`# type: ignore`, `Any`, `cast()`, `getattr` tricks, `# nosec`,
  `# nosemgrep`) to silence findings.
- Never execute DDL outside `alembic/versions/`; never run ad-hoc
  containers outside the sanctioned gates (`verify_all.py`,
  `audit_deep.py`, CI) — check `docker compose ps` first and reuse a
  running stack.
- If a hill plateaus or its biggest gap needs a design decision (new
  gate, dependency, ADR-level boundary change), stop and ask the user —
  record the finding in the loop log instead of guessing.
