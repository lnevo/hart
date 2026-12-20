# Test cleanup

Status: active
Lead: Signals light-mock4 dark background, since 2026-12-20 00:48
Goal: Cut the time and waste of the test suite and CI without losing coverage. Paid with the promotional API credits, which run out 2027-01-08; interactive work stays on the plan.

Owner: plan of 2026-12-19 at 12:11, through the Superintendent.

## Source

JOB 8 RESULT and JOB 6 RESULT, comments on PR #2780. The job files are kept in the owner's private jobs folder.

## Pay and pace

- Lanes marked API run through `tools/api-jobs` and the L4 pace guard (budget-controls). The daily budget is in `~/.config/hart/api-balance.toml`. Never remove a cap.
- Interactive work, review and landing stay on the plan.

## Rules for every lane

- Solo repo-scan tests (`check_boundaries`, `check_data_readers`, `check_hand_tables`, `unit_imports`) stay. They are the only coverage of what they scan, and cutting them tripped habits as #2793 did.
- A change to a guard gets `/code-review high`.
- A PR body starts with `Lane <id> of wiki/projects/test-cleanup.md`.

## Lanes

| Lane | Work | Pay | PR | State |
|---|---|---|---|---|
| A | The LE build uses the schematic cache; BaseNames builds once | plan | #2813 | Merged |
| B | Yardmaster guard test runs in-process; shared real-map layout; `random_order` skips `test_pipeline_map_draw` locally when no map code changed, CI still runs it | plan | #2814 | Merged |
| C | The 15 safe duplicate-test cuts from JOB 6 rows 4 to 19; cut only one of rows 10 and 12; about 11 s, no coverage lost | API | | Queued |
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

## D

- Proposals 6 and 7: share scratch git repos per class in `test_ready*`, `test_worktree*`, `test_housekeeping`, `test_land_resync` and `test_sync_main`.
- The 21 tests marked cut-ok.

## Left out

Moving the LE tests to `jmri/build/schematic/tests` is its own lane. It needs changes to the `check.sh` layout-editor job, `github_parity.py` and `shard_weights.tsv`, and saves no time now.
