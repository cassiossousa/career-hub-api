---
name: clean-backend-change
description: Workflow for making a small, verifiable change to this FastAPI backend without violating layer boundaries or weakening gates.
---

# Clean Backend Change

1. Read `AGENTS.md` and the governing ADR (`.agents/context/NNNN-*.md`, indexed by `adr-index.md`) for the area you are touching.
2. Identify the layer first: `api/` (HTTP only), `services/` (orchestration), `domain/` (pure rules, stdlib only), `infrastructure/` (settings, DB, models, repositories). Put code in exactly one layer; never import upward.
3. Write or update tests in `tests/unit`, `tests/contract`, or `tests/integration` before or alongside the change. Tests must assert observable behavior, not mock call counts.
4. Validate external input at the API boundary with Pydantic models (`extra="forbid"`, bounded lengths). Services receive domain types, not request models.
5. Run `uv run python scripts/verify_all.py`. Fix every error; do not add per-file ignores, `type: ignore`, `Any`, or threshold reductions to make a gate pass.
6. If you touched `src/job_tracker_api/domain` or `services`, also run `uv run python scripts/check_mutation_diff.py` (POSIX/WSL/CI only — it self-skips on Windows).
7. If the change touched runtime behavior, config, Docker, or deploy files, run `uv run python scripts/audit_deep.py` (requires Docker).
