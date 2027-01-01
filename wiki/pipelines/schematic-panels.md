# Panels from the schematic

Every panel is drawn from the approved schematic: the switch hands, the signal plan, the device map for the main and
upper levels, the published schematic and station sheets, the CATS desks and the Layout Editor panel (built into
`tables.xml`). The schematic-maps plugin (`external/model-railroad-skills`) solves the sheet; the scripts in
`jmri/build/schematic/` turn it into each output. This replaced the AnyRail pipeline ([jmri-anyrail.md](../../archive/history/wiki/pipelines/jmri-anyrail.md)).

**Status:** Live. The Layout Editor cut-over (2026-11-16) and the CATS desks (ADR-023) are built this way.

**Layer files (level-unification step 3, 2026-11-20):** `jmri/layouts/hart/data/schematic/` holds one file per layer
kind, `plan_overrides.json`, `preferences.json` and `signals.json`, each with `"_sections": true` and a section per
sheet (`lower`, `main_upper`, the input names in `publish_draft.INPUTS`). The plugin reads the sections itself
(schematic-maps 0.1.49); `plan_overrides.json` holds only the owner's hand edits, and what the three builders write lives in `plan_generated.json` (same sections, T6b); `preferences.json` is split the same way, with the lower level's generated `detail_sheets` in `preferences_generated.json`: `layer_files.merged` is the view every output is drawn from (hand values win), and `layer_files.view` gives the plugin a merged folder under the shared cache; every hart script reads and writes them through `hartlib.layout.layer_files`, which keeps the JSON
format in one place and stops on a missing section or an old `<sheet>.<kind>.json` left beside the file.

**One block process (level unification step 5 parts 1 and 2, owner 2026-11-20):** the schematic-maps plugin's
`schematic/block_layer.py` makes the block layer of every level from the drawing (`device_map_schematic.py` gives it HART's names, overrides and masts): an OS block per switch (a single crossover's halves each their own,
`block_overrides.csv` kind `crossover_half`: lower level 7, 23 and 35 by their own detectors; the main level has no crossover since plan 5.6I, and one there would be virtual, keyed by the plan letter of the half's switch, block ID `os:<n>:A` or `os:<n>:B`, named OS
Switch <n>a and <n>b, half a keeping the switch's numbers in `block_numbering.csv`. Owner, 2026-11-28: "crossovers
need at least two blocks to set up properly", and a double crossover four, one per corner, as 225's OS Switch
225a-d were. A new main or upper single crossover gets its two rows. The CATS desks bind each such half to its block (`cats_panel.level_switch_bindings`, the plugin's switch `block`), as the lower level's halves are. With one block, JMRI's SML recorded the crossing
leg closed on both routes and a mast showed a sibling route's aspect), a block per track named by the plan's name, else by its end
switches, halves from `block_overrides.csv` kind `split` (every level, the owner's choice: the lower level's K-1 and K-2), helix blocks
by the same rule (each helix track's two pieces, the lower level's and main or upper's, cut at the level split, carry one plan
name, Helix Outer or Helix Inner, so they are one block, "Track <plan name>"; `plan_overrides.json` gives the names,
the lower level helix ends and the main_upper `helix` map, read by `hartlib.layout.railroad.read_helix_tracks`, which replaced
`helix_tracks.csv` on 2026-11-21), and parts. A part is a piece of track inside another block: a device-master row (`devices_field.csv` + `devices_generated.csv`, read by `hartlib.layout.devices`) with
`part_of` naming that block, role `part`, no occupancy row or detector of its own (the device maps skip it:
`hartlib.layout.devices.OUT_OF_MAPS`). That is the standard way to put a short piece in an OS
block. The rule, on every level: a track between two switches under 50 cm (`LINK_CM`) is part of the lower-numbered
switch's OS block (at a double crossover, the corner block of its leg), but where a home mast stands at a switch's
points facing it, part of the OS block at its other end, so the block boundary is at the mast (`block_pieces
.link_block`; a mast at both ends stops the build). On every level a part is a JMRI block, layout block and
track on the panel whose occupancy sensor is its OS block's (owner, 2026-11-20; today the main level has 10, the lower level 14).
Every level's carry their bean names in their rows: main and upper's, like their other blocks, IB:C3:<n> and
ILB<1000 + n> from `block_numbering.csv` (`hartlib.layout.block_numbering`, naming-layers step 8); the lower level's
(`device_map_master.part_bean_names`) IB:AUTO:<n> and ILB<n>, the next free number, never shifted. The masts read a part inside its OS block (`device_map_mast_place.plan`, as
`block_layer.Layer.bands` on main and upper) and face the JMRI block next to them (Mast 32R faces Track 29-31).
A part's block contents icon is optional on every level: `optional_block_contents` in `preferences.json` lists
every level's parts by block ID (the plugin takes the list from the preferences only, named in the merged view). Every track key of `preferences.json` (`min_cells` track
names, `turnbacks`, `track_labels`, the label options' track lists) and `stations.csv`'s `tracks` cell name tracks
by block ID since naming-layers step 5b; `hartlib.layout.layer_files.merged` and `railroad_facts.station_tracks` give them
the name store's names, so a rename in `devices_field.csv` changes neither file. A piece that `block_overrides.csv` marks `inside` stays inside its OS block with no JMRI or
layout block of its own (owner, 2026-11-20: the two halves of 35-39, in OS 35b and OS 39, so Mast 36RB's route
to Mast 81 is shorter than the wrong way round the Princess balloon, which JMRI's discovery otherwise follows
until its ttlSize and drops the pair). `data/schematic/block_overrides.csv` (a `level` column, rows of any level, a
`kind` per row) is the one file of the owner's hand facts about blocks: kind `split` (a track parted into two blocks
at its turnback, the owner's choice, not a rule), kind `track` (the wiring facts where the wiring says otherwise:
13-15 in OS 15, 23-31 in OS 31, 35-37 in 35a, a part per end for 1-3 and 35-39; `inside` yes on a track row keeps
the piece inside its OS block), kind `crossover_half` (the crossover halves with detectors of their own)
and kind `running` (a track the mast rules count as running track by the owner's word: the Princess balloon).
`hartlib.layout.hand_lists.read_block_overrides` reads it (through `block_override_rows.read_overrides`, which gives the rows to the plugin) and checks every row's shape for its kind, naming the file and line; it
replaced `block_exceptions.csv` and `block_splits.csv` (2026-11-21). What a reader sees for a track can differ from its
plan name: `preferences.json[main_upper]` `track_labels` (the schematic-maps plugin's sheet-wide preference, since
plugin 0.1.50; keyed by the lower level helix block's ID, which the merged view names) can map a plan name to the label drawn; none is set since 2026-12-28 (owner), so the helix tracks print Helix Outer and Helix Inner. The plugin draws it on every output it makes: the schematic and station sheets (helix letters
follow the labels, so H1 is still the outer track), the Layout Editor panel and the CATS desks; `levels_page` reads the
same key for the track-plan article. The desks' bindings stay keyed by plan name (Helix Outer, Helix Inner). `build_device_map.py` writes the lower level's block and occupancy rows
from it (written_by `build_device_map.py`). Since naming-layers step 7 every level goes one row path: the builder makes
each device's row from the plan (the lower level's turnouts, aliases and feedback for each switch of the lower level plan graph)
with the same row makers (`jmri/build/schematic/device_map_rows.py`), then puts the owner's row of its device ID in
`devices_field.csv` over it: on the lower level the system and layout-block names, comment, stop, notes, detector and an OS
block's control point; on any level the user name. A device with no field row keeps the generated values (a lower level
block is numbered as a part is; a lower level turnout is bound to its address), so a missing owner row no longer stops the
build. The node, wiring and the detector's part of the comment (`{occupancy}` in the field text) come from
`wiring.csv`, so a moved pin changes no hand file; a lower level device with no `wiring.csv` row stops (the lower level's nodes
are as built). A lower level block change made in PanelPro is carried by hand into those three data files and the field
row.

