# Device IDs stay put when the drawn fold moves

Status: done (2026-12-20); FI-2 removed and archived (2026-12-21)
Goal: Moving a fold in the schematic must not rename a block ID or a bumper mast. IDs come only from the plan graph and layer-1 data, never from the solved band.

Owner, 02:18 on 2026-12-20: smallest change, a pin or a rename map from the original names, no new naming scheme. No lane waits for the owner tonight; discrepancies go in `jobs/fold-ids/RESULTS.md` and the owner reviews them in the morning. Rule: an ID comes only from the plan graph and layer-1 data, never from the solved band. Acceptance: outputs byte-identical; `approved_*.sha256` is never edited.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| FI-1 | `direction_breaks` per sheet in `plan_overrides.json`; `mast_rule` and `mast_plan` read it instead of the drawn rail. Main and upper seed 107B-107C, 217BA-219C, 221AC-221BC, 225A-227A (direction there comes from the main route); staging seed 1C-5A, 37C-39C | claude | | #2908 | Merged; outputs byte-identical |
| FI-2 | A pin or name map keeping today's block IDs (the #1 and #2 pieces) and the bumper mast east and west through a fold flip; a standing SW1 A/B flip test | claude | FI-1 | #2912 | Merged; removed 2026-12-21 (see Restore) |
| FI-3 | The SW1 flip compared with the original: `tables.xml`, the CATS desks, the device map and the 3 approval fingerprints | claude | FI-2 | #2915 | Closed, not merged; replaced by the closing note below |

## Closing note (2026-12-20)

Owner, 08:42: "No approval, we aren't keeping it, it shouldn't match, it's just for tests." The fold flip is a test fixture. The standing test `jmri/build/schematic/tests/test_fold_ids.py` flips staging's fold in a temp copy and checks device IDs, names, masts, directions, `plan_generated`, `masts.csv` and `signals.json`. Its look is not approved. The flipped look differences (the SW-231 label placer, the CATS block 1-3 cell, 2 `trial_name` rows) are expected, not bugs. FI-3 (#2915) was closed unmerged for that reason.

## Handoff (2026-12-20)

- **Owner rulings (2026-12-20, 02:00):** direction comes from `direction_breaks` in `plan_overrides.json`; the split halves keep #1 and #2, now meaning a data split; main and upper pin today's solver folds as the direction fact. At 02:18 the owner narrowed it to the smallest change: a pin or rename map from the original names.
- **Drawing-dependent inputs found:** piece references in `staging_keys.py`, `strand_key` in `device_ids.py`, `_STRAND`, `piece_names` and `_map_pref_tracks` in `track_names.py`, the direction and letter in `mast_rule.py`, the bumper direction and ordinal order in `mast_plan.py`, and `loop_halves` in `build_device_map`. Already safe: `os:<n>:<leg>` and the connector keys.
- **Risks:** no device ID appears in `tables.xml` or `HART_CTC.bindings.json`, so a clean run needs no owner approval. Row order sorted by ID is not checked. If a fold moves off a split run (227C-241B), the build stops with a message.
- **Evidence:** the first SW1 flip folder is gone; running the flip again reproduces it.

## Restore (FI-2 removed 2026-12-21)

Owner, 2026-12-21 (decision 1 = A at 16:11, confirming the 10:56 instruction): device names need not survive a test fold, so the fold-ids pin and its standing flip test are removed. R32 is unchanged. Without the pin, a test fold stops at the device-map step. FI-1 (#2908, `direction_breaks` read by `mast_rule` and `mast_plan`) stays.

Removed (everything PR #2912 added, merge commit `35d4cc7c0`):

- `jmri/build/schematic/id_pieces.py` and its pipeline-map node in `factory/pipeline/map/layout.toml`.
- The `pins` argument of `device_map_level_keys.staging_keys` and `level_keys`, and the `id_pieces.read` calls in `build_device_map.py` and `device_map_staging.py`.
- The `id_pieces` and `_id_pieces` keys of the `staging` and `main_upper` sections of `jmri/layouts/hart/data/schematic/plan_overrides.json`, and their entries in `layer_files.HART_ONLY`.
- `track_names._one_name` and its test in `tools/hartlib/src/hartlib/layout/tests/test_track_names.py`.
- The standing SW1 flip test `jmri/build/schematic/tests/test_fold_ids.py`.
- The "Block IDs" paragraph of `wiki/pipelines/schematic-panels.md`.

The diff of the merge against its first parent is saved as [`fold-ids-fi2.patch`](fold-ids-fi2.patch), so a git revert is not the only way back.

To put it back, in a task worktree (`make wt TOPIC=<topic>`):

1. Either revert this removal's commit (`git revert <commit>`, the commit of the PR whose body starts "Lane U-fold-pin"), or apply the patch: `git apply archive/history/wiki/projects/fold-ids-fi2.patch`. If the files moved on since, apply with `git apply -3` and settle the conflicts.
2. Move this page back to `wiki/projects/fold-ids.md` if the project reopens (`factory/repo/move_path.py`).
3. Run `make test TESTS="jmri/build/schematic/tests/test_fold_ids.py tools/hartlib/src/hartlib/layout/tests/test_track_names.py"`, then `make panels CHECK=1` and `python3 jmri/build/schematic/check_approved.py --check`: today's outputs must stay byte-identical.
