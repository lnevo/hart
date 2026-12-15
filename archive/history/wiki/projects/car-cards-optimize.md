# Car cards optimize (2026-12-12)

Status: done (2026-12-12)

Goal: `ops/hart-ops/card_pipeline/` (about 10,900 lines, run by `bin/cars`) stays HART's source of truth and gets smaller and simpler, and it stays aligned with the car-cards plugin without HART depending on it. The dead code is gone, the plugin's three fixes are ported, and a sync ledger now keeps the two aligned.

## Owner decision (2026-12-11)

HART doesn't switch `bin/cars` to the car-cards plugin (`external/model-railroad-skills/plugins/car-cards`). The plugin was made so other layouts can recreate HART's workflow; `card_pipeline/` stays HART's source of truth. Vendor code isn't edited here (R17): fixes for the plugin go upstream through its own repo and a submodule bump. This replaces lane P-13 of [pipeline-clarity](../../../../wiki/projects/pipeline-clarity.md) and the [ADR-018](../../../../wiki/decisions/ADR-018-staged-intake-workflow.md) amendment of 2026-11-12.

## Advisor plan (Fable, 2026-12-12, read at origin/main `81adbabe1`)

Dead code, by repo-trim D5's reach rule (hosts' crontabs and run history not checked):

- `process_car_images.py`'s batch half (`main`, `process_all`, `write_csv` and its helpers, about 210 lines) is reached only by `tests/test_process_car_images.py`; its OCR half is live. The live `image_metadata.csv` writer is `car_repo.write_rows`.
- `roster_id.py` imports `ROAD_ALIASES` and `norm_text` from `process_car_images`, so every `bin/cars` command loads pytesseract, numpy and the crop stack.
- `bin/cars intake` (`car_intake.cmd_intake`, `merge_message`) writes the repository with no review; `car-workflow.md` calls it the older one-step path. `review`, `approve` and `records` cover it.
- No callers: `finalize_car_images`' `finalize_all`, `finalize_sample` and `main`; the `sharpen_card_fill_images` CLI (only `sharpen_for_print` is used); `crop_car_image.main`. Tests only: `card_template_docx.tbl_width_pct`, `crop_picker.format_box`.
- Not duplicates: the six `crop_*` modules are layers (settings, runs, span, level, bbox, picker). `generate_operator_sheet.py` is hand-run, not dead.

Drift from the plugin runs both ways (same-named functions with identical bodies: OCR 2 of 8, crop and image 7 of 37, picker 2 of 9, batch 3 of 8, loco 3 of 4, layout 7 of 12). The plugin has three fixes HART lacks: `number-length` judged per road, `_drop_stray_dark`, and `loco.auto_box`. Kept aligned by a sync ledger: a CSV in `ops/hart-ops` of HART function, plugin function, status (`same`, `by-design`, `pending-upstream`, `pending-port`) and each side's hash, with a check that reads both as text, never imports the plugin, and fails when a listed function changes without its row.

## Lanes

C1, C2 and C4 touch files in code-quality-a-plus Q2 (`process_car_images.py`, `intake_stages.py`, `crop_span.py`) and start after Q2 merges.

| Lane | Work and files | Agent | After | Size | PR | State |
|---|---|---|---|---|---|---|
| CO-L1 | Move `ROAD_ALIASES` and `norm_text` out of `process_car_images.py`, so `roster_id` no longer loads the OCR stack | tool-fixer, low review | code-quality-a-plus Q2 | about 20 lines | #2382 | merged #2382 (0 findings) |
| CO-L2 | Delete `process_car_images`' batch half and its test; drop the "do not run" line in `ops/hart-ops/AGENTS.md` and the stale "Use cars.py intake" message in `main` (left by CO-L3), the `check_data_readers.py` row and the map node | tool-fixer | CO-L1 | about −320 lines | #2436 | merged #2436 (high review, 0 findings) |
| CO-L3 | Retire `bin/cars intake` (owner question 1): `car_intake.py`, `cars.py`, `car-workflow.md`, `test_cars_modules.py` | data-lane | owner | small | #2352 | merged #2352 (high review, 0 findings) |
| CO-L4 | Port the plugin's three fixes; add the sync ledger and its check (owner question 3) | data-lane, high review (crop goldens) | Q2, owner | medium | #2441 | merged #2441 (high review, 1 finding fixed) |
| CO-L5 | `bin/cars review --redo BATCH`; later a one-pass crop with `finalize_car_images`' per-photo tables retired (owner question 2) | data-lane, high review | CO-L4 | large; crop half deferred | | parked (owner, 2026-12-12) |


