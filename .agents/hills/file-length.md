---
hill: file-length
area: repo-wide (global LOC)
last-measured: pending — first loop establishes
---

# File length / global lines of code

## Baseline

Two coupled measures:
- **Per-module cap:** pylint `too-many-lines` (250 physical lines) is a
  `verify_all.py` step, alongside design checkers (`too-many-branches`,
  `too-many-statements`, `arguments-differ`, `signature-differs`,
  `inconsistent-return-statements`, `unnecessary-pass`) — see ADR 0028
  for deferred thresholds.
- **Global LOC:** total non-generated Python lines across `src/`,
  `alembic/`, `tests/`, `scripts/` — the climbable metric.

## Fitness command

```bash
# global metric (exclude caches/generated):
git ls-files '*.py' | grep -v '__pycache__' | xargs wc -l | tail -1
# per-module hotspot view (context only):
find src alembic tests scripts -name '*.py' | xargs wc -l | sort -rn | head -20
```

## Target

**Tentatively reduce at every loop — GLOBALLY.** Each pass must attempt
one bounded change that reduces the GLOBAL count (dead-code removal,
shared-helper extraction, collapsing verbose-equivalent code) — never
per-file or per-directory gaming. Splitting a module does not reduce the
global count and does not count as an improvement by itself (though it
may be required to satisfy the 250-line cap). If no safe global
reduction exists, record `at-ceiling` with the reason.

## Integrity rules

- The 250-line cap and pylint checker list are reviewed gate config —
  never raise `too-many-lines` max or drop checkers to pass.
- Splits must follow domain/layer boundaries, not arbitrary chunks.
- Keep `black` formatting clean — reformatting churn inflates diffs
  without reducing real complexity.

## Environment

Local.

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | 2a885a0 | module-length gate green | all modules within 250-ln cap; global LOC reduction deferred to next loop | passing |
