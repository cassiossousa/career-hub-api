# ADR 0006: Ruff, strict mypy, import-linter, security scanners

Status: Accepted
Date: 2025-01-01

## Context

The frontend monorepo's quality bar (lint, types, architecture checks, clone
detection, security audits) must be emulated for Python — adapted, not copied.

## Decision

- **Ruff** — lint + format in one Rust binary; rules: pycodestyle, pyflakes,
  isort, pyupgrade, bugbear, simplify, refurb, bandit-style `S`, mccabe ≤ 10,
  pytest-style, no-print. Line length 100, target py312.
- **mypy `strict = true`** + `disallow_any_explicit` + the official
  `pydantic.mypy` plugin. No `Any`, no `# type: ignore`.
- **import-linter** contracts encoding the layered architecture
  (`api → services → infrastructure → domain`) plus forbidden-import rules.
- **Bandit** (SAST), **pip-audit** (dependency CVEs), **zizmor** (GitHub
  Actions workflow security), **Pylint `--enable=duplicate-code`** (clone
  detection at 5 lines), **pre-commit** + **pre-push** hooks.
- **mutmut** diff-scoped mutation testing runs on Linux/WSL/CI only
  (excluded from the Windows-friendly standard gate).

## Rationale and prior art

- **Ruff** is used in production by **Apache Airflow, Apache Superset,
  FastAPI, Hugging Face, Pandas, SciPy** (official docs) and companies
  including **Amazon, Netflix, Microsoft, Mozilla** (Astral announcement).
  It replaces flake8+plugins, black, isort, pyupgrade in one tool.
- **mypy** is the most popular standalone Python type checker; **Dropbox's
  core team is employed by the mypy project** and documented type-checking
  4M+ lines of Python (dropbox.tech). (Instagram uses Meta's Pyre instead —
  we deliberately chose the more standard mypy.)
- **import-linter** (by seddonym) is the standard tool for Python import
  contracts; it is the direct analogue of dependency-cruiser.
- **Bandit** is the PyCQA security linter used across OpenStack and the wider
  ecosystem; **pip-audit** is the PyPA advisory-database auditor;
  **zizmor** is Trail of Bits' GitHub Actions security scanner.

## Consequences

- Gates are never weakened to pass: fixes go into the code, not the config.
  The only sanctioned exceptions are per-file ignores for tests/scripts
  (asserts, shell-out commands) — FastAPI code complies with B008 via
  `Annotated` dependencies instead of an ignore (see ADR 0007).
- `scripts/verify_all.py` is the single deterministic local gate; CI runs the
  same steps plus Docker integration tests.
