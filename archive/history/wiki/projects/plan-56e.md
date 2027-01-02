# Plan 5.6I (2026-12-27)

Status: done (2026-12-29)
Goal: Make AnyRail plan 5.6I the source of the schematic, the Layout Editor panels and the CATS desks in place of plan 5.3c. Build the lower level like any other level and keep its installed wiring unchanged.

The decision is [ADR-046](../../../../wiki/decisions/ADR-046-anyrail-5-6e-master-plan.md), accepted by the owner on 2026-12-29. It supersedes [ADR-026](../decisions/ADR-026-anyrail-5-3c-master-plan.md). The owner called the project done on 2026-12-29.

## What was built

- One build path for every level; the lower level's installed wiring is unchanged and kept by hand in `wiring.csv` (#3419 to #3448).
- The `.any` file is the only plan source (#3453 to #3470). The swap to 5.6I, with main level numbers, stations, panels and desks, is #3474; desk looks are #3484 to #3515.
- "Staging" became "lower level" on panels, sheets, desks, the site and in the code (#3526 to #3560).
- A new plan goes through in one pass (#3570, #3572, #3573). The wiring deck is rebuilt from 5.6I (#3568).

## Left open

None of this is in the "Done when" list.

- The next layout deploy carries later changes to `hartlib` and the LCOS mimic (#3541, #3560); no panel or desk look waits on it.
- Code tidying: one shared file for the level names, and one type for `LOWER_LEVEL` (`"1"` in hartlib, `1` in `device_map_nodes.py`).
- "Staging" still shows in some notes of `docs/jmri/TRACK_LENGTHS.md`, `plan_overrides.json` and `preferences.json`, and in `jmri/AGENTS.md`.
- Known at the swap and not re-checked: Mast 108R's label crosses the area bracket at 107 on the sheet, the 106RB label sits over number 103 on the Main Level station sheet, and `www/assets/share/layout-index.jpg` is not rebuilt.
- The log line "CATS desk window class failed" from `hide_cats_desk_windows.py` was not looked into.
- Plugin draft model-railroad-skills#113 is its own job (JOB 119).

## Decided at the close

- The wiring exception of 2026-11-30 for the old Switch 121, never installed, lapses with the old rows (owner, 2026-12-29).

## Where the facts live

| Fact | Place |
|------|-------|
| Plan file, its checksum and the 5.6E comparison | [ADR-046](../../../../wiki/decisions/ADR-046-anyrail-5-6e-master-plan.md) |
| Turnout numbers, main level and desk look, the recipe for a new plan | [schematic and panels](../../../../wiki/pipelines/schematic-panels.md) |
| Stations, desk codes, car counts | `jmri/layouts/hart/data/schematic/stations.csv` |
| Mileposts | [ADR-024](../../../../wiki/decisions/ADR-024-signals-by-rule.md), amendment 2026-12-28 |

The lane-by-lane history and the owner's decisions by id are in this page's git history and the PRs.
