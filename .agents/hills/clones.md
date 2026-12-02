---
hill: clones
area: src/, scripts/
last-measured: pending — first loop establishes
---

# Duplication (pylint duplicate-code)

## Baseline

`verify_all.py` runs `pylint --disable=all --enable=duplicate-code src
scripts` — similarity threshold configured in `pyproject.toml` (~5-line /
40-token bar per the pylint config comment). Gate expects 0 duplicate
blocks.

## Fitness command

```bash
uv run pylint --disable=all --enable=duplicate-code src scripts
```

## Target

Stay at 0. Any new duplicate block is a regression to fix — extract a
shared helper in the right layer (domain pure functions preferred over
service-level duplication).

## Integrity rules

- Never raise pylint's `min-similarity-lines` or ignore duplicate-code
  for specific files to pass — reviewed gate config.
- Legitimate similarity (e.g. symmetric Pydantic schema pairs,
  per-resource repository methods) is handled by pylint's threshold,
  not per-file disables; if a real case needs an exception, that's a
  user decision recorded in ADR 0028-style catalog deltas.

## Environment

Local (pylint run takes ~30–60 s).

## Loop log

| Date | HEAD | Metric before→after | Change | Outcome |
| ---- | ---- | ------------------- | ------ | ------- |
| 2026-12-02 | 2a885a0 | pylint duplicate-code clean | verify_all step 15 green in 76.0s | at-ceiling |
