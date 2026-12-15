# CI repeat work

Status: watching (every lane landed, closed or parked 2026-12-14; closes after the done-when measure on 5 code PRs, or at the 12-24 review if fewer have run; the owner's go at 09:38, D1214-0878, D1214-b34d, D1214-636a; a freeze exception, D1214-e17c)
Goal: Take out work that `make ready` and GitHub's `check` do twice or from scratch on every PR, and keep every test that guards behaviour. Every lane has landed, closed or parked; the timing of 5 code PRs is still to come.

## Done when

- A code PR's `make ready` takes about 5–15 minutes, down from 21–45 (median 34) over the 8 runs measured on 2026-12-14.
- The pipeline-map test takes a few seconds in normal runs; its drawing tests run only when the map page's own code changes (D1214-0878).
- Measured on 5 code PRs after the last lane lands, against the numbers below.

## Where the time went (measured 2026-12-14)

| Part | Time per code PR | Cause |
|------|------------------|-------|
| Full `check.sh` on Windows in `make ready` | 16–20 min | GitHub's `check` runs the same full suite again before merge |
| Golden compare | 9–12.5 min | Main's build is cached per main commit, so nearly every PR builds it from scratch; the PR's own build reused no steps |
| Pipeline-map test | 285 s in CI, 559–585 s on Windows | Rebuilds the real graph and starts a `node` run per layout and hover check |
| CI's slowest shard | 357 s median | `factory/ci/shard_weights.tsv` lists pipeline-map at 49 s and unit-portal at 39 s (measured 285 and 130) |
| report-cards in CI | 16–20 s warm, 140–165 s cold | Its cache is saved only by passing PR runs |
| Package installs in CI | 10–13 s per job | Installed fresh every run |

## Lanes

| Id | What | State |
|----|------|-------|
| A | `make ready` leaves the full suite to GitHub's `check`; the private-file gate and `REMOTE=1` still run it on Windows (D1214-b34d A) | landed, #2595 (12-14) |
| G1 | Golden compare: main's build starts from the nearest cached main build and rebuilds only changed steps | closed (12-14): #2612 closed with no saving while the golden gates no project (see G3); the commits are kept on its remote branch and the worktree is removed; redo it with G3's warm-after-merge if a project joins [gate] |
| G2 | Golden compare: the PR's build reused nothing. A likely cause, seen in one log: "panels: built, factory/agent/report_cards_gate.py is no step's input", so a changed file that no step reads makes the whole build run | landed, #2606 (12-14) |
| G2b | Golden compare: `factory/pipeline/map/**` was a declared panels input, so most code PRs rebuilt panels; no panels step reads it, so map edits now go to G2's stamp rule | landed, #2615 (12-14); no saving until a golden base is built with G2's stamps |
| PM | Pipeline-map test: cheap graph checks in every run; drawing tests only when the map's code changes (D1214-0878) | landed, #2611 (12-14): the map test 238 s → 5 s; the drawing tests skip on about 13% of PRs (wiki and agent Markdown are inputs); one drawing test is 190 s of the 194 |
| SW | Refresh the shard weights from measured times | landed, #2626 (12-14): the latest main run's job-seconds per shard 577 / 955 / 499 become 664 / 738 / 629 by the lane's count; judge on the next main runs (its own run hit the 190 s drawing test in shard 1) |
| G3 | One golden cache for the Mac and Windows, or warm both after each merge | dropped (12-14): no saving. The golden runs only on the Mac (GOLDEN_GATE has no --remote-ok), and since 12-14 03:43 it runs on no PR: golden.toml's [gate] lists only repo-trim.md, which is done. Before that, 16 of 20 bases were built cold (about 327 s each). Warming after each merge pays only if a project is added to [gate] |
| CI | Cache CI's package installs; let the push to main save the report-cards cache | landed, #2607 (12-14); the warm job and the cache saves show from the first push to main |
| DS | Deploy tests: about 65 tests each rebuild the same deploy package (about 3.8 s each); build it once per run or cache it by tree hash (100–120 CI job-seconds) | parked (12-14): the deploy tests fail on main's own code on the Mac; redo where they pass (Windows or CI). Edits kept in worktree agent-a68eccfce96455bc1 |
| SR | Small repeats: the roster test's clone per test (~20 s), portal photo builds (~12), the deploy-script template repo (~10), and ux_fragments' 0.5 s settle (~5) | landed, #2613 (12-14); the photo-skip item was dropped, because fixing it changes the build, not the tests |
| D | (Go unless the advisor finds a reason not to, D1214-636a.) Checks run more than once per PR: the static checks twice in the Windows run (gone with A); guards in make ready, again in make land on the merge, and again in GitHub's `guards` job; the report-cards gate in make ready and again in CI; a full CI rerun after each `update-branch` in make land | landed, #2628 (12-14): make ready drops the report-cards gate (CI runs it with main's warm cache) and the second habits and py-sizes runs; plain lane ids such as E or SW are read; the "no merge" line shows on screen |
| FC | (Owner ask, 12:40 via the desk.) make ready runs every fast check in one pass and reports all failures before anything slow | landed, #2618 (12-14) |
| E | (Go unless the advisor finds a reason not to, D1214-636a.) Merge main into a branch only on a conflict or once at land, and collect review fixes into one push; see [Lane E](#lane-e) | landed, #2625 (12-14); measure check_failed, merged_tree, conflict and resync on the 5 done-when PRs |


## Hand-off (2026-12-14 15:40, hart-8c)

- Landed today: A #2595, G2 #2606, SR #2613, PM #2611, G2b #2615, CI #2607, FC #2618, E #2625, SW #2626, D #2628; the lesson on stray kills #2617.
- Dropped: G3 (no saving; see its row). Closed: G1 #2612, for the same reason; its commits are kept on the remote branch.
- 20:10: the landed lanes' ETAs were ended with make lane-end; Status moved to watching and the Lead line came off. Whoever runs the done-when measure (or the 12-24 review) takes it with make takeover if a lane is needed.
- Parked: DS. The deploy tests fail on main's own code on the Mac (14 of 27). Edits kept uncommitted in worktree agent-a68eccfce96455bc1; redo where the tests pass (Windows or CI).
- Left: a lane to split or cache the 190 s drawing test (side track); check SW's split on the next main runs.
- Done-when measure: time make ready on 5 code PRs opened after D (#2628, 15:27), against 21–45 min (median 34), with E's counts.

## Owner decisions (09:32 to 09:38, following the advisor)

- E uses the same-file rule: make ready merges origin/main only when main changed a file the branch also changes (`merge-base..origin/main` and `merge-base..HEAD` share a path); otherwise it prints "main moved, no shared file, no merge". Keep catch_up_own_branch, the conflict stop, make sync-main and all of make land. Fix merging.md's contradictions (the land queue, and when main is merged) in the same PR.
- The golden compare runs against the branch's own merge base.
- D keeps all three guard runs (land's 23 s on the merged tree stopped 3 bad landings in 261). It drops only the report-cards gate from make ready, and only after lane CI. Time one log for mypy, habits, py-sizes or ruff running twice before touching them.
- R52's land-time `update-branch` (36% of CI runs) stays. It goes to the 12-24 review with B; for that, record the main-red count for 11-27 to 12-05, when strict was off.
- Order: ready.py track, one at a time because they share files: A, G2, G1, E, D, G3. Side track in parallel: PM then SW, plus DS, SR and CI.

## Measured detail (reports of 2026-12-14)

- CI runs, 12-12 00:00 to 12-14 ~14:20 UTC: 681 PR runs of `check` on 296 branches (2.3 each). Triggers: a plain commit 41%, `update-branch` at land 36%, a local merge with new work 18%, a pure local merge 5%. A green run's median is 342–383 s; 11 of 681 failed.
- Lane E saves 156 of 231 local merges (about 0.9 per PR) and up to 35 pure-merge CI runs. "Merge only on a conflict" is unsafe: GitHub calls PRs that touch factory_ceiling.csv or the map TOML (merge drivers) conflicting, so they would get no check until land. Measure check_failed, merged_tree, conflict and resync counts on the 5 measured PRs; the revert is one function.
- CI job medians (20 runs): shard 1 204 s, shard 2 174, shard 3 357, report-cards 63 (p90 161), guards 46. Each shard spends about 25 s on setup.
- Job-seconds per shard: 660, 433 and 1,028. Shard 3 holds 3 of the 4 slowest modules: test_pipeline_map 285, unit-portal 130, test_deploy_preflight.SshReuseTest 63. Proposed for SW, after the weights are refreshed: move SshReuseTest 63, test_deploy_main_red 37, StepsRunAlone 34, pipeline_map_eff 35, test_whois 29, test_map_lane 24, test_unit_imports 23 and public-text 22 from shard 3 to 2 (about 660 / 700 / 760; the slowest shard about 265 s).
- make ready (the golden part ran on the Mac, not Windows; lane G3): the golden contract is a full panels build (260–280 s) plus site (about 90 s), run for the base and then the head, one after the other; the head shows no step reuse. Unsharded check.sh: test_pipeline_map 559 s, unit-portal 185–200, PanelStamps.AuditTest 90, SshReuseTest 89, PreflightTest 88, habits 49. Heavy-slot waits cost 5–12 min in 2 of 6 runs.
- Not logged today, worth adding: a time on every make ready progress line, the bundle send and Windows setup, per-step "reused/built" in the golden build with the inputs that forced it, per-test seconds from run_tests.py so shard_weights.tsv is generated, and the holder of the heavy slot while waiting.
- Small repeats (lane SR, Mac seconds): roster_master clones the repo per test (about 20 CI job-s), photo_skip builds the same 1400px site twice per test (about 12), deploy_script makes a template repo per test (about 10), ux_fragments settles 0.5 s per link check where its siblings use 0 (about 5). Chrome, axe and the real page builds are needed work.
- Portal tests read data outside www/ (jmri, cats, the pipeline map, deploy code); their declared inputs are the honest rule.

## Lane E

The cycle: from 12-12 to 12-14, 135 PRs had 300 PR runs of `check` (2.2 each, up to 7), all full. Each fix round and each merge of main into the branch reruns everything: make ready merges main whenever it moved (a new merge base, so the golden base is rebuilt too), and make land's `update-branch` starts one more full run. Proposal: merge main only on a conflict or once at land, and collect review fixes into one push

## For the 12-24 review

- B (D1214-b34d): on a PR, GitHub runs the changed tests plus a core set (guards, mypy, imports, boundaries), with the full suite on main, weekly and nightly. The cost: a test the selector misses turns main red after the merge.
- Per-domain CI: after B. The deploy-script and portal profile (2026-12-14) found their fixes save about 9% of CI, so per-domain CI is worth as much as before; the deploy tests are the first candidate. Portal tests read data outside www/ (JMRI, CATS, the pipeline map, deploy code), so running them only when www/ changes is not safe. The aim is no complete map that must be kept up to date: B uses the existing changed-tests selector, no new map.
- Lean factory measures waste in the code (unreached files, helper copies, path edits), not in the cycle; nothing measured `make ready` time or runs per PR. A proposal: time from `make ready` to merge and runs per PR, both from `gh run list` and the ready logs.
- Scripted /clear (parked, D1214-325a), researched 2026-12-14. A proof of concept that the owner triggers is being built (lane U-clear-poc, D1214-a2b3). It clears only an idle session that has confirmed itself and has every task closed. If its tests go well it may go live before the review. The only way is typing into the terminal; every example found uses tmux (vnx-orchestration, the GGPrompts `/wipe` gist, `clear-claude`), none iTerm2. Reuse: the status line's context share, a decision at Stop while idle, a fixed-form handover loaded by a SessionStart hook. Avoid: fixed sleeps, keys sent into an open permission or question prompt, stale handovers, guessing the tab, clearing while subagents or shells run.
- Time to merge is wall clock, so Mac and Windows load skew it (desk, 2026-12-14 14:19). Proposal: make ready and make land log wall seconds plus their children's CPU seconds (resource.getrusage, about 10 lines each, in log_run and the land finish); merge_flow shows a CPU median next to the real-time median; GitHub check time comes from the Actions API, which load does not affect. Known gap: make remote CPU on Windows is not counted. Estimate: one process-engineer lane, 60 to 100 lines with tests, normal review.
