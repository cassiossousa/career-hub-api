# ADR 0044: Diff-coverage (patch coverage) gate

## Status

Accepted — 2026-12.

## Context

ADR 0043's `check_new_code_tests.py` asks "did this diff add a mapped test
file?" — a proxy. It cannot tell whether the changed *lines* actually
executed: a same-named spec that never touches the new branch passes, and
a 500-line spec where 3 lines exercise the change passes. The coverage
floor (ADR 0005) measures the whole tree, not the diff. Industry practice
(Codecov patch status, gocov diff-coverage, jest-coverage-guard) gates on
the fraction of *changed executable lines* the suite ran.

The sibling career-hub repo landed the same gate first
(`scripts/check-diff-coverage.mjs`, commit `89975e8`), including an
import-graph upgrade to its Layer-1 gate that shrank its allowlist from
200 entries to 1.

## Decision

`scripts/check_diff_coverage.py` is a `verify_all.py` step directly after
the coverage steps. It intersects `git diff -U0 <merge-base>` changed
line numbers (plus untracked `.py` files, every line counting) with
coverage.py's `executed_lines`/`missing_lines`; a violation is a changed
line in `missing_lines`. `excluded_lines` (`pragma: no cover`,
`if TYPE_CHECKING:`, `raise NotImplementedError`) and non-executable
lines never count. Default floor `--min-patch-coverage 100`.

Two coverage artifacts feed it, kept separate on purpose:

- `coverage.json` — the main suite's `--cov=src/job_tracker_api` report
  (90% total floor unchanged, scoped to src/).
- `scripts-coverage.json` — a dedicated `scripts coverage` step running
  `pytest tests/scripts --cov=scripts` with no floor. scripts/ sits at
  ~40% coverage because ops gates are exercised as subprocesses
  (invisible to coverage.py); merging it into the main `--cov` would
  crater the 90% total to ~83%. Patch coverage, not a total floor, is the
  enforcement for scripts/.

A missing artifact skips with exit 0 — under `--keep-going` a failed
coverage step must not double-fail. `scripts/check_gate_lib.py` now owns
the shared `git`/`merge_base`/`split_paths` helpers (pylint
duplicate-code rejected the copy).

## Consequences

- `verify_all.py` is 25 steps. Changing an ops script with zero
  in-process coverage (e.g. `fuzz_api.py`) now fails the 100% patch
  floor — real tests are required, matching the FE posture.
- coverage.py emits OS-native separators in report keys; the gate
  normalizes to posix — without that the gate silently measured nothing
  on Windows (caught by its own first real run).
- The FE repo enforces the same model via `check:diff-coverage`
  (istanbul `coverage-final.json` + `NODE_V8_COVERAGE` for `scripts/`).
- Branch-partial misses are out of scope for v1 (the json report has no
  per-branch line data).
