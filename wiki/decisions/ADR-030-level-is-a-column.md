# ADR-030 — The level is a column

- **Status:** Accepted
- **Date:** 2026-11-21
- **Deciders:** lnevo
- **Builds on:** ADR-021 (switch facts in data), ADR-024 (signals by rule), ADR-027 (staging from its device map), ADR-029 (one device master)

## Context

After level unification, several layout facts were still kept in a file per level, read by a script per level. Staging's switch facts were in `switches.csv` and `switch_legs.csv`, and the main and upper hands were in `hands.csv` and `local_switches_main_upper.csv`. The masts were in `staging_masts.csv` and `main_upper_masts.csv`, which have the same columns. Block exceptions and the owner's block splits were two files with the same key, and the helix had a file of its own. `devices.csv` still carried a copy of the retired name map in six `pnm_*` columns, and code still read a device's kind from its name.

## Decision

**A fact lives in one file for every level.** Staging, main and upper differ only in a row's `level` and its column values. There is no file, script or check per level. (Owner, 2026-11-21.)

- **Switches:** one `switches.csv`. Each row is one OS block (a crossover has a row per half), and `hand_source` says whether the hand comes from the plan or the owner (#843).
- **Block overrides:** one `block_overrides.csv` with a `kind` column. It holds the owner's splits and the wiring exceptions (#842).
- **Masts:** one `masts.csv`, with one builder and one sync check (Stage 2).
- **The helix** is treated like other blocks (#842):
  - Its two pieces, one per exported graph, are one block across the level cut.
  - Its name comes from its plan name: Helix Outer and Helix Inner.
  - The labels McKees Rocks and McKeesport are a `track_labels` preference that every output reads (schematic-maps 0.1.50). They are temporary until the layout expands.
- **One copy of each device fact:** the `pnm_*` columns are gone. A line block's `cp` lists every station or control point at its two ends, separated by ";", own level first, plus any station whose `tracks` names it. Nested stations are both listed. A block's sensor takes its block's `cp` (#844).
- **Kinds from columns:** readers take a device's kind, level and role from its `devices.csv` row (`layer`, `level`, `role`), never from its name. Jython running inside JMRI is the exception, since it cannot import `hartlib` (row 8, owner 2026-11-21; this reverses level unification step 9).

**What stays per sheet:** the JSON layer files (`plan_overrides.json`, `preferences.json` and `signals.json`) keep their `staging` and `main_upper` sections. These follow the plugin's two drawing sheets and the plan's two exported graphs, not a level rule (owner, 2026-11-21).

## Consequences

- A new level, or a level with real devices, adds rows and changes nothing else.
- Writers and checks no longer branch on level beyond the values a row carries.
- Each step is a pure refactor: `tables.xml`, the desks, the Layout Editor panel, the drawings and the approved fingerprints are byte-identical. The exceptions are generated keys and notes, each listed in its PR.

**Amended by ADR-033, naming-layers step 12 (2026-11-25):** the masts have one builder in rows too: `build_device_map.py` writes every level's mast and head rows (staging's through `device_map_masts.py`, part 1 of `build_masts.py` before), with one anchor rule and the head prefix by level as data (`hartlib.level_masts.HEAD_PREFIXES`); `build_masts.py` writes `masts.csv` from them.

**Amended by ADR-033, naming-layers step 11 (2026-11-25):** the beans are one process for every level too (`hartlib.tables_build.master_beans` over every row); the level says only where a band's names come from in the Layout Editor build (staging's from the staging device map, `le_common.STAGING_LEVELS`). Main and upper bean comments take staging's form (owner, 2026-11-23).

**Amended by ADR-033, naming-layers step 14 (2026-11-25; builder merge step 8):** the rules that tested a row's level now test its columns. A switch's rows take their shape from the switch's turnout's assignment (`device_map_rows.switch_shape`: a field turnout's LCC alias is a turnout of its own and its feedback rows are sensors, a virtual one's alias names its bean and its feedback has none), and a main or upper turnout or detector swapped to a physical name by its `devices_field.csv` row alone (its `jmri_name`; the assignment follows the name) brings its alias and feedback with it (`follow_swaps`). `railroad.read_device_map`, `check_virtual_names` and `check_layout_facts.py` hold a row to a virtual name only when its `assignment` is not field. A `switches.csv` row's shape follows its key (`SwitchRow.by_os`: keyed by its OS block's ID, or by its half; only staging's rows may be OS-keyed until main and upper switches are bound to the live panels), as do `build_hands.py`'s two passes; a Store rename of any builder-made turnout or feedback row gets the same instruction. The level stays where it is a fact of the drawing or of the plant as built, not of a row: the drawing bands (`le_common.STAGING_LEVELS`, the staging band bound to the field), the staging plan graph and its masts (`device_map_masts`), staging's LCOS nodes as built (`lcos_nodes.csv`), interlocking areas (staging's are `stations.csv` desk codes), and the head rules that keep main and upper heads off MQTT until a head is swapped (`level_masts.WIRED_LEVELS`, `wiring.digicon_rows`). [Step 14 findings](../../archive/history/wiki/projects/naming-layers-handoff.md#step-14-findings) list each. After the plan (2026-11-25), the head rules became column tests too: a mast follows its heads swapped in by their rows (`device_map_rows.mast_on_heads`), `level_masts.read` takes a wired head that is its row's planned one (`WIRED_LEVELS` is gone), and `wiring.digicon_rows` takes a main or upper head by its row's assignment ([Left after the plan](../../archive/history/wiki/projects/naming-layers-handoff.md#left-after-the-plan)).
