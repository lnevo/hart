# From a track plan to JMRI and CATS

Status: active (2026-12-31): stage 1, the boundary. No code has moved.

Goal: Someone with an AnyRail plan can build working JMRI tables, a Layout Editor panel and a CATS panel with the public plugin, as HART does. Today the plugin draws the panels, but its Layout Editor file holds no blocks, turnouts, sensors or masts, because the code that makes them is only in HART.

Owner, 2026-12-31: one place for the whole path, with a skill that asks for what only the layout's owner knows; other plan formats may come later; well-engineered plugins, clean code and no duplicated work are a priority. Signal placement belongs in the plugin or its skill.

## Design

- **One plugin.** `schematic-maps` in [`external/model-railroad-skills`](../../external/README.md) grows to cover the whole path. The JMRI and CATS skills stay the reference for how those programs behave; the plugin's skill links to them and does not copy them.
- **Four layers.** A reader turns a plan into the track graph. The owner's facts are added from files. The model works out blocks, devices and masts. Writers make the sheet, the JMRI tables with the Layout Editor panel, and the CATS panel. A new plan format adds a reader and changes nothing else.
- **Code moves once.** In the stage that moves a piece, HART starts to call the plugin's and its own copy is deleted.
- **The plugin holds no HART facts.** Names, numbers, lengths and rule settings arrive as input.
- **Code places signals, the skill asks.** The same plan and answers always give the same masts. The skill proposes the answers and explains the result.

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

**To settle in this stage:** the CATS bindings (`cats_panel*.py`), and the parts of `le_names.py` and `le_tables.py` that any railroad needs.

## Signal placement

The rules are in [ADR-024](../decisions/ADR-024-signals-by-rule.md). The sorting below is the lead's reading of it and the code. ADR-024 names no published source for the prototype rules, so stage 3 finds one for each before the plugin states it as practice.

| Kind | Rules |
|------|-------|
| JMRI needs it | A mast stands at a block boundary. A crossover has two blocks, a double crossover four. Stock discovery makes the logic. A route to a buffer stop gets a hidden mast to end at. In JMRI's `basic` system only a two-head mast shows the diverging aspects |
| Prototype practice | Home signals at the limits of an interlocking. Two heads where a route can diverge. High masts from running track, dwarfs from yards and leads. Intermediates numbered by milepost, odd one way and even the other |
| HART's choice, a setting in the plugin | 150 cm holds a train. Links under 50 cm join a switch's block. Mast number is the switch number plus one. Line codes, the milepost origin, the `basic` signal system, no mast whose routes reach no other signal |

**What the plan gives and what the owner gives.** The rules read the main line, the interlockings and the longest train. HART lists its main lines in `main_lines.csv` and its interlockings in `interlockings.csv`. The plugin should propose both and let the owner correct them:

- Main line: from the layer or section the plan marks as main, else the owner picks the two ends.
- Interlockings: main line switches closer together than a train is long form one group. HART's nine interlockings are the test of this.

**Signal styles.** The owner picks one:

| Style | Masts | State |
|-------|-------|-------|
| None | No masts: blocks, turnouts and sensors only | Stage 2 |
| Interlockings with intermediates | HART's rules: home signals, and a pair at each block boundary between them where both blocks hold a train | Exists in HART |
| Generic ABS | To design: a signal each way at each block boundary on the main line, with facing switches protected | New. HART's ABS desk changes the CATS discipline only; its masts are the same |

CATS's discipline for each block (CTC, ABS and others) is a separate answer from the style, as it is on HART's two desks.

## What the skill asks

It fills in what the plan gives, shows it and asks for the rest:

1. Scale, longest train, and which way is east.
2. Main line, station names and switch numbers.
3. How turnouts and detectors are connected, with their addresses. Without hardware they are internal, so the panel can be tried first.
4. Signal style, signal system, and corrections to the proposed interlockings.
5. Tracks to split into two blocks.

Answers go in plain files the owner can edit and keep in git.

## Stages

| # | Stage | Done when |
|---|-------|-----------|
| 1 | Boundary: this page, the format of the owner's files, the split of the mixed files | The owner has agreed the boundary |
| 2 | Blocks, turnouts and sensors, one rule group at a time | The made-up example goes from plan to files that load in JMRI and CATS without errors |
| 3 | Signals: the style setting, proposed interlockings, generic ABS, discovery | The example gets its masts and logic in each style; HART's masts do not change |
| 4 | For others: interview skill, quick start, shipped example, README, issues 94, 97 and 99 | A real plan that is not HART's goes through to JMRI and CATS |

Every stage: HART's panels do not change, and no rule exists in both places. A plugin file over 800 lines (`le.py`, `le_labels.py`, `draw.py`, `le_band.py`) is split when a stage works in it, not before.

Changes to the signal or block code get an independent review. Plugin changes go in the plugin's own public repository, with no HART detail.

## Not checked yet

- Whether the plugin's Layout Editor and CATS output for its example loads in the real programs.
- Whether a plan from another railroad gets through the reader and the drawing.
- How much of each file in the table moves; line counts come with the split.
