# Loop 2026-12-21 - registry prune (filler-hill audit)

Scope: audit of ALL registered hills against their loop logs; remove hills
that only re-measured noise, mirrored a gate-enforced metric, or could
never run in this environment. User-approved cut bar: "strict +
measure-only". This is a registry-maintenance pass, not a climb - no
fitness commands were re-run; the loop logs are the evidence.

## Removed

| Hill | Evidence | Why it was filler |
| ---- | -------- | ----------------- |
| `test-coverage` | 90% branch floor is a `verify_all.py` gate; three loops all re-measured margin (91.59→91.68%) | gate echo - coverage work continues under the gate + `test_changed.py`, not the hill |
| `gate-times` | three loops (482.9s → 314.3s → 429.7s), ALL outcome `measured`, zero optimizations ever attempted | pure measurement hill that never improved anything; per-step timing already prints in `verify_all.py` |
| `mutation-testing` | three loops, ALL `needs-env`/`deferred` - mutmut is POSIX-only, never ran on this Windows host | permanently env-blocked loop; `check_mutation_diff.py` remains a `verify_all.py` gate so the enforcement is unchanged |

## Kept (documented real impact)

- `file-length` - ratcheted `max-module-lines` 250→240 and split 14
  modules cohesively; `verify_all` green after.
- `ingestion-sources` - shipped Remotive public job-board API end-to-end
  (parser + `RemoteBoardsFetcher` aggregation + tests); live sources 8→9.
- `portfolio-quality` - user elected to keep; precondition-locked (needs
  a first tailored resume) with a real gap log, not filler.

## Registry changes

- Deleted the 3 hill files; `index.md` rows removed, `Removed
  2026-12-21` tombstones added, registry-policy paragraph updated to
  match the surviving hills.
- `AGENTS.md`: stale hill-example parenthetical replaced with the actual
  registry contents.
- `.agents/skills/hill-climb/SKILL.md`: dropped `gate-times`/`dead-code`
  from the standing-rule examples (repo-local file).
- `loops/` history kept as archive.

## Outcome

Registry: 6 → 3 hills. Every remaining hill has loop-log evidence of a
real change or a concrete product gap it is tracking.
