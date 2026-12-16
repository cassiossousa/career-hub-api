#!/usr/bin/env python3
"""Pre-push guard: reject ALL pushes to ``main``.

job-tracker-api is a private repo on GitHub Free, so server-side branch
protection and rulesets are unavailable (the APIs return 403). All changes
to ``main`` must merge through a pull request (AGENTS.md); this script is
the local enforcement, wired as a ``pre-push`` hook in
``.pre-commit-config.yaml``. It reads the ``PRE_COMMIT_*`` env vars that
pre-commit derives from the push stdin (``_pre_push_ns``):

- ``PRE_COMMIT_REMOTE_BRANCH`` — destination ref, e.g. ``refs/heads/main``
- ``PRE_COMMIT_TO_REF`` — local sha being pushed

Any push that would update ``main`` with a real commit is rejected -
fast-forward or not. Merges happen on GitHub, so a legitimate ``main``
update never travels through a local push.

Limitations inherent to pre-commit's pre-push contract: only the first push
line with work is exposed, so a multi-ref push where ``main`` is not the
first ref is not covered; deletion lines (local sha = ``0``*40) never reach
hooks. This is a guardrail, not a security boundary — it returns to
server-side enforcement if the repo goes public or the plan is upgraded.
"""

from __future__ import annotations

import os

MAIN_BRANCH_REFS = frozenset({"refs/heads/main", "main"})


def targets_main(remote_branch: str, to_ref: str) -> bool:
    """True when this push updates ``main`` with a real commit (not a delete)."""
    return remote_branch in MAIN_BRANCH_REFS and bool(to_ref) and set(to_ref) != {"0"}


def main() -> int:
    remote_branch = os.environ.get("PRE_COMMIT_REMOTE_BRANCH", "").strip()
    to_ref = os.environ.get("PRE_COMMIT_TO_REF", "")
    if not targets_main(remote_branch, to_ref):
        return 0
    print(
        "FAIL: refusing direct push to main.\n"
        f"  pushing: {to_ref}\n"
        "All changes to main must merge through a pull request (AGENTS.md) - "
        "push your branch and open a PR instead."
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