## Owner's answers (2026-12-12, through the desk)

1. `bin/cars intake` is retired (CO-L3).
2. `finalize_car_images.py`'s per-photo tables stay until a one-pass crop is proven on the first fleet's photos (CO-L5).
3. A text-only check that reads the submodule is allowed; it skips when the submodule is absent (CO-L4).
4. `generate_operator_sheet.py` and `operator_sheet_data.py` move to `ops/hart-ops/publications/` as repo-trim lane OS1, which doesn't collide with these lanes.
5. `SPELLED_MARKS`' third entry `KSMX\s*(\d{2,4})` is removed (it is shadowed by the second); `LETTERING_PATTERNS`' fourth entry stays (CO-L4).
6. CO-L5 is parked, and the project closes after CO-L4.

## Next (car-cards-optimize lead, 2026-12-12)

State: CO-L1 (#2382), CO-L2 (#2436), CO-L3 (#2352) and CO-L4 (#2441) merged. The project closes here.

Parked, for a later project or a one-off lane:
1. **CO-L5** (parked by the owner, 2026-12-12): `bin/cars review --redo BATCH`, and later a one-pass crop. `finalize_car_images.py`'s per-photo tables stay until the one-pass crop is proven on the first fleet's photos (owner answer 2).
2. `_match_by_number` and `_match_in_text` in `process_car_images.py` are reached only from its tests since CO-L2; a lane may remove them with those tests.
3. Sync ledger (`ops/hart-ops/card_plugin_sync.csv`): it lists only the identical and the touched pairs; about 60 same-named pairs whose bodies differ are not classified yet. `intake_stages.flag_row` is `pending-port` (the plugin also flags `number-length` at the first review; HART flags it only at fill and sheet-import).

Watch-outs:
- Repo-trim H1 (#2380) moves `hartlib.ops` to `ops/lib/hartops/` and edits import lines in about 18 `card_pipeline/` files; whoever lands second takes the other side's import lines. Repo-trim OS1 moves the operator sheet to `publications/`.
- When a tool or guard refuses, stop and report (F37). `wt-rm` refuses on the generated pipeline-map HTML; the desk filed it as a process item.

## Retro

Agent outcomes: 83 lane PRs closed: 81 merged (1 re-landed, 3 lanes in a series), 2 closed unmerged; first-time share 0.96; 95 guard blocks (88 real, 7 false); 4 review findings, 4 confirmed by finding-verifier; 0 turn-limit stops (counted by time over 2026-12-12, not by project).

What worked:

- Owner decisions came through the desk as multiple choice, and each landed in a lane the same day (CO-L3 retired `bin/cars intake`, CO-L4 took the `SPELLED_MARKS` answer, CO-L5 was parked to close sooner).
- The high review on CO-L4 found a real gap: the ledger hashed only function bodies, so a changed default went unseen. The finding-verifier confirmed it by running the hash, and the fix went in on the same PR.
- Building CO-L4 on main, not stacked on CO-L2, kept it clear of CO-L2's test-count ratchet; the two touched different parts of `process_car_images.py` and merged cleanly.

What to fix, each a lane, a PR or none:

- #2457: a PR that deletes tests chased the coverage ratchet for most of a day. The record was keyed to the merge base (fixed by F41 #2413), ready ran it on the wrong host (F42 #2423), land ran it on the merge (F44 #2445), and CI's base checkout was too shallow to write one (F45 #2457). The push run on main still applies the plain count rule; repo-trim has F46 for it.
- none: CO-L4's worktree and local branch were removed while its PR was not yet open (the work survived on origin). Nobody traced what removed it; the next lead to see it should file a lane against the sweep.
