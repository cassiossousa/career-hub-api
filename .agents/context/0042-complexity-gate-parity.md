# ADR 0042: Complexity-gate parity with career-hub ESLint pack

## Status

Accepted — 2026-12.

## Context

career-hub commit `9944a56` ("fix: lessen engine complexity") tightened the
frontend lint pack to `complexity` 6, `sonarjs/cognitive-complexity` 8,
`max-depth` 3, `max-params` 4, `max-lines-per-function` 45,
`sonarjs/no-duplicate-string` 3, applied to `apps/*/src`, `packages/*`, and
`scripts/**/*.mjs`. The API repo had only partial coverage: ruff `C901`
mccabe at 10, pylint `too-many-branches`/`too-many-statements`, and the
ADR 0028-deferred `too-many-arguments`/`too-many-return-statements`/
`too-many-locals`. Cognitive complexity, nesting depth, function length,
and parameter count had no equivalent, and cyclomatic was 4 points looser.

A hard cut to the frontend thresholds is not landable today: 58 functions
exceed cyclomatic 6 (the ADR 0028 "revisit with the threshold pass"
trigger), and the other metrics add ~200 more offenders concentrated in
fake repositories, migrations, and long test helpers.

## Decision

Add `scripts/check_complexity.py` (+ `complexity_metrics.py`) to
`verify_all.py` and `verify_pre_push.py`: an AST gate computing the five
frontend-equivalent metrics per function (nested scopes measured
independently), ratcheted by `scripts/complexity_baseline.txt`
(`relpath metric=count` — counts may only shrink, same contract as
`data_literals_baseline.txt` and `lint_suppressions_baseline.txt`).

Metric notes:

- `cyclomatic` approximates mccabe (decision points + boolop operands);
  ruff `C901` stays at 10 as the coarse backstop — the gate is the
  authoritative 6-threshold going forward.
- `cognitive` implements the SonarSource increment model: structural
  (`if`/loops/`except`/`match`) cost `1 + nesting`, hybrid (`elif`/`else`/
  ternary/boolop sequences/recursion) cost `1`.
- `depth` counts block-creating statements; `elif` chains share one level.
- `length` counts physical `def`→`end` lines minus blanks/comments.
- `params` excludes `self`/`cls`.
- `sonarjs/no-duplicate-string` has no meaningful Python analog (repeated
  literals are idiomatic in schemas/tests) — intentionally not ported.

Baseline adoption follows the repo's ratchet convention: current
violations are recorded, new or growing counts fail, shrinking is
reported. The deferred pylint signature checkers stay deferred — the
`params` metric now covers the argument-count concern with a baseline.

## Consequences

- `verify_all.py` is now 21 steps; `verify_pre_push.py` runs the gate too.
- ~305 baselined violations across 229 file/metric pairs — mostly test
  helpers (`params`/`length`) and fake repositories (`cyclomatic`/
  `cognitive`). The baseline is the burn-down list for the threshold pass.
- Future refactors should shrink `complexity_baseline.txt` in the same
  change; the gate prints shrink hints when counts drop.
