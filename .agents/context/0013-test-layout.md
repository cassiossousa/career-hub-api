# ADR 0013: Mirrored, layer-scoped unit-test tree

Status: Accepted
Date: 2026-11-19

## Context

`tests/unit/` was a flat directory mixing domain, service, API-schema, and
infrastructure tests. As the suite grew it produced 500+ line files, and
the shared `tests/unit/fakes/` package developed a real collision: the
`fakes/portfolio.py` module shadowed the `portfolio()` builder re-exported
in `fakes/__init__.py`, breaking every service and contract test at once.
Nothing prevented a domain test from importing `job_tracker_api.api`, so
the unit tier could silently accumulate the same layering violations the
src tree forbids.

## Decision

- **`tests/unit/<layer>/` mirrors `src/job_tracker_api/`** — `domain/`,
  `services/`, `api/`, `infrastructure/`. Test file names map to the module
  under test (`test_jobs.py` → `jobs.py`); every `test_*.py` must
  correspond to a real src module or package. Unit tests live at exactly
  one directory level per layer — no deeper nesting yet.
- **Import direction is enforced, not conventional.** A unit test may only
  import `job_tracker_api` modules at its own layer or below (domain tests
  → domain only; services → services+domain; api → api+services+domain;
  infrastructure → infrastructure+domain) — the same downward-only rule
  as `src/`. `scripts/check_architecture.py` rejects violations in the
  normal gate.
- **Shared doubles live in `tests/support/fakes/`.** Fake repositories and
  entity builders are importable by unit service tests and contract tests
  without contract depending on the unit subtree; they may import
  `job_tracker_api.domain` only. Repo-double modules are named
  `*_repository.py` so module names can never shadow builder functions.
- **Tests stay independent.** No file under `tests/` may import
  `tests.unit.*`; shared helpers go in `tests/support/` or `conftest.py`.

Prior art: the "test tree mirrors the source tree" convention used by
CKan (`ckan/tests/` mirrors `ckan/`) and recommended in pytest guidance;
the layer-scoped import rule applies the project's existing dependency
direction to tests; focused independent tests follow Google Testing Blog
("Keep Tests Focused", "What Makes a Good Test?").

## Consequences

- Adding a test for a new module is mechanical: create
  `tests/unit/<layer>/test_<module>.py`; the architecture check fails if
  the src module doesn't exist or the layer is wrong.
- The flat-file era's collisions (module vs. builder names) are prevented
  structurally by the `*_repository.py` naming rule.
- Contract and integration suites are unchanged — they remain the
  HTTP/DB-level tiers of the pyramid.
