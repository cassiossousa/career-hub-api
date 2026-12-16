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

## Step 1 — Inventory, clean tree & skill loading

1. Read `.agents/hills/index.md` and the target hill file(s).
2. **Clean-tree guard:** run `git status --porcelain` before starting. If
   the tree has unrelated dirty changes, stop and ask the user — or
   isolate them (stash / separate worktree) — so each hill's bounded
   change lands as its own revertible commit. Never mix hill edits with
   pre-existing uncommitted work.
3. Load every skill whose description matches the work before touching
   code: `test-falsification` for coverage/mutation hills,
   `clean-backend-change` for any backend edit, `migration-safety` for
   alembic work, `multi-part-change` if a hill touches the career-hub
   monorepo or the API contract clients consume, `ci-gates` before
   claiming any API/service/domain/migration change is done.

## Step 2 — Order, environment check & budgets

Process hills in this order: **failing gates → open climbable hills →
fast at-ceiling verifications → expensive/env-gated hills last**.

For each hill, verify prerequisites before running its fitness command
(Docker for integration coverage and `audit_deep.py`, WSL for mutmut on
Windows, sibling `career-hub` checkout for contract sync). Missing
prerequisites = append a `needs-env: <reason>` loop-log line (e.g.
`needs-env: wsl-required-for-mutmut`,
`needs-env: missing-sibling-career-hub`, `needs-env: docker-daemon-down`)
and move on — never fake the artifact. The reason tag distinguishes a
transient setup gap from a permanent platform limitation.

**Budgets:** each hill gets at most 1–2 fix-and-reverify retries within
one loop before the attempt is reverted and logged `attempt-failed`.
Heavy fitness commands (full-suite coverage, `pylint duplicate-code`,
`audit_deep.py`, mutmut) run once per loop per hill — do not re-run them
speculatively. If a hill's metric has moved negligibly across the last
several loop files, stop climbing it and flag the plateau for
human/design review instead of burning loops on diminishing returns.

## Step 3 — Per-hill loop (exactly once each)

For each hill:

1. **Measure** — run the fitness command under `uv run`; parse the
   metric fresh and record the **exact before-value** (raw number/score,
   not just pass/fail). Never trust a stale baseline number.
2. **Ceiling check & ratchet** — if the metric is already optimal (0
   clones, 0 vulture findings, floors exceeded with margin), do NOT just
   record `at-ceiling`: an at-ceiling hill that stays at-ceiling forever
   is not climbing. Instead **tighten the target one notch** — raise a
   coverage floor, lower a size cap, shrink a budget — as a visible,
   user-approved gate-config diff, then let the new target force real
   code changes in subsequent loops. Record the outcome as `ratcheted`.
   EXCEPTION: hills whose file declares a standing rule (`dead-code`
   must always be zeroed, `file-length`/`gate-times` get a reduction
   attempt every loop) skip the ratchet and attempt the improvement
   directly. A ratchet that requires a design decision (new gate,
   dependency, ADR-level boundary change) stops and asks the user.
3. **One improvement** — if there's a real gap, attempt ONE bounded
   change aimed at the largest measurable gap, respecting the hill's
   integrity rules and repo conventions (small diffs, layer boundaries,
   falsifiable tests, Alembic-only DDL, cohesive extraction — never
   mechanical line-shuffling or catch-all helpers). One commit per hill,
   conventional-commit format.
4. **Verify (fast, per hill)** — re-run the fitness command plus the
   narrowest relevant checks: `ruff check` + `black --check` + `mypy` on
   touched files, `scripts/test_changed.py` or focused pytest for the
   touched area. Do NOT run full `verify_all.py` per hill — that is a
   Step 4 gate. An attempt that fails fast verification, or yields **no
   net metric improvement** (`no-gain`), gets reverted and logged with
   the reason — speculative churn never lands.
5. **Record** — append a Loop log entry to the hill file (date, HEAD
   SHA, metric before→after, change summary, outcome), update its
   `last-measured` header, and refresh its row in `index.md`. Keep all
   three consistent before moving to the next hill.
6. **Self-improve** — if the fitness command mismeasures, is broken, or
   is needlessly slow, fix the hill file's command/notes. Gate *scripts*
   themselves are never silently edited — flag needed script fixes to
   the user instead.

## Step 4 — Finish

1. Document the run FIRST: write `.agents/hills/loops/
   YYYY-MM-DD-<slug>.md` with per-hill metric before→after, commit SHAs,
   outcomes (including `no-gain` and tagged `needs-env` skips), and
   registry self-improvements (see `.agents/hills/README.md` →
   "Loop-run documentation").
2. Run `uv run python scripts/verify_all.py` **once on the combined
   result** — it is the CI-equivalent gate. If it fails on cross-hill
   interaction, bisect by hill commit: resolve or revert the offending
   hill's commit cleanly. Also run `uv run python scripts/audit_deep.py`
   when runtime behavior, routing, DB, or dependencies changed (Docker
   required; `AUDIT_DEEP_KEEP_UP=1` reuses an already-up stack; check
   `docker compose ps` first and never boot a second stack).
3. **Consistency sweep** — hill files, `index.md`, and the loop file
   must agree on every outcome. If a loop surfaced a recurring defect
   pattern or a gate false positive/gap worth tracking, flag it for
   `docs/guardrail-effectiveness.md` (scorecard updates happen in the
   change that produced the evidence — never edit gate scripts to match).
4. Report a ≤15-line summary table: hill → metric before→after →
   outcome (`improved` / `ratcheted` / `at-ceiling` / `no-gain` /
   `attempt-failed` / `needs-env: <reason>`).
5. If meaningful architecture/product behavior changed, note that
   `/api-context-scout` should run — the scout owns `.agents/context/` and
   cannot touch `.agents/hills/`.

## Hard stops

- Never edit coverage floors, pylint checker lists, semgrep/bandit
  configs, vulture whitelist, mutmut exclusions, the single-migration
  policy, or `openapi.json` to make a hill pass — reviewed gate changes
  requiring explicit user approval, diffed visibly.
- Never add hollow tests, tautological or assertion-free tests,
  `# pragma: no cover` (or equivalent coverage suppressions), or
  suppressions (`# type: ignore`, `Any`, `cast()`, `getattr` tricks,
  `# nosec`, `# nosemgrep`) to silence findings.
- Never weaken, delete, or re-scope existing assertions in unrelated
  tests to lift coverage or kill mutants — strengthen, don't dilute.
- Never execute DDL outside `alembic/versions/`; never run ad-hoc
  containers outside the sanctioned gates (`verify_all.py`,
  `audit_deep.py`, CI) — check `docker compose ps` first and reuse a
  running stack.
- If a hill plateaus or its biggest gap needs a design decision (new
  gate, dependency, ADR-level boundary change), stop and ask the user —
  record the finding in the loop log instead of guessing.
