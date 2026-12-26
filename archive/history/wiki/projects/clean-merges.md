# Clean merges (2026-12-11)

Status: done (2026-12-12)

Goal: More merged PRs land clean, with no change to how the owner works: the tools absorb it. A merged PR is clean when no collision, repeat, main or tooling break carries its number (`factory/status/merge_flow.py`, `LAND_KINDS` and the day rows). The definition stays (owner). The count and its code were removed on 2026-12-25 (plan E, #3211, owner D1225-1d2b).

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
| CM-3 | `make land` resyncs a clean merge, and merge drivers for the hot list files; ADR-042 amended ([detail](#cm-3)) | process-engineer, high review | CM-2 | #2364 | Done 2026-12-12 02:24 (2 confirmed, fixed; second review); `wiki/home.md` driver skipped: list items have no key, CM-5b replaces it |
| CM-5a | Split `factory/status/work.py` (751 lines) with no change in behaviour | tool-fixer, high review | | #2371 | Done 2026-12-12 03:26 (0 findings) |
| CM-5b | `wiki/home.md`'s Active projects line generated from the pages' Status lines: `make home-projects`, a drift check, rewritten by takeover and close-project | process-engineer, high review | | #2373 | Done 2026-12-12 03:28 (0 findings) |
| CM-5c | Split the Makefile per domain: the top Makefile keeps the shared helpers and includes `factory/mk/*.mk` | process-engineer, high review | | #2415 | Done 2026-12-12 11:17 (1 confirmed finding fixed: `test_drift` read the `drift:` recipe from the top Makefile; pushed with `FORCE_PUSH_RED=1` while no Windows slot was free; a Factory ceiling row for 2 lines in `trim_score.py`) |
| CM-8 | Run the report-cards gate on the merged tree in `make land` | process-engineer, high review | | none | Closed 2026-12-12 07:16 with no change: main's protection is strict and `make land` updates the branch, so CI re-runs the gate against current main before every merge (`.github/workflows/check.yml:151`) |
| CM-9 | Merges per day and the clean % on one chart: stacked bars, and the % as a labelled line on a right axis (owner, via the desk) | tool-fixer, high review | | #2414 | Done 2026-12-12 09:39 (0 findings; two fix rounds from the owner's previews: % labels and faded bars, then contrast and label size) |
| CM-10 | Status column in the executive summary's Active projects: lanes finished / total, "Done - closing out" when all are finished (owner, via the desk) | tool-fixer, high review | | #2419 | Done 2026-12-12 09:50 (1 confirmed finding fixed: page rows marked Done or Moved, and range rows, counted as unstarted) |
| CM-7 | Activity page: merges per day (clean and broken) beside the clean-% chart, and six stat tiles (requested via the desk; landed without a preview by request, 2026-12-12) ([detail](#cm-7)) | tool-fixer, high review | CM-5a | #2377 | Done 2026-12-12 04:45 (0 findings; one fix round after the report-cards gate refused a code grade drop: two long functions shortened) |

One lane at a time (two once the Mac had room), on `make capacity` and a `make inflight` check before each launch (hart-f1 is changing `factory/status` and the score tooling; hart-61 has P-7 landing). Findings go through finding-verifier; the lead lands each PR with `make land`.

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

### CM-7

Activity page: six tiles, each the 7-day value with today beside it: merges (broken count below), clean %, median to merge, repeated checks, main broken, friction events. Merges per day is a second chart of stacked bars beside the clean-% chart: one axis per chart, since count and percent differ in scale. Median CI duration and first-pass CI % were dropped because the data does not hold them. The Work page's clean-merges box now links to the tiles.

Superseded 2026-12-14 (D1214-f747, #2624): one merges-per-day chart replaces the merges, clean-% and breaks-by-kind charts. Clean merges in grey, broken merges stacked above by the kind of their first break in the 14-day window, a clean/broken label on each bar; break events are listed under the chart and in the hover.

### CM-4

The owner wants the CI Chrome failure fixed or replaced, not just retried. Find the root cause of the failure in F20's #2267 (run attempt 2) and fix it, or move to a steadier headless setup or a non-browser check. A retry inside the job, logged as a flake, is the fallback only.

Result (#2326): about 1 CI start in 300 hung past the 30 s wait, and the logs did not say why. `ux_cdp.Browser` now keeps Chrome's stderr and says whether Chrome exited (code and last lines) or timed out, then retries once with a "Chrome start flake" line. The next failure names its cause; fix that cause then.

## Next

Nothing planned. The follow-ups are in the Retro below.

## Lessons so far (2026-12-12)

- **The Mac was the bottleneck, not the lanes.** CM-1 waited 75 minutes for an edit slot (21:50 to 23:06) while 7 Claude sessions sat idle. F33 now counts only busy sessions.
- **Interim rules first.** The owner asked whether other agents could follow the rules before the tools landed. They could: the desk sent four interim rules to every lead within minutes. Send a lane's rule as an interim brief line on the day it is planned.
- **Check that the review ran.** The lane result says "0 findings" both for a real review and for an empty one. Read the reviewer's transcript (tool calls, tests run) before landing a guard change. CM-1's review was real: 44 calls, tests run in its own worktree.
- **Send the preview link before the question.** A "Link me" reply carries no pick; ask for the pick once the page is open.
- **One retry is not a fix.** CM-4 could not find the cause in the logs, so the lane made the next failure explain itself.
- **Stop processes by PID, never by port.** CM-7's builder killed a listener on port 8765, thinking it was its own, and it may have been another session's. Briefs now say: stop only what you started, by the PID you recorded.
- **Guards are not the whole check, and CI is.** CM-7 passed the guards on the merged tree, and the report-cards gate still refused it on GitHub. CM-8 then showed that is the safety net working: with strict protection, CI re-runs every gate on the updated branch before a merge, so a whole-repo gate cannot break main. Prove a gap before building for it.
- **Previews pay for themselves.** CM-9 went through three owner looks (labels, fade, contrast) in an hour; each was a short fix round on the same PR rather than a follow-up lane after the merge.
- **A derived number beats a written one.** The owner turned the Status column from the leads' note text into lanes finished / total, which no agent has to keep current.

## Retro

Agent outcomes: 195 lane PRs closed: 194 merged (0 re-landed, 13 lanes in a series), 1 closed unmerged; first-time share 0.99; 286 guard blocks (subagent_guard: git-write 66, subagent_guard: interpreter-code 64, subagent_guard: expansion-program 42): 272 real, 14 false (7.0 a day), 0 not sorted, 0 from tests; 24 review findings, 18 confirmed by finding-verifier (share 0.75), 10 lines with no count; 0 turn-limit stops. (Counted by time across every project, 2026-12-11 to 2026-12-12.)

Result: the clean-merge rate was 90% on 2026-12-11 and 93% over 7 days; on 2026-12-12 it read 97% today and 93% over 7 days (Activity view). Eleven lanes merged (CM-1 to CM-7, CM-5a to CM-5c, CM-9, CM-10); CM-8 closed with no change.

What worked:

- Interim rules sent through the desk the same evening, so every lead followed the new merge rules before the tools landed.
- One lane at a time on `make capacity`, with `make inflight` before each launch; no lane of this project collided with another session's files.
- Lanes that first prove the problem (CM-4, CM-8): CM-8 found the gap was already closed and stopped without a PR.
- Owner previews on the real page before landing (CM-6, CM-9, CM-10), with the link sent before the question.

What to fix, each a lane, a PR or none:

- The repeat-red gate (CM-2) held CM-5c's fix for over 70 minutes while both Windows slots ran long jobs, and `FORCE_PUSH_RED=1` got it through as designed; count how often leads need it on the friction tile before changing the gate: none.
- CM-4's Chrome start flake still has no named cause; the next failure in a CI log names it, and that cause gets a lane in the project that owns `ux_cdp`: none.
- The lane result says "0 findings" for a real review and an empty one alike; leads read the reviewer's tool-call count before landing (lesson above), and a lane-workflow change to report it is process-followups' to take: none.