A swap is one row edit (naming-layers step 14, builder merge step 8; ADR-028): a main or upper turnout, detector or
signal head gets its physical name by its `devices_field.csv` row alone (its `jmri_name`, the LCOS address; the assignment
follows the name unless the row gives one). A switch's rows take their shape from its turnout's assignment, not its level
(`device_map_rows.switch_shape`, `follow_swaps`): a field turnout's LCC alias becomes a turnout of its own (MTT<dcc>)
and its feedback rows its planned M2S sensors (TWOSENSOR), and a swapped detector is wired. The beans, the railroad and
device-master checks, `check_layout_facts.py` and the CATS desks then bind the physical names
(`jmri/build/schematic/tests/test_swap_by_row.py` swaps Switch 107 and BS 107-109 in a copy). The swap changes the SML
discovery base (`sml-current` stale: the Mac's `make panels` rediscovers) and the desks' approval fingerprints, which
hold the bindings (`check_approved.py`: the owner approves, or the swap is reverted). A swapped head brings its mast
with it (`device_map_rows.mast_on_heads`: the mast stands on its heads' JMRI names), masts.csv takes the wired head as
its row's planned one (`level_masts.read`), and it is a Digicon head by its row's assignment (`wiring.digicon_rows`,
`field_heads`), so `signal_coordinator.py` drives it (`jmri/build/schematic/tests/test_swap_by_row.py` swaps Mast
108R's heads). The PanelPro smoke test holds a block on a field sensor to the one its tables bind
(`level_devices.field_detected`, passed by `run_panelpro_smoke_test.sh`). It loads a temporary copy of
`tables.xml` whose `preference:jython/` scripts are this checkout's own (`panelpro_profile.py checkout-scripts`), not the
copies the last deploy installed. The run is on a throwaway copy of the profile and user files whose MQTT connections
name a private, empty mosquitto the run starts on this computer and stops again (R74). It refuses to start PanelPro
otherwise, and fails on any topic PanelPro published there that a load and quit may not (`tools/hosts/panelpro_sandbox.py`).

Main and upper wiring goes one way: the device map's rule proposes it in `devices_generated.csv` on every build, `make wiring-freeze` is the only writer into `wiring.csv` (a control point's proposal copied in as wired rows), and for a frozen control point `build_device_map.py` reads `wiring.csv` (`hartlib.layout.wiring.held`) and proposes nothing. `check_wiring_frozen.py` (in `check.sh`) fails on any other change to `wiring.csv`. `wiring.csv` is an input of the device map because it reads it, and the freeze is no step.

The device master is two files (ADR-029 amendment, built 2026-11-21): `devices_generated.csv`, every row the builders
make, written only by `build_device_map.py` (every level's rows, masts and heads too since naming-layers step 12)
and `panel_items.py`, and `devices_field.csv`, the
owner's cells keyed by level and device ID since naming-layers step 4 (`hartlib.layout.devices.KEY`, `FIELD_COLUMNS`; the user
name is an owner's cell) and a Store's level-less devices. Each write lists its new and gone IDs against the last
generated file, stops on a gone ID that holds owner's cells, lists the Operations Pro copies of a renamed device's old
name and warns on a mast rename (`hartlib.layout.device_changes`).
`hartlib.layout.devices` merges them into the one view every reader gets. A builder reads the owner's cells from the field
file, never back from its own last output; its one read-back is its name numbering (`devices.allocated_names`: a
part's block numbers, a virtual mast's ordinal), so a name never shifts. A builder that would drop a key the field
file names stops: rename or remove the field row. `split_store.py` writes only the field file. Main and upper write their part rows the same
way (10 links). Block lengths: JMRI's block takes the operating length on every level, the measured length in
`block_lengths_measured.csv` (`infer_block_lengths.py`) where there is one, else `block_lengths.csv`'s `plan_in`
(`plan_lengths.py`); the drawings, masts and signals take the plan length only (`hartlib.layout.block_lengths`, ADR-039 lane L8). Pinned by
`tests/test_block_layer.py` and the plugin's own.

## Run

```bash
make panels           # rebuild every output, in order; stops at the first failure
make panels CHECK=1   # check every output; names each stale one
make desks            # only the CATS desks, then validate them
```

`jmri/build/schematic/build_panels.sh` runs the steps of `factory/pipeline/panels.toml` (ADR-037), in its order, which the loader checks (each writer before the steps that read its file); the table below is checked against it (`jmri/build/schematic/tests/test_build_panels.py`):

| Step | Script | Writes |
|------|--------|--------|
| permanent-numbers | `build_permanent_numbers.py` | `permanent_numbers.csv`, the permanent number of every switch, mast and block with the ID it has in this plan, and `switch_pieces.csv`, what each switch is recognised by in a new plan (`plan_switches.py`; [ADR-033](../decisions/ADR-033-generated-then-owner.md#amendment-2026-12-29-permanent-numbers)); in `devices_generated.csv`, `block_lengths.csv` and `block_lengths_measured.csv`, the same IDs on the last run's rows. First, because every later step finds the rows of `devices_field.csv`, `wiring.csv`, `mast_nodes.csv` and `switch_nodes.csv`, and the switches, blocks and masts the hand lists name, by the numbers. The new IDs come from the last ones, the plan's switches and their numbers in `plan_overrides.json`, and which way each mast faces from the main route and `direction_breaks`. It reads the private plan file; without it the numbers are left as they are. It stops on a wired or owner-set device it does not recognise |
| hands | `build_hands.py` | the hands of `switches.csv`'s plan rows, from the plan graph (owner rows are left alone) |
| station-sets | `build_station_sets.py` | in `plan_generated.json`'s `lower` section the `control_points`, `stations` and `station_tracks` keys, in `preferences_generated.json`'s `lower` section the `detail_sheets` key, from `stations.csv` (the control points are its desk areas: the stations that share a `desk_code`, a nested station's switches its own) and `sheets.csv`; the same keys of the `main_upper` sections once `stations.csv` or `sheets.csv` has a main or upper row. Detail: [Row station-sets: what it checks](#row-station-sets-what-it-checks). |
| main-route | `build_main_route.py` | the `main_route` key of `plan_generated.json`'s `main_upper` section and, for the lower level, `name_main` (the runs of the tracks on a main line, `1A-23A`, which the name store flags main in the plugin's `name` edit); for both, `milepost_route` from the lines marked `count`. Detail: [Row main-route: how the routes are found](#row-main-route-how-the-routes-are-found). |
| device-map | `build_device_map.py` | `devices_generated.csv` (reading `devices_field.csv`): the levels 2 and 3 rows (level 3 is empty; a main or upper block's `jmri_name` and `layout_block` copied from `block_numbering.csv`, today's numbers, owner 2026-11-23: `hartlib.layout.block_numbering`, naming-layers step 8; every main and upper row whose bean takes them carries its `start` and `bean_comment`, naming-layers steps 9 and 11), the lower level's block and occupancy rows (the one block process, below), and the `control_points` and `stations` keys of `plan_generated.json`'s `main_upper` section (`build_station_sets.py`'s once `stations.csv` has a main or upper station), which the schematic reads |
| new-numbers | `build_permanent_numbers.py --new-devices` | in the same two files, the numbers of the blocks and masts that are new in the plan, from the rows device-map just wrote |
| plan-lengths | `plan_lengths.py --check` | nothing: stops when `block_lengths.csv` (`level`, `id`, `plan_in`, `note`; no names, ADR-039 lane L8) no longer matches the AnyRail plan of `plan.json` (the track runs need the private plan file; without it only the OS rows, from `parts.json`, are checked). `make panels` writes them itself only when device-map held the lower level's masts for want of a length; otherwise run `plan_lengths.py` by hand ([A new plan](#a-new-plan)). After device-map: it finds the OS blocks in the device master, so it checks the blocks device-map just wrote |
| masts | `build_masts.py` | `masts.csv`, every level's masts with a `level` column (hartlib.layout.level_masts), from the mast and head rows of the device master, which `build_device_map.py` writes for every level (naming-layers step 12: the lower level's by `device_map_as_built_masts.py`, a wired head and the owner's mast names found by ID). It reads the lower level's plan facts (where the drawing puts each mast) from the same plan, and stops when the master's lower level masts are not the rule's. After device-map, whose rows it reads |
| panel-items | `panel_items.py` | the status beans' rows of `devices_generated.csv` (`written_by` `panel_items.json`: Bridge HBLOOP, SML Mode, Track Power and IH9990, the icons `panel_status.py` drives), from `schematic/panel_lamps.csv` (the lamps, read by `hartlib.layout.hand_lists.read_panel_lamps`) and `panel_items.json` (the items that show them). Before `tables`, which reads them; an edit to either file reruns it |
| signals | `build_signals.py` | `signals.json` (a section per sheet) from the plan graph and `masts.csv`: the lower level's rows by their plan facts, main and upper's placed from the plan graph. After masts, so one run draws the masts it writes; nothing before it reads `signals.json` (device-map and masts give the same outputs with every signal dropped from it), so there is no cycle |
| head-plan | `build_hart_signal_heads.py --wiring-only` | `jmri/layouts/hart/output/signal_head_plan.csv` from `wiring.csv`'s wired heads (`--check` compares in memory). The CATS desks read its templates, so it runs before `cats` |
| schematic | `publish_draft.py` | the schematic sheets and station pages |
| sml-current | `check_sml_current.py` | nothing: stops when `data/schematic/discovered_sml.stamp` (the sha256 of the discovery base `run_sml_discover.sh` discovered on) is not the base the sources give now (`build_tables.py --base-hash`). A write on the Mac then discovers itself ([SML discovery in a run](#sml-discovery-in-a-run)). Runs in both modes, before `tables` |
| tables | `build_tables.py` | `output/tables.xml`, the file PanelPro and CATS load (ADR-029: an output): the template, every level's beans of the device master and the startup LogixNG (`hartlib.layout.tables_build.base`), the Layout Editor build, which adds the panels (`build_layout_le.build`, in memory; detail: [The Layout Editor build](#the-layout-editor-build)), the discovered Signal Mast Logic (`data/schematic/discovered_sml.xml`, written only by `run_sml_discover.sh`) and the Digicon boot rule, in a fixed envelope. Detail: [Row tables: check and Store handling](#row-tables-check-and-store-handling). |
| device-master | `check_device_master.py --check` | nothing: checks every level of the device master against `tables.xml` and the schematic, after `tables` writes it, with one set of rules for every level (a rule that reads a file only one level has is that file's, not a level test). Detail: [Row device-master: which rows are read how](#row-device-master-which-rows-are-read-how). |
| cats | `build_cats_panel.py` | `cats/panels/HART_CTC.xml`, `HART_ABS.xml` and `HART_CTC.bindings.json`; it runs after `tables`, whose turnouts, sensors and masts the desks read. The bindings for every level come from one builder, `cats_panel.py` (facts in `cats_panel_facts.py`, header and plate in `cats_panel_dress.py`, the look step in `cats_panel_look.py`). The station names are the sheet's own, from the same solved stations, on the side `station_side` gives unless `desk_station_side` says otherwise (owner, 2026-12-28): each over or under the columns of its switches, on that side, in the free cell nearest that spot, on both desks; the desk never grows, and a name with no free cell stops the build (`cats_panel_dress.station_plates`). Each helix track ends in a coil, a CATS `IMAGE` of `jmri/resources/misc/cats_helix.png`, which the deploy points at the host's user files (`rewrite_button_icon_paths.py`), with the sheet's tag for the track, H1 or H2, past the coil. A track that ends at a connector runs `desk_link_run` cells on, its label past the end |
| approved-desks | `check_approved.py cats-ctc cats-abs` | nothing: stops the run when a desk no longer matches the fingerprint the owner approved |
| approved-live | `check_approved.py le-panel` | nothing: stops when the live panel in `tables.xml` changes structure. `approved_le_panel.sha256` (the fingerprint) and `approved_le_panel.structure` (the structure, `le_structure.py`) are the Layout Editor approval (owner, 2026-11-22, #958; structural since 2026-12-12, R21: [The Layout Editor build](#the-layout-editor-build)), checked by `make panels`, `check.sh`, the deploy gate and `run_sml_discover.sh` (`HART_TABLES_REVIEW=1` for a review) |

`check_wiring_crosswalk.py` (run by `check_layout_runner.py` in `check.sh`) holds every level's masts in `tables.xml`, hidden masts included, to `masts.csv`: system name, user name, class and heads. It replaced the `signals-sync` step (`sync_signals.py --check`) on 2026-12-21; `build_tables.py --check` compares `tables.xml` with the generator only, so it does not see the generator disagree with `masts.csv`.

Each step reads the plugin's cache (`.cache/hart/schematic` in the main checkout, shared by every worktree), so a run after a small change redoes only what that
change reaches. `factory/check.sh` (and so CI) runs each step above as a job of its own, `panels-<step>`, with its `--check` arguments (ADR-037 stage 6): the same
list as `make panels CHECK=1`, read from `factory/pipeline/panels.toml`. A `check.sh` run runs every job (ADR-037, amendment of 2026-12-04).

### Row station-sets: what it checks

Stops with file, line and station on an unknown switch, a lower level switch in no desk area, stations that partly overlap, a switch in two nested stations, a missing or double desk code, or a sheet naming a station that is not there

### Row main-route: how the routes are found

Both from `main_lines.csv`, one file with a `sheet` column (lower or main_upper), read by `hartlib.layout.hand_lists.read_main_lines` (stops by block ID, named from the name store). Main and upper: worked out from its main_upper rows (the two main lines by helix end, end switch, turnback and double tracks) and the plan graph; stops when a stretch has two equally short ways or a pair of switches has two tracks nobody declared; lower level: from its lower level rows, each line naming the junctions it passes (a track must join each to the next; `count` yes marks the lines the mileposts run along)

### The Layout Editor build

`build_tables.py` calls `build_layout_le.build(as_live=True)` in memory; nothing writes a copy of the panel beside `tables.xml`. The trial copies (`output/trial/tables_cutover.xml`, `tables_cutover_staging.xml`), their fingerprints (`approved_le_candidate.sha256`, `approved_staging.sha256`) and the staging guard are retired (owner, 2026-11-22): the fingerprint of the "HART Railroad" panel in `tables.xml` (`check_approved.py le-panel`) is the one approval check. `build_layout_le.py` run by hand builds in memory and prints what the panel holds. The three-level panel is drawn at one grid from the page's preferences (lane SA-0, 2026-12-12): across, the plugin's cell times `le_stretch`'s factor (1.06767578125, the grid the panel had when the lower level was drawn alone first, so the panel did not move); down, `le_row`. The plugin's `check_stretch` stops the build when the panel's shape drifts from `le_window`'s, naming the factor that would fit. The lower level is no longer drawn alone: its names come straight from the lower level device map, and the gap under it for the status cluster is read off a first three-level drawing. `le_structure.py` compares the structure of two panels (`python3 jmri/build/schematic/le_structure.py OLD.xml NEW.xml`): the turnouts, block graph, masts (facing and protected blocks through the plugin's `slots`), labels (the nearest drawn block), block contents icons, panel items, hidden joins and end bumpers, without coordinates or generated idents. A panel whose fingerprint drifts but whose structure is the approved one passes `check_approved.py le-panel` with a note, and an agent records it with `check_approved.py --restamp le-panel` once the strict audit, mast, SML and layout-facts checks pass; a change of structure fails and goes to the owner (R21). It is built on the generator's base (`hartlib.layout.tables_build.base`: `data/tables_template.xml` and every level's beans of the device master; ADR-029), never on `tables.xml`. One bean process for every level (naming-layers step 11, builder merge step 5): `tables_build.master_beans` makes each bean from its row's columns (its name is the row's `jmri_name`, or `system_name` on a field turnout; its comment the row's `bean_comment`, else its wiring columns'; feedback, LCC alias and startup state by column), and the plugin's `schematic.jmri_xml.start_logixng` puts the startup LogixNG around the startup actions (the virtual detectors' Inactive, a virtual turnout's Closed or Thrown, from each row's `start`); `check_device_master.py` holds `tables.xml` to the rows. The build adds no bean: a band's level comes from its plan-overrides section and says only where its names come from (the lower level's from the lower level device map, `le_common.STAGING_LEVELS`), and `le_tables` keeps the numbering checks on the main and upper blocks drawn (`check_level_blocks`: a stale `block_numbering.csv` row, a retired block drawn again, a row with no names, a block with no occupancy sensor). Main and upper bean comments are in the lower level's form since step 11 (owner, 2026-11-23; `device_map_rows.bean_cells`). One mast check (the schematic plugin's `mast_check.check_masts`) and one bound-names check (`le_tables.check_bound`) cover every level. The viewing trials (`tables_layout.xml`, `tables_layout_staging.xml`) are retired (owner, 2026-11-17): `build_layout_le.py` without `--as-live` stops with an error

One reader of the drawing's keys (naming-layers step 13, builder merge step 7): `hartlib.layout.drawing_keys` turns every level's turnout and block rows' `trial_name` keys into device IDs, and names each piece by its ID's row in the merged view (the owner's name, else the generated). `le_names.device_names` (main and upper), `device_map_as_built_reader.load` (the lower level) and the CATS desks (`cats_panel.drawn_keys`: balloon-loop halves and parts) read it, so a main or upper loop half drawn on the desks takes the name store's name by ID. Since step 14 the desks' block names (`cats_panel.device_name`, `inside_os`) and the tracks the masts face (`level_signals`) are found through the same reader. The drawing side stays per level: the lower level's pieces carry k/n blocks and its masts and switch facts, main and upper's carry the crossover insides, connectors and lengths.

### The band panels

`tables.xml` also holds a Layout Editor panel per band of `plan_overrides.json`, today "Lower Level", "Main Level" and "Coke Works" (owner, 2026-11-22 and 2026-12-28), after the "HART Railroad" panel, which stays as approved. `hartlib.layout.bands` names each by its band's title and orders them by level, then height; every reader takes the list from there; `build_tables.py` writes it into `hide_band_panels.py` below, which runs inside JMRI. `jmri/build/schematic/band_panels.py` makes them in `build_tables.py`, after the Layout Editor build: each is a copy of the built panel trimmed to one band, with nothing drawn again. Each element's band comes from the build's own objects (turnouts, track segments, points and shapes by ident, mast icons by mast, block contents icons and labels by text and spot). The panel items and the level titles go to the band whose area they stand in: a band's area runs from the bottom of the band above it to the bottom of its own box, and for the lower level down to the panel items' bottom. An element in no band or in two stops the build. The hidden joins between bands (the two helix tracks and the track between 127 and 129) are left out; each of their end anchors becomes an `EDGE_CONNECTOR` point naming the other band panel (`linkedpanel`) and the anchor at the far end (`linkpointid`). A join is inside one block, so the connector carries no mast. Each band is moved up by one translation so its topmost element stands 40 px (`MARGIN`) below the top of its panel, and the panel is its band plus 40 px below (owner, 2026-11-22: each window opens on its own track, with room the packed full panel lacks). In the "Hide windows on start" LogixNG of `data/tables_template.xml`, IQC:AUTO:0005 runs `jmri/layouts/hart/scripts/hide_band_panels.py`, which waits for the windows to open and hides them (a Window Management Hide fires before the Layout Editor load shows them). Stock SML discovery on the four panels gives the same pairs as on the one (2026-11-22: 69 sources, 177 destinations). Tests: `jmri/build/schematic/tests/test_band_panels.py`.

**Window sizes on the hosts.** JMRI keeps each window's size, position and zoom in the profile's `user-interface.xml` and uses it over the panel's `windowwidth`/`windowheight` in `tables.xml`, so the sizes the build sets only seed a profile that has never opened that window. Every Pi and Windows deploy therefore sets each saved panel window's width and height to the installed `tables.xml` after it installs the tables (decision 2026-11-26 by the owner): `tools/hosts/pi/apply_hart_package_local.sh` and `tools/hosts/windows/apply_hart_package_local.ps1` run `tools/hosts/panel_window_sizes.py` over `hartlib.control.jmri_profile`, which also holds the `profile.xml` Start Up edits. The Pi step edits the `HART_PI_PROFILE` profile, Windows the one `resolve_jmri_profile.ps1` finds. Positions and zoom stay as the owner left them. When something changes the file is kept first as `user-interface.xml.hart-<stamp>.bak` and the changed panels are printed. A profile with no `user-interface.xml`, or a panel with no saved window, is skipped with one line. JMRI rewrites the file while it runs and when it quits, so the step is skipped with a message while JMRI runs on that host (on the Pi, a PanelPro quit with `pi_quit_panelpro.sh --for-deploy` is closed when it runs); Windows also skips it without Python 3. By hand, with JMRI closed: `python3 tools/hosts/panel_window_sizes.py <user-interface.xml> [--check]`.

### Row tables: check and Store handling

`--check` (also in `factory/check.sh`) fails on any difference. A PanelPro Store is never copied over it: `make tables-pull` keeps it in `media/pulled-stores/` in the main checkout, and `split_store.py` splits it into the template and the device master (R9d: the owner's settings kept, device changes reviewed, the repo wins on what the build makes). `--discovery-base` writes it with no Signal Mast Logic, for `run_sml_discover.sh`

### Row device-master: which rows are read how

The lower level rows that carry no `written_by` (turnouts, feedback) are kept by hand and read against the lower level band here, as are the lower level's block and occupancy rows, which `build_device_map.py` writes; `masts.csv` and the lower level mast and head rows are generated (masts above), and the main and upper rows are `build_device_map.py`'s, whose `--check` reads them against the drawing

## SML discovery in a run

When `sml-current` says stale (exit 4), a write on the Mac runs `run_sml_discover.sh` itself (PanelPro, about 3 min) and checks again (owner, 2026-11-24). Off the Mac, in CI, while the operating flag is set, with `HART_TABLES` set, with `HART_SML_AUTO_DISCOVER=0` or while another run is discovering, it stops and names the command. The script's own refusals (PanelPro or CATS running, an unapproved panel) stop the run; a refused discovery leaves `tables.xml` as it was.

## A memory, clock or setting change

For a memory or clock change, use `jmri/build/schematic/template_edit.py` instead of a Store. It edits `data/tables_template.xml` (memories, the clock, blockrouting, Signal Mast Logic delay and the default turnout and block speeds) in the form JMRI writes, then runs `build_tables.py` and its `--check`: `template_edit.py list`, `memory add|set|remove`, `clock set rate=2.0`, `setting set blockrouting=no`. `--dry-run` shows the change and writes nothing. A memory's value is not kept in the template (a Store drops it). LogixNG parts and anything else a Store brings still go through a pull and `split_store.py`.

## After a run

- `tables.xml` changed: `make panelpro-test`, then deploy (AGENTS.md close-out).
- A schematic drawing changed: keep a picture of the new version in `media/schematic-evolution/` (`jmri/build/schematic/evolution.py`).

Detail: [`docs/ops/schematic-system-draft.md`](../../docs/ops/schematic-system-draft.md)

## A new plan

The steps for a new AnyRail plan, in order, from the root of a worktree with the plugin submodule checked out (`git submodule update --init external/model-railroad-skills`).

1. **`make plan-swap PLAN=<file.any> VERSION=5.6N`** (`jmri/build/schematic/plan_swap.py`). Commit or undo other changes first, so the list of changed files is the plan's alone. It:
   - sets `file` and `version` in `jmri/layouts/hart/data/schematic/plan.json`. The plan file itself stays outside the repo, and `file` is its path under `~/Documents/Layout`. For a plan kept elsewhere, set `ANYRAIL_PLAN` to it for any command you run by hand;
   - reads the parts list and the two plan graphs (`inputs/parts.json`, `lower.json`, `main.json`) with the plugin, and keeps the node and edge ids of the track that did not change. The two levels part at -5 cm, since a helix is cut 5 cm under the level it reaches (`Shape.cut_cm` in `plan_shape.py`; `levels_svg.py` writes the height found to `levels_meta.json` as `cut_cm`);
   - gives each switch that moved its switch number and its permanent number at its new place. It knows the switch by the GUID AnyRail keeps on the piece, with the same kind and hand. A GUID that is missing (an older plan such as 5.3c has none on its switches), gone from the new plan or on two pieces carries nothing. The GUID comes before any place in `plan_overrides.json`, and the command says when it changes a place that a hand or an earlier run gave; a place set by hand counts only for a switch with no such GUID. So renumbering a switch on purpose is a change of its own, made and committed apart from a swap. A new piece of the same kind and hand at a switch's old place keeps the switch number and the permanent number, and the command says so. A switch with no place, or whose place now holds another switch, is listed with the ones it may be and the hand files that name it, and each switch of the new plan with no number is listed too;
   - runs `make panels`, writes the block lengths (`plan_lengths.py`) when they are stale, and after a run with no stop writes the level drawings and track lengths;
   - lists the changed files by folder, the hand edits left and what the owner must answer or approve. It approves nothing and deploys nothing.
2. **After each hand step or approval, run the same command again.** It starts from the plan on main each time and keeps your hand edits. If the decks moved, change the `levels` rows of `plan.json` too (each level's name and about how high it lies, in cm); the decks, grades and helixes themselves are found in the plan (`jmri/build/anyrail/plan_shape.py`).
3. **Hand data.** Change what the plan moved. Files are in `jmri/layouts/hart/data/schematic/` unless a path is given. These files name a switch, block or mast by its permanent number (`N0027`, from `permanent_numbers.csv`), so a renumbered switch is one edit, its `label` in the `relabel` edit. A new device is named by its switch number or ID until `make panels` has given it a number.

| File | What a plan moves |
|------|-------------------|
| `plan_overrides.json`, `relabel` edits | for a switch the command could not place: its position in `places` (`cm`, `z`) and its switch number (`label`, the one place that holds it); one switch must be at each place |
| `plan_overrides.json`, `levels`, `helix`, `helix_side`, `helix_to`, `end` edits | bands and the switches assigned to them; the helix switches, blocks, sides and ends |
| `stations.csv`, `interlockings.csv` | the switches and tracks of each station and control point |
| `sheets.csv` | the stations on each station sheet |
| `main_lines.csv` | the switches and tracks each main line runs through |
| `block_numbering.csv` | main and upper blocks: a new one gets a row (`numbered_as` or `append_order`), a gone one a `retired` row |
| `../switches.csv`, `block_overrides.csv`, `preferences.json` | the rows and settings of a new or gone switch or block |
| `../devices_field.csv` | nothing for a renumbered switch: every row finds its device by its permanent number, and its names and comments give that number (`OS Switch N0027`) |
| `../wiring.csv` | the node and pins of a new device; a lower level device with no row stops the build. A renumbered or turned device keeps its row |
| `factory/data/retired_keys.csv` | a row for each key that went with its device, not one that changed because a switch was renumbered ([Retiring a key](../../factory/data/README.md#retiring-a-key)) |

4. **What `make panels` rebuilds.** It rebuilds what its inputs changed; a drawing whose fingerprint still matches is left as it is. A new lower level block gets its length and its masts in the same run.
5. **Where it still stops.** Do the hand step, then run the command again.

| Stop | Hand step |
|------|-----------|
| A place id is gone from `stations.csv` or `interlockings.csv` | Take it out of the rows of `devices_generated.csv` and `masts.csv` that name it (delete a row whose device went too), then run `python3 jmri/build/schematic/build_device_map.py` |
| `permanent-numbers` lists wired or owner-set devices to settle | Ask the owner for each, then run `build_permanent_numbers.py` once with every answer, added to the command that `make plan-swap` lists for the switches it carried: `--same N0012=30400` or `--retire N0012`. For a block the answer may be its ID in the new plan. The readers then stop on a hand file that gives a retired number: remove the row, or give it the new device's number |
| An earlier run retired a switch that this plan has again (nothing is written) | Run the `git restore` command it prints, which puts `permanent_numbers.csv`, `switch_pieces.csv`, `devices_generated.csv` and the two block length files back to main's. Put back by hand the rows taken out of other hand files for that switch, and give the owner's `--same` and `--retire` answers given since then again |
| `plan_lengths.py` says rows of no drawn block | Delete those rows from `block_lengths.csv` |
| Discovery says the Layout Editor panel is not the approved one | `HART_TABLES_REVIEW=1 make panels` |
| `approved-desks` or `approved-live` | The owner's approval (step 8), then run again |

6. **Signal Mast Logic.** `make panels` on the Mac runs discovery itself when it is stale ([SML discovery in a run](#sml-discovery-in-a-run)).
7. **Track plan page and band panels.** The command writes the level drawings (`jmri/build/anyrail/levels_svg.py`). The site build makes the page from them (`levels_page.py`); it is not committed (ADR-036). If the bands changed, change `BAND_PANELS` in `jmri/layouts/hart/scripts/hide_band_panels.py`; a test holds it to the data.
8. **Approvals.** A changed panel or desk goes to the owner (the [panel-approval skill](../../.claude/skills/panel-approval/SKILL.md)); `check_approved.py` records it.

## Inputs: three layers

Every output reads the same three kinds of input, kept apart under `jmri/layouts/hart/data/schematic/` (moved here from the schematic-maps hand-off, 2026-11-18). Only the first two are the product.

1. **Plan overrides.** Facts about the railroad that AnyRail's plan does not hold or holds wrongly. They override the plan and every output uses them (schematic, CATS, station pages, Layout Editor).
2. **Generation.** Rules that turn plan plus overrides into a clean, stretched-out main line and track plan with no hand input.
3. **Preferences.** The owner's choices about how one sheet looks. Optional, applied last, never needed for a correct drawing.

Test of the separation: with layer 3 switched off, layers 1 and 2 alone draw all three levels with no crossings or overlaps, the main line straight through every switch, and yard ladders stepping diagonally with their tracks level. The plugin (model-railroad-skills PR #18, 2026-11-13) reproduces the approved sheet from the three layers with no hints.

### Layer 1: plan overrides (fed over the AnyRail plan)

Source of track, lower level (`inputs/lower.json`, parts list `inputs/parts.json`): the `.any` file of the plan `plan.json` names, read by the plugin's `schematic plan PLAN.any OUT --z-range LOW HIGH --like OLD_GRAPH`, which keeps the old graph's node and edge ids. Its T names are the plan's part numbers.

Source of track, main level (`inputs/main.json`): the same `.any` file and parts list as the lower level ([ADR-046](../decisions/ADR-046-anyrail-5-6e-master-plan.md)), read by the plugin's `schematic plan` command; each level's graph takes its share of a helix track up to the -5 cm cut (`anyplan --cut -5 --stubs`). T names are the plan's part numbers. Both decks (the low line at 0, the high line at 10.8 cm) are level 2; level 3 is empty. The bands are Main and Coke Works, split between 127 and 129 (`levels.bands` and `levels.assign` in `plan_overrides.json`).

| Override | Lower level | Main and upper |
|----------|---------|----------------|
| Switch numbers for plan parts | A `relabel` edit in the `lower` section: 1 to 39, odd only, each switch by its position in the plan (`places`: `cm`, `z`, `label`), since the plan's T numbers change on every save. `hartlib.layout.relabel_places` finds each in the plan graph and stops unless one switch is there. The halves of 7, 23 and 35 share a number, so each has an `alias`, its letter | Owner's numbers (2026-12-28), a `relabel` edit by `places` in `plan_overrides.json`'s `main_upper` section: main level 101 to 145, odd only. Level 3 is empty. Detail: [Main level switch numbers](#main-level-switch-numbers). |
| Not built | None since 5.3c (it has no crossover T41/T43) | — |
| Built but not in the plan | None since 5.3c: it draws the Switch 7 crossover, Switches 13, 11 and 9 with EH-1 to EH-3, all left-hand; they are relabelled and named like the rest | — |
| Moved | — | None |
| Heights | — | None: the high line is at 10.8 cm (4.25 in) in the plan |
| Track names | Main West, West Ext, East Ext, Main East, East Lead, Brick-Plane, Scale, Barn, S-R, S-1 to S-4, K-1, K-2, W-1, W-2, EH-1 to EH-3 | None yet |
| Track ends | W-1, W-2 and EH-1 to EH-3 bumpers | — |
| Helix tracks | From Switch 39: Helix Outer (H1). From Switch 37: Helix Inner (H2) | From Switch 101: Helix Outer (H1). From Switch 125: Helix Inner (H2) |
| Main route | Main West, West Ext, Brick-Plane, East Ext, Main East, East Lead, the two throats from 35 to 37 and 39, both helix tracks | Helix Outer, then Switches 101, 105, 107, 109, 115, 121, 123 and 125, then Helix Inner (`main_lines.csv`) |
| Stations | Brick (1, 3), Plane (5), Barn (7), South Yard (15–21), East End (23–33), Princess (35–39), Engine House (9–13), the desk areas of `stations.csv` | Kosmos Cement (101–105), Calgon Carbon (107), McKees Rocks (109, 111), Aristech Chemical (113–121), A. Stucki Co. + Ferrell Gas (123–127), Shenango Coke Works (129–133, 139, 141, 145), North Yard (135, 137, 143) |
| West end | W-1 | — |

Also a reader rule, not an override: two track ends on the same spot in the plan are one track and are joined (two pairs in 5.3b, one of them the main level's loop at T204).

Hands and legs of the lower level switches 5.3b lacked were taken from the Layout Editor panel in `tables.xml` (owner, 2026-11-13); plan 5.3c and the plans since ([ADR-046](../decisions/ADR-046-anyrail-5-6e-master-plan.md) and its amendments) draw them the same way:

| Switch | Hand | Straight leg | Diverging leg |
|--------|------|--------------|---------------|
| 7 | Left-hand crossover | Scale to Barn; East Ext to Main East | The crossover |
| 13 | Right | Barn | Switch 11 |
| 11 | Left | EH-1 | Switch 9 |
| 9 | Right | EH-3 | EH-2 (its normal route: the panel's continuing sense is thrown) |

Where they sit along their runs comes from the plan lengths in `block_lengths.csv` (`plan_in`, `plan_lengths.py`; owner, 2026-11-20): every block is drawn to its plan share, and the measured lengths never move a mast.

Direction: each section's `direction_breaks` lists the runs where direction turns back (run keys, lower end first: lower level `1A-23A` and `37C-39C`; main_upper none). The plugin's `direction_breaks.py` (`plan_directions.py` gives it HART's lists and plans) carries one direction over the plan's switch-to-switch tracks with `orient.colour`, reversing it at those runs. Each group of switches then takes its sign from the main route (main_upper: most of its switches agree with `direction.east`) or, with no main route, from `left_end`, whose track leaves its switch westward (the lower level). A mast's `dir`, its L or R letter and the order of the bumper masts' $ ordinals come from this, never from the drawing (the plugin's `mast_rule.home_masts` and `mast_plan.virtual_masts`). A turnback in `preferences.json` moves where the drawing folds and leaves the masts alone. The seed gives each switch the direction its band's `rail` had (`tests/test_plan_directions.py`). On main and upper that rail came from the main route, not from the drawn folds (201A-219B, 227C-241B). `hartlib.layout.layer_files.view` leaves the key out of the plugin's folder, so it never changes the solve or its cache key. A split track's two halves still need the drawing to fold it (`block_layer.loop_halves` stops when it does not).

Block IDs follow the drawn pieces (`device_map_level_keys.lower_level_keys` and `level_keys`), so a turnback moved in `preferences.json` can change a block ID, and the device-map step stops. The pin that held them (FI-2, #2912) was removed on 2026-12-21; how to restore it is in the [archived fold-ids page](../../archive/history/wiki/projects/fold-ids.md).

#### Main level switch numbers

Odd only, 101 to 145, west to east along the main, then the Coke Works (owner, 2026-12-28). The three-way is two switches, 135 and 137. There is no crossover on the main level. Keys 101 to 131 of plan 5.3c, never built, are used again.

| Plan number | Switch number |
|-------------|---------------|
| 02 | 101 |
| 05 | 103 |
| 01 | 105 |
| 03 | 107 |
| 07 | 109 |
| 24 | 111 |
| 13 | 113 |
| 10 | 115 |
| 12 | 117 |
| 11 | 119 |
| 09 | 121 |
| 06 | 123 |
| 08 | 125 |
| 04 | 127 |
| 21 | 129 |
| 22 | 131 |
| 14 | 133 |
| 15 | 135 and 137 |
| 18 | 139 |
| 20 | 141 |
| 16 | 143 |
| 19 | 145 |

#### Main level look

The owner approved the draft "v9" on 2026-12-28; a copy with its scripts is kept outside the repo, in the owner's Working Schematic folder under `5.6I/approved-draft-2026-12-28`. The settings and their reasons are in `preferences.json`'s `main_upper` section. The quench track (the level track through 139) is drawn longer and gets no label.

CATS desks (owner, 2026-12-29): the look is accepted as deployed. `A: TO COKE WORKS` starts at the 127 track's end and runs along the row above the coil and H2: both desks already use all 63 columns their window fits (`host_screen`), and CATS has no scrollbar. A medium review is enough for a change that only moves the look of a CATS desk. PanelPro runs on the Mac only when the owner has closed CATS there.

### Layer 2: generation rules

Already rules in the spike:

- One band per level; a run that joins two levels is cut and shown as lettered connectors. `levels.assign` puts a switch in a band by a number of its own where height does not decide it (the Coke Works).
- Each switch faces left or right; runs that must double back are folded, choosing the folds that are U-turns on the layout, and keeping the choice that draws with the fewest faults.
- Tracks are ordered top to bottom from each switch's hand; a loop's two tracks are stacked by which way the loop bends.
- A double crossover's two tracks sit on neighbouring rows.
- Spare length along a band is shared in proportion to real track length; switches joined by short links move as blocks; track ends and folds travel with their switch; a long track always gets a level run; a connector gets one short cell.
- The drawing is checked for lines that cross or lie on top of each other, and the solver adds clearance until none do.

### Layer 3: the owner's preferences for this sheet

- Turnbacks: the lower level's Main West is drawn as the turnback (`turnbacks` in `preferences.json`'s `lower` section, by its block ID, plugin 0.1.45), as approved (owner, 2026-12-28; until then Brick-Plane).
- Order from the top: lower level, main, Coke Works. Helix Outer is at the west end of the main band and Helix Inner at its east end; Main is as wide as the lower level, and the Coke Works stands between the title block and the right edge.
- The main level's look is the owner's draft v9 (2026-12-28, [Main level look](#main-level-look)), as settings of `preferences.json`'s `main_upper` section; its `_look` note says what each is for. The rest are hart's own keys, for one output each. For the CATS desks alone (`_desk_look`): `desk_min_cells`, `desk_column_offset` and `desk_row_offset` (added to `min_cells`, in place of an entry for the same run, and laid over `column_offset` and `row_offset` only when `build_cats_panel.py` solves the sheet, so the desks draw Main about as wide as the lower level), `desk_station_side` (laid over `station_side`: Main's names and Engine House's stand under their level), `desk_band_shift` (cells a band stands right of its place, left below 0: the Coke Works, the lower level), `desk_left_columns` (empty columns at the left edge, which every level, title and plate moves right by), `desk_link_run` (cells each band's track to a connector runs on), `desk_link_label` (the CATS LOC_NAME that track's label takes in the cell past its end; without it, the nearest clear spot), `desk_helix_name` (cells a helix track's name, by its tag, moves toward its coil), `desk_helix_run` (cells each helix track, by its tag H1 or H2, runs on before its coil: on Main only H2, so its coil stands in the column of the lower level's) and `desk_helix_to_labels` (false: no HELIX TO labels on that level). For the Layout Editor panels: `le_station_side` (the side a station's name stands on in the Layout Editor panels, over `station_side`: Engine House's stays under the lower level, so nothing on that panel moves). For the sheets and the Layout Editor panels: `helix_to_labels` (false: a helix track's end prints its tag, H1 or H2, with no HELIX TO words; `helix_labels.py` takes them off the finished drawing, so no track moves).
- Helix marks: three-turn coil with H1 or H2 and "Helix to …", under the coil on Main. The connector between Main and the Coke Works: circled A.
- Lengths, lower level: Plane to the right of Brick, Switches 7 and 13 further east, Switch 13 to 15 one cell (owner, 2026-11-14), long yard tracks.
- NYAMR drafting style, Letter landscape, title block, station brackets under the lower level.
- Facing letters (plugin 0.1.3; **off since REV 5**, both files `false`, see ADR-022 amendment): when on, `facing_letters` prints R or L after each switch number, R when the points meet an eastward train first (the sense of the mast names). East follows the main route in timetable order: on the lower level as drawn (west end W-1); on the main level from Helix Outer to Helix Inner.
- Capacity (owner, 2026-11-14, REV 4, plugin 0.1.5): counts are in 50 ft cars (7.4 in each), from whole-track lengths with no room left for an engine, and printed after the name, or alone on an unnamed track. Every level uses the plan's lengths (since 2026-11-20: the lower level's copy of the measured lengths, `track_lengths_in`, is gone), with each unnamed yard track summed over its pieces. Each station bar shows a total, counted at the track's west end. Since 2026-12-28 Barn is Switch 7 only and Engine House is a place beside it (owner); Scale stays with Plane.
- Title block fields (owner, 2026-11-14): `date`, `revision` and `sheet` in `preferences.json`'s `main_upper` section print in a ruled column at the right of the title box (NOV 14, 2026 / REV 1 / SHEET 1 OF 1; plugin 0.1.2). `publish_draft.py` sets today's date and adds 1 to the revision whenever the drawing itself changes, and puts main's back when the drawing is main's again; `--check` never changes them.

## Decisions that hold

- **Rules (2026-11-17):** stock JMRI SML discovery is the reference; fix the tables, never patch JMRI or the Dispatcher System. The lower level stays as the owner approved it (the `le-panel` fingerprint guards the whole panel; the staging fingerprint `approved_staging.sha256` was retired on 2026-11-22). Main and upper objects stay on internal names (`IT:HART:C3`, `IB:C3`, `IH9` heads, `IS:HART:C3` virtual sensors), numbers appended, never shifted. Read the data before building; take before and after pictures (`tools/hosts/sandbox/panel_snapshot.sh`); the sandbox is set up from `tools/hosts/sandbox/README.md`.
- **Side by side (owner, 2026-11-14, ADR-023):** a new generated panel, desk or crew page is written beside the live one and replaces it only on the owner's approval, then in one cut-over.
- **Switch hands (owner, 2026-11-14):** main and upper hands come from the plan geometry (the `plan` rows of `switches.csv`, written by `build_hands.py`, `--check` in `check.sh`; 23 main level switches; a row the owner sets to `hand_source` `owner` is never rewritten, 2026-11-21). Lower level Switches 9 and 13 stay as the Layout Editor has them (both drawn right-hand; 9 normal is EH-2, 13 normal is Barn); `switches.csv` `hand` stays L for both, the physical hand.
- **Helix joined (owner, 2026-11-17, release approved in a sandbox PanelPro and CATS):** the lower level's end bumpers at McKees Rocks and McKeesport are joins; `approved_staging.sha256` was unchanged. The system schematic and station sheets carry no DRAFT mark (revision 10; files keep their `-draft` names so links stay).
- **CATS desks:** the main level is CTC on the CTC desk, so a route up the helix stops at Mast 102R (Helix Outer) or Mast 126LA (Helix Inner); the ABS desk is all ABS. Every main level block has a virtual sensor (`IS:HART:C3:B:<block>`); a physical detector is swapped in through the device map's `jmri_name` column.
- **Switch 225 (owner, 2026-11-17; the switch and the 107 Loop went with plan 5.6I on 2026-12-28):** the CATS desks showed OS Switch 225a to d, one block per corner, each bound to its planned detector, plus a middle block for the crossing cells with no detector (CATS cannot put a block boundary where two blocks meet on one side of a crossing). The middle stayed dark; occupancy showed in the four corners and CATS still locked the crossing. The 107 Loop was two desk blocks.
- **Layout Editor geometry (2026-11-17):** the geometry once set by constants in `build_layout_le.py` is layer 3 preferences the plugin reads (`le_shift`, `le_crossover_angle`, `le_labels`, `le_band_labels`, `le_longer_straights`, `le_title_clear`, `le_stretch` in `preferences.json`'s `lower` and `main_upper` sections). The gaps between the three levels are an input too, `main_upper`'s `le_gaps` (2026-12-22): the panel is drawn once at them, so its drawing does not depend on the plugin's cache; the build checks that each title stands `le_title_clear` px under the level above (`le_title_room` more where it says) and, when it does not, stops and names the gaps to set, a look change for panel approval. The panel's and the CATS desks' windows (`le_window`, `cats_window`) are not set there: since 2026-11-21 both come from `main_upper`'s `host_screen`, the layout hosts' 1920 x 1080 screen less a 48 px taskbar, derived in `jmri/build/schematic/host_screen.py`. `build_layout_le.py` is split into `le_common.py`, `le_names.py`, `le_checks.py` and `le_tables.py`, with the panel approval fingerprint in `approval.py`. Check crossover slants in real PanelPro or with the plugin's JMRI port (`tests/jmri_xover.py`), never from the XML attributes alone.
- **Layout Editor rules are preferences; bands are found by level (owner, 2026-11-20):** each sheet's section of `preferences.json` holds its Layout Editor label and look rules. The lower level's `le_labels` (`extra_steps`, `extra_follow`, `name_columns`, `name_steps`, `lamp_columns`) go through the plugin's one reader (`le_labels.options`), the same reader as main and upper's `le_labels` and `le_band_labels`. The lower level's place against the left edge of the three-level panel is `le_band_align` (`{level: side}`), which `le_common.le_band_align` reads for every section and passes on as the plugin's page `band_align`; the published sheet does not read it. HART code finds a band by its level and height (`below`) from `plan_overrides.json`, through `le_common.find_band` (`base_band` and `base_keys` for the lower level candidate's band), never by its title. A band with no level, two bands at one level and height, and a rule naming a level no band of its section is at each stop the build. Tests: `jmri/build/schematic/tests/test_band_find.py`.
- **Spur names beside their tracks (owner, 2026-11-27; `names_first` is no longer set, since those spurs went with plan 5.6I on 2026-12-28):** the Main band places every block contents icon before any track name (`names_last`), which pushed the names of 101 Spur 1, 101 Spur 2 and 103 Spur away from their tracks. Its `names_first` (schematic-maps 0.1.55) lists those three by block ID: in every placement round each is placed right after the switch numbers of the turnouts at its track's ends, before the icons, which take the next clean spots. Only the Layout Editor panel changes; the CATS desks and the schematic do not read it. Track 101-103's icon then has no clean spot and is left out (it is optional; the owner does not need it shown).
- **Block numbers of main and upper (owner, 2026-11-16):** a block added after the cut-over takes the next number at the end of `block_numbering.csv` (append), so no main or upper system name shifts. The owner keeps today's numbers until those levels are wired for good ([builder merge](../../archive/history/wiki/projects/builder-merge.md)).
- **Station button text (owner, 2026-11-16):** a generated panel's station button drops a leading "Track ", so "EH-1" fits the loco marker (`hartlib.layout.tables.without_track_word`).
- **Parked:** NX, the Dispatcher System and the USS CTC (see [`parked/README.md`](../../jmri/layouts/hart/parked/README.md) and [`UNPARK.md`](../../docs/parked/UNPARK.md)); unparking means refreshing `parked/tables_parked.xml` per its README.
## Background

- **Goal:** turn the AnyRail plan into a logical (not physical) view of the railroad and draw maps from it: the system schematic, the station pages, the CATS desks and the Layout Editor panel. The generic reader, layout engine, style and skill are in the public `model-railroad-skills` plugin (`plugins/schematic-maps`); HART's names, numbers and finished maps stay in this repo.
- **Owner decisions (2026-11-13):** the system schematic came first and the other outputs followed; the tool proposes stations, tracks and roles in draft files and the owner edits them; the look is NYAMR drafting style (black line work, heavy main and light secondary track, capitals, little colour); Letter landscape.
- **Timetable direction** follows the route, not the room ([ADR-022](../decisions/ADR-022-timetable-direction-follows-route.md)): eastward from the lower level stays eastward on every level, so every band has east on the right.
- **Exports of the owner's plan may be public.** The custom objects and buildings in the plan may not (their author holds the copyright), and the `.any` files stay out of every repo.
- **Rules the references agree on:** the main is one horizontal line per level; other tracks leave at 45 degrees and run parallel; the main is heavier than sidings and yard tracks; hidden track is dashed; a direction legend on every sheet; "To X" at open ends; a title block with date and revision; black on white first.
- **References:** the North Western Vermont schematic (NER Coupler 303, pp. 22-23: rows across a page, yard tracks with capacity, yard limit marks); the NYAMR [orthogonal schematic](https://davebarraza.wordpress.com/wp-content/uploads/2021/02/nyamr-orthagonal-schematic-210210-1.pdf) (one band per level, helix letters, station bars, title block), [Physical Characteristics Book](https://davebarraza.wordpress.com/wp-content/uploads/2026/04/nyamr-physical-characteristics-book-260415.pdf) (one location per page, capacity in 50-foot cars) and [deck track maps](https://davebarraza.wordpress.com/wp-content/uploads/2022/05/nyamr-overhead-view-2022.pdf); the [St Charles Branch crew track chart](https://appalachianrailroadmodeling.com/stcharlesbranch/?p=796) (multi-deck, helix on one straightened line); the PRR [Walbridge interlocking sheet](https://www.redoveryellow.com/position-light/PRR_Diagrams/walbridge.gif) (switch and signal numbering); Luteberget and Johansen, "Drawing with SAT", and [railplot](https://github.com/luteberget/railplot) as prior art for automatic schematics (licence not confirmed, so no code reuse).

History of how this was built (spike, cut-over, hand-offs, the stage plan and as-built notes against plan 5.3b): [`archive/history/wiki/projects/schematic-maps-handoff.md`](../../archive/history/wiki/projects/schematic-maps-handoff.md) and [`archive/history/wiki/projects/schematic-maps.md`](../../archive/history/wiki/projects/schematic-maps.md).


**No skipping.** Every step and guard runs on every `make panels` (owner, 2026-12-15); the traced stamps that skipped a step whose reads had not changed were removed, and so were the panel stamps and the tracer that only golden's reuse read (owner, 12-15 21:03).

**Golden.** The golden check no longer builds the panels: `make panels CHECK=1` compares every panels output with its committed copy, and golden's later builds read those committed files. `make ready` starts golden when a changed file matches an input of the site, site-data, publications, wiring-deck or LCOS-plan build, or `jmri/layouts/hart/parked/ctc` (`factory/pipeline/golden.toml`). When main's commit is not cached, golden builds it from the newest cached ancestor with the same engine hash and every step ok, step by step: a step whose inputs did not change between them is copied, and one that did is built.

**Timings.** A write (not `CHECK=1`) appends one line per step it runs, ok, failed or skipped (it printed SKIPPED), with its seconds and `cold` (the schematic cache off or empty at the start) or `warm`, to `step-timings.tsv` in the shared cache (`<main checkout>/.cache/hart`, gitignored; `factory/pipeline/step_timings.sh`).
