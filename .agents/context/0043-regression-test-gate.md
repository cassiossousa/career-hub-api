# ADR 0043: Diff-aware new-code regression-test gate

## Status

Accepted — 2026-12.

## Context

The repo mandates tests for bug fixes (AGENTS.md §6) but had no gate
requiring *new* production code to arrive with a regression test. Reviewers
and agents could land `src/` or `scripts/` changes with zero test
delta and nothing deterministic would object — coverage floors measure the
whole tree, not the diff. The `multi-part-change`/`clean-backend-change`
skills ask for tests "before or alongside" but enforcement was convention
only.

A whole-tree "every module must have a test file" rule is wrong here: the
tree already contains modules whose tests live under different names
(`api/routes/jobs.py` is exercised by `test_job_tracker_api.py`,
`test_job_dedup_api.py`, etc.), and several `scripts/` are manual ops tools
that cannot be meaningfully unit-tested. What is enforceable is
**diff-scoped**: changed code must be accompanied, in the same diff, by a
mapped test file containing a real assertion.

## Decision

Add `scripts/check_new_code_tests.py` as a `verify_all.py` step (and a
`verify_pre_push.py` step), diffed against the merge-base with
`origin/main`/`origin/HEAD`/`main` plus uncommitted and untracked files —
the same base-resolution precedent as `check_single_migration.py` (ADR
0014). With no resolvable base ref (shallow CI checkout, fresh clone) it
prints a skip notice and exits 0; the CI `verify` job therefore checks out
with `fetch-depth: 0`.

Targets: every changed `src/job_tracker_api/**/*.py` (except pure re-export
`__init__.py` barrels — docstring + imports + `__all__` only, detected via
AST) and every changed `scripts/**/*.py`. `tests/`, `alembic/`, `docs/`,
`.agents/`, `.github/`, and non-Python files are never targets.

Coverage requires a mapped test file **also present in the diff** whose AST
contains a `test_*` function (methods included) holding an `ast.Assert` or
a `pytest.raises`/`pytest.fail`/`self.fail` call — `pass` stubs do not
count. Mapping:

- `scripts/<stem>.py` → `tests/scripts/test_<stem>.py` (exact basename).
- `src/**/<stem>.py` → any changed `tests/**/test_*.py` whose file stem
  contains `<stem>` as a substring; `__init__` and ≤3-char stems also accept
  the parent directory name as an alternate token.

`.regression-gate-allowlist.json` exempts specific paths (exact match, or
prefix when the entry ends with `/`) and every entry requires a non-empty
`reason`; entries matching no target in the diff produce a non-fatal
warning. Seeded entries cover only scripts that genuinely cannot be
unit-tested (`backup_prod_db`, `restore_prod_db`, `pgbench_smoke`,
`chaos_db` — live-infra/manual ops tools). Testable ops scripts
(`import_portfolio.py`, `migrate_resume_schema.py`) are deliberately NOT
allowlisted.

## Consequences

- `verify_all.py` gained the gate as a step (step count has since grown;
  see ADR 0044 for the patch-coverage layer that measures changed lines,
  not just the presence of a mapped test); the gate is diff-scoped, so it
  only bites when a change touches production code without a same-named
  test.
- Authors must name test files so the substring rule finds them — this
  matches the existing mirrored test-tree convention (ADR 0013).
- The substring rule is intentionally permissive (any layer, any
  `test_*<stem>*` name) to avoid false failures on legitimately-differently-
  named tests; the price is that a loosely-named test can satisfy the gate
  without covering the change — mitigated by review and the coverage floor.
- CI `verify` job now fetches full history (`fetch-depth: 0`), matching the
  `mutation`, `patch-coverage`, `openapi-diff`, and `secrets-scan` jobs.
- New gates of this family should reuse the changed-set collection
  (`changed_files`) rather than re-implementing git diff logic.
