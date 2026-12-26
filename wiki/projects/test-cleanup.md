# Test cleanup

Status: done (2026-12-20)
Goal: Cut the time and waste of the test suite and CI without losing coverage. Paid with the promotional API credits, which expire 2027-01-20 (renewed on the 21st of each month); interactive work stays on the plan.

Owner: plan of 2026-12-19 at 12:11, through the Superintendent.

## Source

JOB 8 RESULT and JOB 6 RESULT, comments on PR #2780. The job files are kept in the owner's private jobs folder.

## Pay and pace

- Lanes marked API run through `tools/api-jobs` and the L4 pace guard (budget-controls). The daily budget is in `~/.config/hart/api-balance.toml`. Never remove a cap.
- Interactive work, review and landing stay on the plan.

## Rules for every lane

- Solo repo-scan tests (`check_boundaries`, `check_data_readers`, `check_hand_tables`, `unit_imports`) stay. They are the only coverage of what they scan, and cutting them tripped habits as #2793 did.
  - Amended 2026-12-22, owner D1222-00b7: the real-repo methods of `check_boundaries`, `check_data_readers` and `check_hand_tables` (`Checkout.test_the_checkout_passes_against_its_starting_list` and the two `Repo.test_the_repo_passes`) repeated the scan of their guard in `factory/ci/guards.sh`, which runs in CI's guards job and at `make land`; they are deleted, and their synthetic-fixture tests stay. `unit_imports` stays: no guard repeats it.
- A change to a guard gets `/code-review high`.
- A PR body starts with `Lane <id> of wiki/projects/test-cleanup.md`.

## Lanes

| Lane | Work | Pay | PR | State |
|---|---|---|---|---|
| A | The LE build uses the schematic cache; BaseNames builds once | plan | #2813 | Merged |
| B | Yardmaster guard test runs in-process; shared real-map layout; `random_order` skips `test_pipeline_map_draw` locally when no map code changed, CI still runs it | plan | #2814 | Merged |
| C | The 15 safe duplicate-test cuts from JOB 6 rows 4 to 19; cut only one of rows 10 and 12; about 11 s, no coverage lost | API | | Closed, superseded: JOB 14 found no safe cuts left (result on #2780) |
| D | More JOB 8 fixes, on the owner's pick ([detail](#d)) | plan | #2836 | Merged; proposal 7 cut none, the cut-ok rows were not provable |
| E | CI jobs that do no work | plan | #2851 | Merged |
| F | The cloud Engineer's Linux timings and coverage for #2813 and #2814, from JOB 9 | plan | | Closed with JOB 9 numbers: #2813 and #2814 take factory/audit/tests from 958 s to 757 s locally (-21%), about 20 s in CI |
| G | A shared deploy stage | plan | | Closed unmerged: the stage takes about 10 s and sharing saved about 8 s |
| G2 | tools/hosts profile and cuts: per-test profile of tools/hosts/tests (386 s, 903 tests), then the cuts it shows | plan | #2842 | Merged; saved about 10 s of 386 s |
| H | Build-times gaps: the feed refreshes inside make land and housekeeping, make static adds static-warm and static-cold rows; PR 2 (the admin page edit) waits for the Dispatcher | plan | #2837 | Merged as H1 |
| H2 | Build-times recorders and feed (no page edit): make ready's pr row (PR, attempt, first start) and start row (ran or refused), make land's landed row (seconds to main green, cause), the gate row's hit or built, check.yml's wall, slowest shard and queue wait; the feed keeps failed runs | plan | #2841 | Merged |
| H3 | Build-times, third part | plan | #2852 | Merged |
| I | Fixture sharing, JOB 10 rows 1-3, 7-10, 12; finding on the cold cache in trim-measure and nightly | plan | #2843 | Merged |
| J | api-jobs launcher path (test-cleanup lane J) | plan | #2855 | Merged |
| JOB13 | Guards: no test reaches a real remote, forced `HART_WIN_SSH`, a Pi deploy stops when JMRI there cannot be quit, the cloud-engineer skill drops the #2778 copy | plan | #2867, #2870, #2873, #2880, #2881 | Merged |
| JOB14 | `test_repo_python` PATH without a real python3; a schematic-warm job in check.yml; ruff found for the daily report card | plan | #2886, #2887, #2885 | Merged |
| JOB15 | Two Linux-only audit test fixes | plan | #2888 | Merged |
| JOB16 | `shard_weights.tsv` regenerated; docs and light checks in a job beside guards | plan | #2892, #2896 | Merged; items 3 to 5 under Close-out |
| JOB17 | Test file splits; worktrees.py removal helpers moved to `worktree_remove.py`, re-exported through wrappers | plan | #2891, #2893, #2894, #2895, #2897, #2904 | Merged |
| JOB19 | `test_no_real_remote` scan 25 s to 2.5 s (19-4); setup-python skipped on the full path (19-5); `check_json.py` leaf rules moved to `check_json_rules.py` (19-S4) | plan | #2901, #2902, #2907 | Merged |
| QM | `job_queue.py` merged into `api_pace.py` | plan | #2905 | Merged |
| CLEAN-START | Build-times CLEAN_START now 2026-12-20T07:13Z, one-off | plan | #2906 | Merged |

## D

- Proposals 6 and 7: share scratch git repos per class in `test_ready*`, `test_worktree*`, `test_housekeeping`, `test_land_resync` and `test_sync_main`.
- The 21 tests marked cut-ok.

## Left out

Moving the LE tests to `jmri/build/schematic/tests` is its own lane. It needs changes to the `check.sh` layout-editor job, `github_parity.py` and `factory/ci/unit_solo.txt` (`shard_weights.tsv` went in rerail W2a), and saves no time now.

## Close-out

Not started (candidates only, no promise):

- `ready.py` split: the Mac lanes own `ready.py`; cloud S1 (#2903) closed unmerged.
- `snapshot_outputs.py` split (S3): stopped, moving it creates an import cycle, a design call.
- `worktrees.py` model-module split (`Worktree` and the `LOCK_*` helpers into their own module): about 70 `patch.object` test sites to retarget (option d).
- `main_guard.py` and `crew.js`: held, at 800 lines.
- JOB 16 items 3 to 5: cache trim-measure's base record; `test_no_real_remote` profile beyond #2901, which is done, so check what is left; `check.sh` left alone, 499 lines.

SW1 loop-back test: ran as SW1-A and stopped, because the flip does not build (device IDs depend on the drawn side). Findings are with the Chief Engineer's fold-ids work (FI-1 to FI-3, #2908); the FI-2 pin and its flip test were removed on 2026-12-21 ([archived page](../../archive/history/wiki/projects/fold-ids.md)).

## Retro

What worked:

- Measuring first: JOB 9 timings showed #2813 and #2814 saved 21% locally, and showed lane G saved too little to keep.
- Small splits by test class (JOB17) merged with no coverage lost.

What to fix, at most 3, each a lane, a PR or none:

- Lane C cut list not checked against the current tree before queuing (JOB 14 found no safe cuts): none
