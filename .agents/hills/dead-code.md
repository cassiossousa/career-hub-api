---
hill: dead-code
area: repo-wide
last-measured: pending — first loop establishes
---

# Dead code (vulture)

## Baseline

`scripts/check_dead_code.py` runs vulture over `src/`, `alembic/`,
`scripts/` with `scripts/vulture_whitelist.py` for framework-implied
entries (FastAPI route decorators, Alembic env.py hooks, etc.). Gate
expects 0 unwhitelisted findings.

## Fitness command

```bash
uv run python scripts/check_dead_code.py
```

## Target

**Always zero.** Every loop must verify 0 findings and fix any that
appear — dead code is never accepted as a new baseline.

## Integrity rules

- The whitelist is for framework-implied usage only (decorators, entry
  points, Alembic hooks) — never whitelist real dead code to pass.
- Whitelist additions are reviewed gate changes; each entry needs a
  comment saying why the symbol is used implicitly.
- Prefer deleting dead code over whitelisting; when unsure whether a
  symbol is used dynamically (e.g. by string name), check call sites and
  `getattr`-free dynamic dispatch before removing.

## Environment

Local.

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | 2a885a0 | vulture clean | verify_all step 9 green — always-zero target met | at-ceiling |
