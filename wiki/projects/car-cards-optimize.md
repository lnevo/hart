# Car cards optimize (2026-12-12)

Status: active (2026-12-12; one lane at a time in the round-robin: CO-L3, then CO-L1, CO-L2 and CO-L4 after code-quality-a-plus Q2, then CO-L5)
Lead: pipeline-clarity, since 2026-12-12 00:20

Goal: `ops/hart-ops/card_pipeline/` (about 10,900 lines, run by `bin/cars`) stays HART's source of truth and gets smaller and simpler, and it stays aligned with the car-cards plugin without HART depending on it.

## Owner decision (2026-12-11)

HART doesn't switch `bin/cars` to the car-cards plugin (`external/model-railroad-skills/plugins/car-cards`). The plugin was made so other layouts can recreate HART's workflow; `card_pipeline/` stays HART's source of truth. Vendor code isn't edited here (R17): fixes for the plugin go upstream through its own repo and a submodule bump. This replaces lane P-13 of [pipeline-clarity](pipeline-clarity.md) and the [ADR-018](../decisions/ADR-018-staged-intake-workflow.md) amendment of 2026-11-12.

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
| CO-L1 | Move `ROAD_ALIASES` and `norm_text` out of `process_car_images.py`, so `roster_id` no longer loads the OCR stack | tool-fixer, low review | code-quality-a-plus Q2 | about 20 lines | | Next |
| CO-L2 | Delete `process_car_images`' batch half and its test; drop the "do not run" line in `ops/hart-ops/AGENTS.md` and the stale "Use cars.py intake" message in `main` (left by CO-L3), the `check_data_readers.py` row and the map node | tool-fixer | CO-L1 | about −320 lines | | Next |
| CO-L3 | Retire `bin/cars intake` (owner question 1): `car_intake.py`, `cars.py`, `car-workflow.md`, `test_cars_modules.py` | data-lane | owner | small | #2352 | merged #2352 (high review, 0 findings) |
| CO-L4 | Port the plugin's three fixes; add the sync ledger and its check (owner question 3) | data-lane, high review (crop goldens) | Q2, owner | medium | | Next |
| CO-L5 | `bin/cars review --redo BATCH`; later a one-pass crop with `finalize_car_images`' per-photo tables retired (owner question 2) | data-lane, high review | CO-L4 | large; crop half deferred | | Next |


## Owner's answers (2026-12-12, through the desk)

1. `bin/cars intake` is retired (CO-L3).
2. `finalize_car_images.py`'s per-photo tables stay until a one-pass crop is proven on the first fleet's photos (CO-L5).
3. A text-only check that reads the submodule is allowed; it skips when the submodule is absent (CO-L4).
4. `generate_operator_sheet.py` and `operator_sheet_data.py` move to `ops/hart-ops/publications/` as repo-trim lane OS1, which doesn't collide with these lanes.

## Next (pipeline-clarity, 2026-12-12 01:50)

- CO-L3 merged (#2352). Next in order: CO-L1, CO-L2 and CO-L4, one at a time, after code-quality-a-plus Q2 merges (shared files), then CO-L5. The owner approved CO-L2's deletion (the dead batch half of `process_car_images` and its test) on 2026-12-12, through the desk.
- The lane workflow ignores `review: "high"` until process-followups F34 lands; pass `risky: true` for a deep review.
- Repo-trim's OS1 moves `generate_operator_sheet.py` to `publications/`; it doesn't touch these lanes' files. If both edit `factory/pipeline/map/ops.toml`, the second regenerates it.
