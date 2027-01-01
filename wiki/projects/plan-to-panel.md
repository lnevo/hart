# From a track plan to JMRI and CATS

Status: active (2026-12-31): the boundary is set; the first code is moving (stage 1).

Goal: Someone with an AnyRail plan can build working JMRI tables, a Layout Editor panel and a CATS panel with the public plugin, as HART does. Today the plugin draws the panels, but its Layout Editor file holds no blocks, turnouts, sensors or masts, because the code that makes them is only in HART.

Owner, 2026-12-31: one place for the whole path, with a skill that asks for what only the layout's owner knows; other plan formats may come later; well-engineered plugins, clean code and no duplicated work are a priority. Signal placement belongs in the plugin or its skill.

Owner's answers, the same evening:

- **Done** means the general code is in the plugin and HART runs on it. The interview skill and a trial on an outside plan are a later project.
- **Signals:** HART has no special signal rules. JMRI and the placement give the signals, and anything HART customized is an override, like its other overrides.
- **Main line and interlockings:** the plugin proposes them from the plan and the owner corrects them.
- **Review:** deliver the code, then review it. Keep the optimization and test goals in mind while it is written, do not bring back what was cleaned out, and add no guards to enforce that.

## Design

- **One plugin.** `schematic-maps` in [`external/model-railroad-skills`](../../external/README.md) grows to cover the whole path. The JMRI and CATS skills stay the reference for how those programs behave; the plugin's skill links to them and does not copy them.
- **Four layers.** A reader turns a plan into the track graph. The owner's facts are added from files. The model works out blocks, devices and masts. Writers make the sheet, the JMRI tables with the Layout Editor panel, and the CATS panel. A new plan format adds a reader and changes nothing else.
- **Code moves once.** In the stage that moves a piece, HART starts to call the plugin's and its own copy is deleted.
- **The plugin holds no HART facts.** Names, numbers, lengths and rule settings arrive as input.
- **One set of signal rules, in code.** The same plan and overrides always give the same masts. There are no styles to choose from.

## What moves

Paths are in `jmri/build/schematic/` unless given. "Tied by" is what has to be cut first.

| Piece | Files | Tied by |
|-------|-------|---------|
| Tracks and bands of a solved sheet | `plan_tracks.py`, `plan_bands.py` | `railroad`, `bands` and `track_names` in `hartlib.layout` |
| Block rules: a block per switch and track, short links, splits | `block_layer.py`, `block_pieces.py` | HART's layer files and `publish_draft` |
| Signal rules | `mast_rule.py`, `mast_routes.py`, `mast_plan.py` | HART's hand lists, line codes and `le_names` |
| Which way each switch faces | `direction_breaks.py` | HART's layer files |
| A switch's own ID in a `.any` file | `plan_switches.py` | `le_common` only |
| Order and form of a JMRI tables file | `tables_sections.py`, `tables_normal.py` in `hartlib.layout` | Little; to confirm |
| Turnout, sensor, block and mast beans | Part of `tables_build.py` in `hartlib.layout` | Mixed with the device master and its comments; needs a split |
| Mast slot checks | `le_checks.py` | `level_masts` |
| Signal Mast Logic discovery in JMRI | `discover_sml.py`, part of `run_sml_discover.sh` in `jmri/layouts/hart/scripts/` | HART's profile and host scripts |

**Stays in HART:** the LCOS nodes, wiring and Digicon heads, the device master and its permanent numbers, the swap of virtual devices for physical ones, the Store split, approvals, publishing and deploys.

**To settle before stage 3:** the CATS bindings (`cats_panel*.py`), and the parts of `le_names.py` and `le_tables.py` that any railroad needs.

## Signal placement

The rules are in [ADR-024](../decisions/ADR-024-signals-by-rule.md). The sorting below is the lead's reading of it and the code. ADR-024 names no published source for the prototype rules, so stage 2 finds one for each before the plugin states it as practice.

| Kind | Rules |
|------|-------|
| JMRI needs it | A mast stands at a block boundary. A crossover has two blocks, a double crossover four. Stock discovery makes the logic. A route to a buffer stop gets a hidden mast to end at. In JMRI's `basic` system only a two-head mast shows the diverging aspects |
| Prototype practice | Home signals at the limits of an interlocking. Two heads where a route can diverge. High masts from running track, dwarfs from yards and leads. Intermediates numbered by milepost, odd one way and even the other |
| A default, which an override can change | 150 cm holds a train. Links under 50 cm join a switch's block. Mast number is the switch number plus one. Names, line codes and the milepost origin. The `basic` signal system. No mast whose routes reach no other signal |

**What the plan gives and what the owner gives.** The rules read the main line, the interlockings and the longest train. HART lists its main lines in `main_lines.csv` and its interlockings in `interlockings.csv`. The plugin should propose both and let the owner correct them:

- Main line: from the layer or section the plan marks as main, else the owner picks the two ends.
- Interlockings: main line switches closer together than a train is long form one group. HART's nine interlockings are the test of this.

**Overrides.** `block_overrides.csv` already holds HART's block exceptions, one row each with its reason: a track split in two, a piece of track in another switch's block, a crossover half with its own detector. Mast exceptions take the same form: the row's `no_train` in `interlockings.csv` and the owner's mast names in `devices_field.csv` are two that exist. The rows stay in HART; the plugin reads them as input.

CATS's discipline for a block (CTC, ABS and others) is not a signal rule. HART's CTC and ABS desks have the same masts.

## What a later skill would ask

Not in this project. The list shows what the plugin takes as input:

1. Scale, longest train, and which way is east.
2. Main line, station names and switch numbers.
3. How turnouts and detectors are connected, with their addresses. Without hardware they are internal, so the panel can be tried first.
4. Signal system, and corrections to the proposed interlockings.
5. Tracks to split into two blocks.

Answers go in plain files the owner can edit and keep in git.

## Stages

| # | Stage | Done when |
|---|-------|-----------|
| 1 | Tracks, bands, routes and block rules | HART builds its blocks with the plugin's code and its own copy is gone |
| 2 | Signal rules, and the proposed main line and interlockings | The same for masts. The proposals are compared with HART's lists, and each difference is an override |
| 3 | The JMRI tables: turnouts, sensors, blocks, masts and discovery; the general part of the CATS bindings | The same for tables. The made-up example also loads in JMRI and CATS |

Every stage: HART's panels do not change, and no rule exists in both places. A plugin file over 800 lines (`le.py`, `le_labels.py`, `draw.py`, `le_band.py`) is split when a stage works in it, not before.

Changes to the signal code get an independent review. Plugin changes go in the plugin's own public repository, with no HART detail.

## Not checked yet

- Whether the plugin's Layout Editor and CATS output for its example loads in the real programs.
- Whether a plan from another railroad gets through the reader and the drawing.
- How much of each file in the table moves; line counts come with the split.

## Next

1. Stage 1, first job: the track, band and route code.
2. Stage 1, second job: the block rules and their overrides.
