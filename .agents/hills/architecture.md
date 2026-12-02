---
hill: architecture
area: layer boundaries (api/services/infrastructure/domain)
last-measured: pending — first loop establishes
---

# Architecture invariants

## Baseline

Three independent enforcers keep the layered architecture honest:
- `lint-imports` contracts in `pyproject.toml` (import-linter)
- `scripts/check_architecture.py` (AST check)
- `scripts/check_case_sensitivity.py`

Dependency direction is strictly downward: `api → services →
infrastructure → domain`. `api/` never imports models/repositories or
sqlalchemy; `services/` never imports fastapi/pydantic/sqlalchemy;
`domain/` is pure stdlib; `infrastructure/` never imports api/services.

## Fitness command

```bash
uv run lint-imports
uv run python scripts/check_architecture.py
uv run python scripts/check_case_sensitivity.py
```

## Target

0 violations — this is a pass/fail invariant hill: each loop verifies
green and fixes any drift found. New cross-layer needs require an ADR,
not a contract edit.

## Integrity rules

- NEVER edit import-linter contracts or `check_architecture.py` rules to
  accommodate a violation — fix the code or write an ADR proposing the
  boundary change (user decision).
- `infrastructure/config.py` is the ONLY module allowed to read
  `os.environ`; repositories are the only ORM boundary; schemas never
  expose SQLAlchemy models.
- Case-sensitivity check exists because Windows/macOS filesystems hide
  casing bugs that break Linux CI — keep filenames consistent.

## Environment

Local.

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | 2a885a0 | import-linter 5/5 kept, AST green | verify_all steps 4-6 green | passing |
