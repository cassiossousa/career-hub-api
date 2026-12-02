---
hill: gate-times
area: scripts/verify_all.py + git hooks
last-measured: 931090d — 2026-12-02
---

# Gate & hook execution times

## Baseline

Not yet measured — first loop establishes per-step numbers.
`verify_all.py` runs 18 steps aborting on first failure (ruff, black,
mypy strict, import-linter, AST arch, case check, migration lint,
single-migration, vulture, deptry, semgrep via uvx, all-suite coverage,
bandit, pip-audit, pylint duplicate-code, pylint design checkers,
openapi snapshot, uv lock check). `verify_pre_push.py` is the fast
pre-push orchestrator.

## Fitness command

```bash
time uv run python scripts/verify_all.py   # per-step timings printed
time uv run python scripts/verify_pre_push.py
```

## Target

**Decrease every loop.** Each pass must shave measurable time off at
least one step or hook — via real optimization only: step parallelism
where independent, caching, scoping checks to changed files, cheaper
algorithms. Record per-step before→after in the loop log.

## Integrity rules

- NEVER speed up a gate by removing, skipping, weakening, or
  short-circuiting checks — `verify_all.py` must remain CI-equivalent.
- Steps abort on first failure by design; don't reorder steps to game
  timing (fast-fail ordering is deliberate).
- `uvx` for semgrep is deliberate (keeps Semgrep's vulnerable transitive
  deps out of the audited env — ADR 0009); don't "optimize" it into a
  project dependency.
- pytest `-p no:randomly` in gates is deliberate; don't re-parallelize.

## Environment

Local; Docker-backed steps (integration coverage) need the daemon.

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | 2a885a0 | verify_all = 482.9s | first per-step timing; tests 218.9s dominant, clones 76.0s, pip-audit 46.8s, module-length 46.5s | measured |
| 2026-12-02 | 931090d | verify_all = 314.3s | warm-cache run; tests ~196s still dominant, module-length 33.1s, clones 16.8s. Delta is environmental (cached uvx/semgrep, warm .venv) — no gate change made | measured |
| 2026-12-02 | 931090d+ | verify_all = 429.7s | real code diff this loop (splits + Remotive); tests 274.7s dominant, semgrep 37.5s, module-length 44.5s. Slower than loop-2 warm run — suite grew, caches cold | measured |
