# Clean merges (2026-12-11)

Status: active
Lead: passkey-login lead., since 2026-12-11 20:45

Goal: More merged PRs land clean, with no change to how the owner works: the tools absorb it. A merged PR is clean when no collision, repeat, main or tooling break carries its number (`factory/status/merge_flow.py`, `LAND_KINDS` and the day rows). The definition stays (owner).

## Why

- 139 of 154 merged PRs were clean on 2026-12-11 (90%); 93% over 7 days.
- The breaks fall into four classes, found by process-followups' retro (lanes F26-F29 there, moved here 2026-12-11 with the owner's approval):
  - A new test or size limit lands on main while a PR is in flight, and the PR breaks on the merged tree (#2244, #2256; not counted: #2292 py-sizes, #2300 ruff).
  - The same test fails again on a second push (#2175, #2195, #2196, #2204).
  - Main moves while a PR waits to land, and the lead resyncs by hand (#2155, #2290, #2279, #2248, part of #2270 and #2272).
  - The CI Chrome step fails once and passes on a rerun (F20, #2267 run attempt 2).

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| CM-1 | Merged-tree check, and the friction series ([detail](#cm-1)) | process-engineer, high review | | | Next; PR ETA 21:50 |
| CM-4 | Flaky Chrome step: fixed or replaced, not only retried ([detail](#cm-4)) | process-engineer, high review | CM-1 | | Waiting; PR ETA 22:40 |
| CM-2 | Repeat-red gate ([detail](#cm-2)) | process-engineer, high review | CM-1 (both change `ready.py`) | | Waiting; PR ETA 23:50 |
| CM-3 | `make land` resyncs a clean merge, and merge drivers for the hot list files; ADR-042 amended ([detail](#cm-3)) | process-engineer, high review | CM-2 | | Waiting; PR ETA 01:30 |
| CM-5 | Take lanes out of hot files: generate `wiki/home.md`'s project list, split the Makefile per domain, split `work.py` (751 lines) | | | | Later; no launch yet |

One lane at a time, on `make capacity` and a `make inflight` check before each launch (hart-f1 is changing `factory/status` and the score tooling; hart-61 has P-7 landing). Findings go through finding-verifier; the lead lands each PR with `make land`.

## Lane detail

### CM-1

`make ready` always merges `origin/main` when main has moved, not only when main touched the branch's files (`factory/agent/ready.py:16-17`). `make land` runs `factory/ci/guards.sh` on the in-memory merge before it arms auto-merge, and stops if a guard fails. Covers a new test or limit that lands mid-flight (#2244, #2256, #2292, #2300).

Friction series (owner): record each conflict caught by `make ready` or `make sync-main`, a PR's first CI failure, and a red main seen locally, as events of their own. They are not counted in the clean-merge rate and not shown yet; the owner will watch them. Tests: main moved with no shared file still merges; a guard that fails on the merged tree stops `land` before arming; each friction kind writes one event.

### CM-2

After a PR's first failed `check`, `make ready` reads the failed test names from the CI log and refuses to push until they pass, run through `make remote` (Linux) when they pass on the Mac. Extends `ready.py` step 5 (`changed_tests.py`) and the `ci_pass` log reader from #2195. Covers #2175, #2195, #2196, #2204. Tests: a failed test name in the log is run before the push; still failing refuses; passing on the Mac but not Linux refuses; no earlier failure adds nothing.

### CM-3

The owner approved amending ADR-042 (2026-12-11): `make land` may run `make sync-main` and push in the PR's own worktree when the merge with main is clean, never on main; a real conflict still STOPs. Hooks: `factory/agent/land.py:242` and `land_conflict.py:48` (the in-memory merge already exists), then `sync_main.py` and `make ready`'s fast checks. Merge drivers: union and sort for `factory/audit/boundaries_baseline.csv` and the list sections of `wiki/home.md` (`.gitattributes`, `toml_entry_merge.py`). Update ADR-042, and any rulings row that names the rule. Covers #2155, #2290, #2279, #2248, and part of #2270 and #2272. Tests: behind main with a clean merge resyncs and lands; a conflict stops; never on main; the baseline file merges two added rows.

### CM-4

The owner wants the CI Chrome failure fixed or replaced, not just retried. Find the root cause of the failure in F20's #2267 (run attempt 2) and fix it, or move to a steadier headless setup or a non-browser check. A retry inside the job, logged as a flake, is the fallback only.

## Next

1. Launch CM-1 after `make capacity CAN=edit` and `make inflight`.
2. CM-4, then CM-2, then CM-3, one at a time.
3. Before the hand-off: a "Lessons so far" section here.
