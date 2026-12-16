# ADR 0004: uv + uv.lock as the dependency source of truth

Status: Accepted
Date: 2025-01-01

## Context

`requirements.txt` + ad-hoc `pip install` gave no lockfile guarantees, slow
resolves, and no unified dev/runtime dependency story. Python is pinned to
3.12 (`requires-python = ">=3.12,<3.13"`, `.python-version`,
`python:3.12-slim` image).

## Decision

- **uv** (Astral) manages the venv, syncs `dependency-groups.dev`, and runs
  all project commands (`uv run …`).
- **uv.lock** is committed and is the only lockfile; `requirements.txt` was
  removed.
- Docker installs from `uv.lock` (`uv sync --locked --no-dev` then runtime
  deps only).

## Rationale and prior art

- uv is written in Rust and is 10–100× faster than pip for resolves/installs;
  its lockfile is designed to minimize merge conflicts.
- **Rippling** publicly documented migrating a 24M-line Python monolith from
  Poetry to uv ("lock and install times down to under a minute").
- **Doppel** migrated its entire Python ecosystem to uv workspaces + Docker +
  Cloud Run (30–70% build-time reduction).
- Major projects including **FastAPI, Pydantic, and Polars** have adopted uv;
  Astral (makers of Ruff) maintains it and is a Rust Foundation Silver member.

## Consequences

- `uv sync` reproduces the exact dev environment; CI and Docker use
  `--locked` so the lockfile can never silently drift.
- Dependency additions require explicit approval (constitution rule); uv
  makes the review diff (`uv.lock`) deterministic.
