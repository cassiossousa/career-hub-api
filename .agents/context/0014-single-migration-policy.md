# ADR 0014: One unmerged migration at a time

Status: Accepted
Date: 2026-11-19

## Context

Alembic revisions form a linear chain via `down_revision`, but nothing
stopped a change from landing two new revisions at once. Two pending
migrations in one commit make `alembic upgrade head` ordering implicit,
multiply the blast radius of a bad revision, and invite multi-head
branches when parallel work each adds a revision off the same parent.

## Decision

- **At most one unmerged migration file at a time.** "Unmerged" means added
  relative to the merge-base with `origin/main`, including staged,
  unstaged, and untracked files under `alembic/versions/`.
- **Enforced by `scripts/check_single_migration.py`**, a step in
  `verify_all.py` (and therefore the pre-push hook). It diffs added `.py`
  files against the merge-base and fails when more than one revision is
  pending. When no base ref exists (CI shallow checkout, fresh clone) it
  prints a skip notice — enforcement is authoritative locally before push.
- **Workflow:** land the pending migration (merge/push) before authoring
  the next. A change that legitimately needs sequential schema steps ships
  them as separate merges, matching the expand/contract discipline already
  required for destructive changes.

## Rationale

- Keeps the revision chain trivially linear: every merge adds at most one
  head, so `alembic heads` can never fork on main through normal flow.
- Bounds review surface — one migration per change is small enough to
  verify upgrade *and* downgrade by hand (see migration-safety skill).
- Same diff-vs-merge-base pattern as `check_mutation_diff.py`, so the gate
  costs nothing when no migrations are pending.

## Consequences

- Authors must sequence schema work: finish and land migration N before
  starting N+1. For expand/contract rollouts this was already the required
  shape — the gate just makes it mechanical.
- A branch that has already merged its migration can immediately start the
  next one; the limit is on *unmerged* count, not total revisions.
