# CI trim

Status: active (started 2026-12-22)
Goal: The lowest CI time that keeps only what is needed. No nightly runs, nothing run twice on the same tree, few dependencies.

Owner: orders of 2026-12-22 at 15:24 and 15:40, through the Superintendent. Lead: Chief Engineer.

## No time target

There is no target in seconds, on this page, in a brief or on any other page (owner, 15:40: "I'm not shooting for an arbitrary time; get the best we can"). Each lane is measured before and after. A lane stops when its next cut costs more than it saves, or loses coverage that nothing else gives.

## Rulings for every lane

- No nightly run as a safety net. Selection must be sound by itself.
- One `needs(tree, base)` decides what runs. The Mac (`make static TESTS=changed`), `make land`, the PR run and the push all use it. A push of a tree that already passed runs nothing.
- Cut needless import fan-out: a change to `tools/hartlib/src/hartlib/root.py` selects 816 test files today.
- D1222-00b7: delete the 3 scan test methods that repeat their guards; the Mac runs no guards before `make ready`.
- A lane that changes a guard, an ADR or a workflow gets `/code-review high`.
- A PR body starts with `Lane <id> of ci-trim`.

## Sources

The advisor's CI plan (2026-12-22 15:04) and the JOB 46 replay of test selection on 359 PRs (2026-12-22 15:09) are in the Superintendent's cache, not in the repo. The JOB 46 setup numbers are on PR #2780.

## Lanes

| Lane | Work | Agent | PR | State |
|---|---|---|---|---|
| L1 | Delete the 3 duplicate scan test methods; drop the Mac's guards run before `make ready` (D1222-00b7) | tool-fixer | #3082 | Merged |
| L2 | One `needs(tree, base)` in `factory/ci/changed_tests.py`: no 40-file limit, a list of files that make everything run, a folder rule for bash and JS; replay on 359 PRs and the 7 CI-only reds misses none | process-engineer | | Running |
| L3 | A passing run records its tree, also when the PR run was path-gated; a push of a recorded tree runs nothing; ADR-042 amended | process-engineer | | After L2 |
| L4 | No nightly: the list of what else `nightly.yml` does goes to the Superintendent first | lead | | Waiting |
| L5 | Trim: `path_gate` runs the named tests only, unit-portal and unit-guards selected per file, the plan job folded in, a slimmer join job, no pip for docs-light | process-engineer | | After L3 |
| L6 | Report: which modules select the most tests, and why | repo-auditor | | Done: the fan-out is real imports; the costly edge is deploy tests importing `test_deploy_stage.py`; its two selector fixes went to L2 |
| L7 | Import cuts from L6: the coordinator tests out of `test_deploy_stage.py`, shared harnesses out of `test_*.py` files | tool-fixer | | Running |
| L8 | Two required statuses with no join job: prepared here, then the owner changes branch protection | lead, then owner | | Last |

L2, L3 and L5 all change `factory/ci/` and `check.yml`, so they run one after another.

## Measures

| Stage | Docs PR | Code PR | Push of a passed tree | Push after main moved |
|---|---|---|---|---|
| Before (to measure) | | | | |

## Keep list

Every test or job that stays gets a line here with its reason. The list goes to the owner when the project ends.

| Test or job | Why it stays |
|---|---|

## Hand-off

L1 merged, L6 done, L2 and L7 running (2026-12-22 15:55). Side lane, low priority: the report-card recorder accepts a UX run measured at an older commit while the live site is unchanged (owner, D1222-2fcd: code only, no ruling).
