# Switch facts

Where the facts about each switch, mast and control point live, how to change one, and the check that holds the Layout Editor, the CATS desks, the USS CTC and the website indexes to them.

## The files

All in `jmri/layouts/hart/data/`, read through `jmri/layouts/hart/scripts/layout_facts.py`. District grouping is not decided (owner, 2026-11-18).

| File | One row per | Holds |
|------|-------------|-------|
| `switches.csv` | OS block (lower level) or switch half (main and upper) | every level's switches in one file (owner, 2026-11-21; `switches.columns.csv` describes each column). Detail: [switches.csv columns](#switchescsv-columns). |
| `schematic/stations.csv` | station | its `level`, switches, counted `tracks` and `desk_code`. The stations that share a code are a desk area, a control point (station group): Brick and West Yard are BK. A station whose switches all lie in another's is nested in it and takes them for its own area; none is nested in another area today: Barn (BN) is Switch 7 and Engine House (EH) Switches 9, 11 and 13 (owner, 2026-12-28), and the desk has no plate for Engine House. Detail: [stations.csv: desk areas and nested stations](#stationscsv-desk-areas-and-nested-stations). |
| `mast_cells.csv` | mast on the USS CTC board | its cell (`x`, `y`) on the board's grid (`uss_board_cells.csv`, the hand-wired desk's grid frozen 2026-11-15) and how the board draws it (`uss_facing`, `uss_kind` h2 or d1, `uss_head` for d1). For the hand-wired CATS desks only: the `edge` of its lamp in that cell and a lamp placement the Designer save gets wrong (`sig_location`, `sig_orient`); the generated desks do not read this file. Row order is the USS drawing order |
| `uss_board_cells.csv`, `uss_board_plants.csv` | cell of the USS CTC board's grid; switch plant | each cell's track, label and block edges, and each OS block's plant cell, frozen from `HART_CTC.xml` and `PLANT_CELLS` on 2026-11-15 so the board builds without a desk. Plant row order is the drawing order |
| The device master (`devices_field.csv` + `devices_generated.csv`; the lower level's rows, level 1) | device | hardware ID (`system_name`), `dcc` address (turnouts), control point (`cp`), wiring (`wiring`, or `jmri_comment`) |

### switches.csv columns

The file names each switch and block by its permanent number (`N0027`, [ADR-033](../decisions/ADR-033-generated-then-owner.md#amendment-2026-12-29-permanent-numbers)); the readers give the switch number or ID it has now, as described here. `level`, `switch` number, `half` (main and upper: 107, or a crossover half 101A; the row's key), `os_id` (lower level: the device ID of the OS block, the row's key; a crossover has a row per OS block, the first its main one), `closed_id` and `thrown_id` (the device ID of the block each leg leads to; the file holds no names, and `hartlib.layout.railroad_facts.read_switch_rows` gives each row the name store's names of its IDs), `hand` (L or R, seen from the points; blank where nobody has recorded it) and `hand_source` (`plan`: `build_hands.py` writes it from the plan graph; `owner`: hand-kept, never rewritten), `area` (a main or upper local switch, one in no control point), and the lower level's Layout Editor turnout (`le_ident`), `cats_inverted` (CATS Normal is the thrown leg: none since 2026-11-18, when Switch 1's was cleared), USS lever sensors (`ctc_is`) and whether the USS column has signal levers (`ctc_signals`). A fact of the whole switch (area, the lower level columns, notes) is on its first row only. Lower level hands: The single turnouts in plan 5.3b come from its part geometry, checked against the Peco catalogue number. The owner gave the rest on 2026-11-14: Switch 5 is a curved left hand, crossovers 7 and 35 are left hand and 23 right hand, and the as-built Switches 9, 11 and 13 are left hand. Switch 13's normal route is its diverging leg (closed leg Track Barn)

### stations.csv: desk areas and nested stations

`hartlib.layout.railroad_facts.read_desk_areas` is the one reader; readers take the areas with each crossover by its OS-block halves through `station_group_rows` (`data/control_points.csv` and `schematic/control_points_staging.csv` are gone, 2026-11-20)

Switch numbers are the plate numbers and are unique across the whole railroad, every level included. `hartlib.layout.railroad_facts.read_switch_rows` refuses a number on two levels or a key given twice, and `layout_facts.py` a second row for a USS lever, a mast or a desk cell, and names both rows.

**Level** is held twice only where it is a fact of its own: per switch and per control point. Everything else takes it from those (`layout_facts.lower_level_row_levels`): a switch's turnout, LCC alias and feedback sensors take the switch's; an OS block or a block a switch leg leads to takes its switch's (a Layout Editor throat block such as Track S-R West through its track, by their shared occupancy sensor); any other mast, head, block or sensor takes its `cp`'s. A line block's `cp` lists the places it joins (the stations of its end switches, or their control points, plus a station whose `tracks` names it; owner 2026-11-21), and takes their level when they agree; a block in no place gets the one level of the blocks its paths join. There is no district column: nothing groups control points yet (one desk, one Dispatcher). When the new levels need one, it goes beside `level` on the control-point files (`stations.csv`, `interlockings.csv`).

Track names are the CATS occupancy names (`Track S-R`). A Layout Editor throat block such as `Track S-R West`, on the same occupancy sensor, counts as `Track S-R`. `jmri/build/schematic/build_cats_panel.py` takes each CATS Normal leg, inversion, turnout binding and mast name from these files and `tables.xml`, and `gen_ctc_track_plan.py` takes the USS lever columns, points dots, signal icons and station plates. CATS plant cells for the USS board are in `uss_board_plants.csv`; the generated desks take block names from `tables.xml` and the device master.

## Three views of a switch

Every switch is seen three ways, and they must agree (owner, 2026-11-18):

- **Schematic:** the straight leg (B, the normal route) level, the diverging leg (C) angled. Whether it diverges north or south does not matter; east or west does. The plugin draws this by itself (schematic-maps rule R8), after the main (R5) and yard ladders (R6).
- **AnyRail part:** left- or right-hand, and which way it faces (`switches.csv` `hand`: main and upper from the plan, the lower level the owner's).
- **Layout Editor:** drawn from the schematic. Leg B is the leg in line with A, and `continuing="2"` when the closed leg (`switches.csv`) is leg B.

Exceptions are made only on purpose, each with its reason beside it:

| Switch | Exception | Why |
|--------|-----------|-----|
| 13 | Barn (diverging, leg C) is the normal, closed route | wired so (Peco #7 curved, left-hand) |
| 1, 33 | the main runs through the diverging leg | closed is the straight leg, shown Normal; both start up thrown in the field. Nothing in JMRI sets them; `diagnose_turnout_states.py` flags 1 or 33 when not thrown |
| 37, 39 | continuous running on the lower level needs them thrown | they start up normal, toward the helix |
| 115 | diverging leg drawn level (`level_leg`) | straight-level puts Track 101B-111's climb in the Track 113 siding's CATS desk cell; may flip whichever way the plugin needs. Without it the plugin reports a desk fault (two blocks in one cell) |
| 233, 237 | diverging leg drawn level (`level_leg`) | earlier owner choice; removing either leaves the desks unchanged (2026-11-20) |
| 235, 239 | diverging leg drawn level (`level_leg`) | straight-level widens the upper level past the desk and the Layout Editor panel; may flip whichever way the plugin needs. Without them the desk build stops: the desk is wider than its window |
| 243 | its crossover is drawn at 45.8 degrees | owner accepted (2026-11-18) |
| 121, 125 | 121B's and 125B's straight leg is the crossover's diagonal | one crossover each on the ground (owner, 2026-11-19; were 121/123 and 127/131): the plugin pairs halves joined B to C (schematic-maps 0.1.42), so each half is closed on its through track |

## Changing a switch

1. To change its number, edit the `label` of its place in the `relabel` edit of `plan_overrides.json`, the one place that holds it. For its other facts, edit its rows in `switches.csv` (closed and thrown legs, hand, lever, inversion). A switch the AnyRail plan lacks or holds wrongly goes in `plan_overrides.json`'s `lower` section (`hand`, legs `b` and `c`; `branch_leg: "B"` when the added branch is the straight leg).
2. The lower level rows of the device master (`trial_name`) and `block_overrides.csv` name tracks by their switches and legs, so a new export needs no rebinding (2026-11-20). The virtual masts are placed by rule (ADR-024), so nothing needs rebinding when edge ids move (`n1`...).
3. Run `make panels`. A mast the rule can no longer place in one slot stops the build (`le_checks.check_masts`); the deploy audit holds the stored panel to `masts.csv` (`audit_panel_contracts.py`).
4. Install the built `tables.xml` in `~/JMRI_UserFiles`, relaunch PanelPro and get the owner's approval; then record it (`check_approved.py --approve le-panel`) and take Signal Mast Logic from stock discovery in a sandbox (`tools/hosts/sandbox/README.md`).
5. Run `./factory/check.sh`. Each failure names the switch or track and the two sources that disagree.

## Changing a mast

- **Rename** (as 32L to 16R, PR #441): rename it in PanelPro and Store (`make tables-pull`), change its row's `user_name` in the device master and apply it (ADR-005, `wiki/pipelines/public-names.md`). `mast_cells.csv` names it by its permanent number and needs no edit. If it is on the CATS desk, run `make desks` and `gen_ctc_track_plan.py`. Then rebuild the derived files that `check.sh` names as stale: `www/scripts/build_tables_browser.py`, `jmri/build/site/build_layout_index.py`, then `jmri/build/site/build_cats_layout_index.py`.
- **Move on the desk:** change its `x`, `y` or `edge` in `mast_cells.csv` (these cells fed the archived hand-wired desks and the USS board; the generated desks place masts from the schematic), then run `gen_ctc_track_plan.py`. The check fails if either desk has another lamp in that cell or the mast's heads in `tables.xml` do not fit its `uss_kind`.

## Rename checklist (a track, block or mast)

1. **PanelPro:** rename it, Store, then `make tables-pull`. `jmri/layouts/hart/output/tables.xml` is the one tables file (ADR-008, ADR-014); nothing renames there by script.
2. **Device master:** apply the rename to the row's `user_name` in the device master (ADR-005, `wiki/pipelines/public-names.md`). The old name is no longer anything's. Do not add an identity row for a hidden throat block (Track S-R West and the others); `tables.xml` holding the block is what makes it current.
3. **Data files** that key on the name: the wiring CSVs under `docs/wiring/`. `mast_cells.csv` and `switches.csv` name masts and legs by permanent number and need no edit.
4. **CATS:** the desks are generated, so nothing is renamed in them. After the data files above are changed, run `make desks` (writes and validates `HART_CTC.xml` and `HART_ABS.xml`) and `gen_ctc_track_plan.py` (USS plant cells: `uss_board_plants.csv`).
5. **Dispatcher:** traininfo files carry block names; regenerate them in PanelPro (Dispatcher System) if a station block was renamed.
6. **Derived files:** run `www/scripts/build_tables_browser.py`, `jmri/build/site/build_layout_index.py` and `jmri/build/site/build_cats_layout_index.py`.
7. **Speed-match logs:** if a block on a test route, or its sensor, was renamed, run `python3 jmri/layouts/hart/scripts/speedmatch/build_routes.py` (its `--check` in `check.sh` fails until then). Then convert the speed-match logs and data recorded before the rename, as `speedmatch/rename_extension_tracks.py` does for the 2026-11-13 extension tracks. The analysis stops on a log with a sensor that is not on its route, and names that sensor.
8. **Check:** `./factory/check.sh`. `factory/audit/check_name_copies.py` lists every hand-kept copy of the old name (file and line) in code, data and site pages. Change each one to the new name, or better, look it up from the data. Markdown is prose and is not read. A dated record that must keep the old name goes in its `ALLOW`, with the reason.

The speed-match routes (`speedmatch/analyze.py`) hold only the running order of blocks, by lower level device ID (naming-layers step 6). `build_routes.py` writes each block's name from the name store and its occupancy sensor from `tables.xml` into `speedmatch/routes.json`, with the IDs, which `analyze.py` reads with the standard library only, since the Pi's speed-match live publisher has neither hartlib nor `tables.xml`.

## Changing a level or a control point

- Move a control point to another level: the lower level's control points stay on level 1 (`build_station_sets.py` refuses another); a main or upper interlocking's level is its row in `interlockings.csv`. Change it and the `level` of its switches in `switches.csv` together; the check fails if they differ.
- A new `cp` value in the device master needs a desk area in `schematic/stations.csv` (a station row with that name and a `desk_code`) first, or the check fails.

## Adding a level

- **Data:** add `switches.csv` rows with the new `level` value and new switch numbers (numbers are never reused), and `interlockings.csv` rows with that level for its interlockings (the level checks in `layout_facts.py` and `check_layout_facts.py` read the lower level's control points only so far: level-unification step 4).
- **CATS:** the desks are generated from the schematic (`make desks`); for the USS board put the plant cells in `uss_board_plants.csv` and give each mast a `mast_cells.csv` row.
- **USS CTC:** this is not automatic. The board is one row of lever columns, column (N - 1) / 2 for plate N. A plate number no switch uses gets a blank column. How a second level fits the machine (a wider board, a second panel, its own columns) is a design decision still to be made. Until then `gen_ctc_track_plan.py` stops when `switches.csv` holds a level outside `USS_LEVELS`.

## What the check covers

`jmri/build/schematic/check_layout_facts.py`, in `factory/check.sh`:

- **Layout Editor:** turnout hardware and DCC address, layout turnout name and OS block, the leg the continuing sense closes to, and the stored block paths for both legs.
- **CATS desks** (`HART_CTC.xml`, `HART_ABS.xml`): the turnout on each plant, where the close and throw legs lead, which leg is Normal, that every desk block is a Layout Editor block, and that each named lamp is the `mast_cells.csv` mast for that cell and edge.
- **Masts:** each `mast_cells.csv` mast is in the device master and `tables.xml`, with one head (the one named) for d1 and two for h2.
- **Levels:** a control point's switches are on its level, every block's control point agrees with the switches whose legs reach it (throat blocks included), every `cp` has a row, and every mast and block resolves to one level.
- **USS CTC:** each code button's turnout, OS sensors, lever and signal levers. In both copies of the panel, each column's lever and points dot, and the track jewels and labels matching a fresh build from the CATS desk.

`KNOWN` in the check lists differences already reported to the owner, each by its exact message. They print without failing. Any other message fails, even on the same switch or track, and an entry that stops happening fails until someone removes it.

Derived files with a `--check` in `check.sh`: `www/data/tables-browser.json`, `www/data/layout-index.json` and `www/data/layout-index-cats.json` (the three JSON files are not committed since 2026-11-25, [ADR-036](../decisions/ADR-036-generated-views-not-committed.md): `--check` builds each in memory and runs its checks). The two committed layout PNGs carry a `render-inputs-sha256` stamp (`jmri/build/site/png_stamp.py`), a hash of what each is drawn from (panel geometry or desk track plan, and the renderer), so a PNG that needs re-rendering fails too; pixels are not compared because the renderers' fonts differ by machine; the CATS desks by `jmri/build/schematic/build_cats_panel.py --check`. Also `jmri/layouts/hart/data/schematic/signals.json` (both sections), by `jmri/build/schematic/build_signals.py --check` (from the `schematic/masts.csv`, each run checked against the plan graph in `schematic/inputs/`; skipped with a notice when the plugin submodule is absent, CI checks it out). The hand-kept device JSON and the two stale Designer CSVs are gone (2026-11-14); the layout index reads its devices from `tables.xml`. Hand-kept copies of track, block and mast names are held by `factory/audit/check_name_copies.py` (see the rename checklist).
