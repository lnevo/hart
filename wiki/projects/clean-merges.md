# Clean merges (2026-12-11)

Status: active
Lead: clean-merges, since 2026-12-11 21:12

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
| CM-1 | Merged-tree check, and the friction series ([detail](#cm-1)) | process-engineer, high review | | #2337 | Done 2026-12-11 23:53 (0 findings) |
| CM-4 | Flaky Chrome step: fixed or replaced, not only retried ([detail](#cm-4)) | process-engineer, high review | | #2326 | Done 2026-12-11 (0 findings); cause not found, so diagnostics plus one logged retry ([detail](#cm-4)) |
| CM-6 | Merge-flow numbers in the clean-merges box: median `make land` to merged, today and 7 days (owner, via the desk) ([detail](#cm-6)) | tool-fixer, high review | CM-1 | #2345 | Done 2026-12-12 00:24 (0 findings); owner saw the preview and said "Ok" |
| CM-2 | Repeat-red gate ([detail](#cm-2)) | process-engineer, high review | CM-1 (both change `ready.py`) | #2351 | Done 2026-12-12 01:18 (1 confirmed, fixed) |
| CM-3 | `make land` resyncs a clean merge, and merge drivers for the hot list files; ADR-042 amended ([detail](#cm-3)) | process-engineer, high review | CM-2 | | Building since 01:19; PR ETA 02:33 |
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

### CM-6

The clean-merges box on the Work page adds "median to merge N min today, M min 7-day": from the last `make land PR=N` line in the land log to GitHub's mergedAt. A PR merged without `make land` is left out of the median, not out of the clean count. CI `check` duration was not picked: the github cache keeps no run times for past days. On 12-11 the median was 22 min (the land queue that night); 5 min over 7 days.

### CM-4

The owner wants the CI Chrome failure fixed or replaced, not just retried. Find the root cause of the failure in F20's #2267 (run attempt 2) and fix it, or move to a steadier headless setup or a non-browser check. A retry inside the job, logged as a flake, is the fallback only.

Result (#2326): about 1 CI start in 300 hung past the 30 s wait, and the logs did not say why. `ux_cdp.Browser` now keeps Chrome's stderr and says whether Chrome exited (code and last lines) or timed out, then retries once with a "Chrome start flake" line. The next failure names its cause; fix that cause then.

## Next

1. Land CM-3 once its review and verify are done.
2. Watch the friction series and the clean rate for a few days; then decide on CM-5.
3. CM-4: when "Chrome start flake" or the new error appears in a CI log, fix the cause it names.

## Lessons so far (2026-12-12)

- **The Mac was the bottleneck, not the lanes.** CM-1 waited 75 minutes for an edit slot (21:50 to 23:06) while 7 Claude sessions sat idle. F33 now counts only busy sessions.
- **Interim rules first.** The owner asked whether other agents could follow the rules before the tools landed. They could: the desk sent four interim rules to every lead within minutes. Send a lane's rule as an interim brief line on the day it is planned.
- **Check that the review ran.** The lane result says "0 findings" both for a real review and for an empty one. Read the reviewer's transcript (tool calls, tests run) before landing a guard change. CM-1's review was real: 44 calls, tests run in its own worktree.
- **A "Link me" answer is not an approval.** For a preview, send the link first and ask for the pick after. Record exactly what the owner said.
- **One retry is not a fix.** CM-4 could not find the cause in the logs, so the lane made the next failure explain itself.
