#!/usr/bin/env python3
"""Pre-push guard: reject non-fast-forward pushes to ``main``.

job-tracker-api is a private repo on GitHub Free, so server-side branch
protection is unavailable (the protection/rulesets APIs return 403). This
script is the local stopgap, wired as a ``pre-push`` hook in
``.pre-commit-config.yaml``. It reads the ``PRE_COMMIT_*`` env vars that
pre-commit derives from the push stdin (``_pre_push_ns``):

- ``PRE_COMMIT_REMOTE_BRANCH`` — destination ref, e.g. ``refs/heads/main``
- ``PRE_COMMIT_REMOTE_NAME`` — e.g. ``origin``
- ``PRE_COMMIT_TO_REF`` — local sha being pushed

A push to ``main`` is allowed only when the remote tip is an ancestor of the
pushed commit (fast-forward). The tip is resolved live via ``git ls-remote``
because the push stdin's remote sha is not always present locally — exactly
the force-push case. When the tip object is missing locally,
``merge-base --is-ancestor`` fails and the push is rejected, matching what
``git push`` itself would do without ``--force``.

Limitations inherent to pre-commit's pre-push contract: only the first push
line with work is exposed, so a multi-ref push where ``main`` is not the
first ref is not covered; deletion lines (local sha = ``0``*40) never reach
hooks. This is a guardrail, not a security boundary — it returns to
server-side enforcement if the repo goes public or the plan is upgraded.
"""

from __future__ import annotations

import os
import subprocess

MAIN_BRANCH_REFS = frozenset({"refs/heads/main", "main"})


def run_git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def remote_sha(remote_name: str, remote_branch: str) -> str | None:
    """Remote tip sha for ``remote_branch``.

    Returns the sha, ``""`` when the ref does not exist yet, and ``None``
    when the lookup itself fails (e.g. offline).
    """
    proc = run_git("ls-remote", remote_name, remote_branch)
    if proc.returncode != 0:
        return None
    out = proc.stdout.strip()
    return out.split()[0] if out else ""


def is_fast_forward(remote_tip: str, local_sha: str) -> bool:
    """True when ``remote_tip`` is an ancestor of ``local_sha``.

    A missing remote-tip object locally yields a non-zero exit — correctly
    treated as non-fast-forward, since git would reject such a push anyway.
    """
    return run_git("merge-base", "--is-ancestor", remote_tip, local_sha).returncode == 0


def _targets_main(remote_branch: str, to_ref: str) -> bool:
    """True when this push updates ``main`` with a real commit (not a delete)."""
    return remote_branch in MAIN_BRANCH_REFS and bool(to_ref) and set(to_ref) != {"0"}


def main() -> int:
    remote_branch = os.environ.get("PRE_COMMIT_REMOTE_BRANCH", "").strip()
    to_ref = os.environ.get("PRE_COMMIT_TO_REF", "")
    if not _targets_main(remote_branch, to_ref):
        return 0
    remote_name = os.environ.get("PRE_COMMIT_REMOTE_NAME") or "origin"
    tip = remote_sha(remote_name, remote_branch)
    if tip is None:
        print(f"WARN: ls-remote {remote_name} failed; force-push check skipped.")
        return 0
    if tip == "" or is_fast_forward(tip, to_ref):
        return 0
    print(
        "FAIL: refusing non-fast-forward push to main.\n"
        f"  remote tip: {tip}\n"
        f"  pushing:    {to_ref}\n"
        "Rebase or merge the remote tip into your branch and push again — "
        "force-pushes to main are forbidden (AGENTS.md)."
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
