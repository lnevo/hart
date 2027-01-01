# From a track plan to JMRI and CATS

Status: active (2026-12-31): stage 1 is done: the track, route and block rules are in the plugin. In stage 2 the signal rules are there too and follow the agreed standard, and the plugin proposes the main line and the interlockings; trying CSX-1998 is next.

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
- **One set of signal rules, in code.** The same plan and overrides always give the same masts. There are no placement styles to choose from.

## What moves

Paths are in `jmri/build/schematic/` unless given. "Tied by" is what has to be cut first.

| Piece | Files | Tied by |
|-------|-------|---------|
| Done: tracks, routes, block rules | `plan_tracks.py`, `mast_routes.py`, `block_layer.py`, `block_pieces.py` and `block_overrides.py`, now in the plugin's `schematic/` | HART keeps `plan_bands.py` and `block_override_rows.py`, which read its files |
| Done: signal rules, and which way each switch faces | `mast_rule.py`, `mast_plan.py` and `direction_breaks.py`, now in the plugin's `schematic/` | HART keeps `mast_inputs.py` (the length that holds a train, line codes, hidden mast names), `plan_directions.py` (reads its breaks and plans) and `virtual_mast_names.py` (the hidden masts' system names) |
| A switch's own ID in a `.any` file | `plan_switches.py` | `le_common` only |
| Order and form of a JMRI tables file | `tables_sections.py`, `tables_normal.py` in `hartlib.layout` | Little; to confirm |
| Turnout, sensor, block and mast beans | Part of `tables_build.py` in `hartlib.layout` | Mixed with the device master and its comments; needs a split |
| Mast slot checks | `le_checks.py` | `level_masts` |
| Signal Mast Logic discovery in JMRI | `discover_sml.py`, part of `run_sml_discover.sh` in `jmri/layouts/hart/scripts/` | HART's profile and host scripts |

**Stays in HART:** the LCOS nodes, wiring and Digicon heads, the device master and its permanent numbers, the swap of virtual devices for physical ones, the Store split, approvals, publishing and deploys.

**To settle before stage 3:** the CATS bindings (`cats_panel*.py`), and the parts of `le_names.py` and `le_tables.py` that any railroad needs.

## Signal placement

The owner agreed this standard on 2026-12-31. HART's rules today are in [ADR-024](../decisions/ADR-024-signals-by-rule.md). No HART mast moves because of it: where HART differs, it uses an override.

**Basis, in this order:** the US federal signal rules (49 CFR Part 236) for where a signal stands, prototype practice where they are silent, and JMRI for its own limits. The signal logic is JMRI's stock Signal Mast Logic, from its own discovery.

| Rule | Basis |
|------|-------|
| A home signal on every track that enters an interlocking | [236.806](https://www.law.cornell.edu/cfr/text/49/236.806): "at the entrance to a route or block" |
| Block signals at block boundaries | [236.804](https://www.law.cornell.edu/cfr/text/49/236.804); JMRI allows a mast only at a block boundary or an end bumper |
| Intermediates in pairs | [Absolute permissive block, 1921](https://jonroma.net/media/signaling/railway-signaling/1921/Absolute%20Permissive%20Block%20Signal%20System.pdf): opposite or staggered |
| Blocks at least a train long (150 cm on HART) | [236.24](https://www.law.cornell.edu/cfr/text/49/236.24) uses braking distance; [models mostly go by train length](https://circuits4tracks.daxack.ca/tips/SignallingPrimer.php). The length is the owner's setting |
| Dwarfs off the main | The same primer: allowed at interlockings |
| Signal number is the switch number plus one, L or R | Union Switch & Signal numbering, in JMRI's signaling help |
| Two heads where a route can diverge | JMRI's `basic` shows the diverging aspects only on two heads |
| A hidden mast at a bumper | JMRI only: Signal Mast Logic needs somewhere to end. It is not a signal |

**Changes from HART's rules, in the plugin** (done 2026-12-31, plugin #121; what each does is in [ADR-024](../decisions/ADR-024-signals-by-rule.md), amendment of that day):

1. A track inside an interlocking that holds a train splits it into two interlockings. [236.753](https://www.law.cornell.edu/cfr/text/49/236.753) sets the limits at the opposing home signals. The special rule for such a track goes. HART has three such tracks. Two split CP 101 and CP 115 and change no mast. The third, the Princess balloon, comes back to the interlocking it left, so the plugin gives it dwarfs: one override keeps its searchlights, Masts 40LA and 38LB.
2. A home signal whose routes reach no other signal is placed. Leaving it out is an override. HART gains no mast and needs none.
3. An exit dwarf on a spur outside an interlocking has no source, so it is an override. HART has none.
4. New: the plugin reports a home signal on the main with no signal governing the approach to it, except when leaving a yard or station ([236.310](https://www.law.cornell.edu/cfr/text/49/236.310)). It names none on HART.

**What the signals show** is a separate choice and moves no mast. The plugin offers three of JMRI's stock systems: `basic` (the default), CSX-1998 (eastern speed signaling) and BNSF-1996 (western route signaling). HART stays on `basic`. Stage 2 tries CSX-1998 on a copy of HART's panel. JMRI's AAR-1946 is left out because its two-head mast cannot show a diverging route up to a Stop.

**Open, for stage 2:**

- A source for odd and even milepost numbers by direction. JMRI's help supports only numbering by milepost.
- The walk that gives a mast its second head (`facing_on_route`) ignores `no_train`: it stops at any track longer than a train, so a track with that cell could cost a mast its second head. HART has no such row.
- Whether Signal Mast Logic holds opposing trains apart from siding to siding, as absolute permissive block does.

**What the plan gives and what the owner gives.** The rules read the main line, the interlockings and the longest train. HART lists its main lines in `main_lines.csv` and its interlockings in `interlockings.csv`. The plugin proposes both (`schematic propose`, plugin #123) and the owner corrects them in the plan overrides, which always win:

- Main line: from the layer or section the plan marks as main, else the owner names the two ends and the plugin finds the shortest way a train can run between them. Each diverging leg on the way counts as a train's length more.
- Interlockings: main line switches closer together than a train is long form one group, with any switch between them. The groups are parted by the mast rules' own code, so a track that holds a train splits them in both.

**The proposals against HART's lists** (run once, 2026-12-31, on plan 5.6M with a 150 cm train). HART's lists stay its input, and nothing was built from the proposals.

Main line, each sheet from one helix track to the other:

| Sheet | From the two ends | From the plan's marks |
|-------|-------------------|-----------------------|
| Lower | All 10 of HART's tracks and no other | The plan marks none (one layer for the whole level) |
| Main and upper | All 9 of HART's tracks and no other | 6 of the 9. The plan has Switches 101 to 109 on its branch line layer, so tracks 101-105, 105-107 and 107-109 are missing; it has the Aristech siding (115-119-121) on its main line layer, so that comes as main |

Interlockings, with the main line from the two ends:

| HART's | Proposed | Result and reason |
|--------|----------|-------------------|
| Plane 5, Barn 7 | The same | Agree |
| East End 23, 31, 33 | The same | Agree. Switch 31 is off the main, between 23 and 33, 51.5 cm apart |
| Princess 35, 37, 39 | The same | Agree |
| CP 107: 107, 109 | The same | Agree |
| CP 123: 123, 125 | The same | Agree |
| CP 101: 101, 105 | 101 and 105 apart | The track between them (242.7 cm) holds a train, so the mast rules split this row too. HART keeps one row because it is also the desks' control point and the LCOS node area |
| CP 115: 115, 121 | 115 and 121 apart | The same, for 252.1 cm |
| Brick 1, 3 | 1 alone | Operations: Switch 3 is off the main and leads to W-1 and W-2, where trains stand. Nothing in the plan says so |

Six of the nine agree, two differ only as the mast rules already split them, and Brick is a correction for the owner's list. No group was proposed that HART lacks.

The masts the proposed groups give, by name, track and kind:

- Main and upper: the same 32 as HART's list.
- Lower: 27 of HART's 30 are the same. Without Switch 3, Masts 4LA and 4LB (facing W-1 and W-2) go, a dwarf 2LA faces the short track from Switch 1 to 3, and Mast 2L is called 2LB. With Switch 3 added to the proposed group, all 30 are the same.

**Lead's choice, 2026-12-31:** HART keeps its rows for CP 101, CP 115 and Brick as they are. The owner can still change this.

Two parts of the rule were improved, each for a general reason:

- The plain shortest way failed on both sheets: it took the sidings at Switches 103 and 119, which are a little shorter than the main beside them, and on the lower level it ran through the yard. A main line runs straight through its switches where it can, so a diverging leg now costs a train's length. Any cost tried from half a train to 20 trains gives the same route.
- Counting only switches joined by one track left 23 and 33 in two groups. The distance is now taken along the way a train runs, through a switch off the main.

Switch 3 was not made to fit. A rule that takes in every switch within a train's length of the main would add it, and also yard and industry switches HART leaves out (29, 103, 119 and 127 among them).

The lengths are the plan's, before a sheet is cut into bands. The comparison was run again with the fix to tracks cut by a connector (plugin #122), with the same result.

**Overrides.** `block_overrides.csv` already holds HART's block exceptions, one row each with its reason: a track split in two, a piece of track in another switch's block, a crossover half with its own detector. Mast exceptions take the same form: a `running` row there says a track counts as running track (the Princess balloon), and the `no_train` cell in `interlockings.csv` (none today) and the owner's mast names in `devices_field.csv` are the others. The plugin also takes rows that leave a home mast out or put an exit dwarf on a spur; HART's reader gets those kinds when a row needs one. The rows stay in HART; the plugin reads them as input.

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

## Later: blocks defined in the AnyRail file

Owner, 2026-12-31: at some point the blocks should be defined properly in the AnyRail file too. Nobody has explored or tested it. To find out first: how AnyRail can mark a block, whether the mark is in the `.any` file and in the JMRI export, and whether it survives a save. Blocks read from the plan would then come before the block rules, which fill in the rest, and some rows of `block_overrides.csv` could go. The block rules take their overrides as plain input, so a plan reader could supply them later.

## Not checked yet

- Whether the plugin's Layout Editor and CATS output for its example loads in the real programs.
- Whether a plan from another railroad gets through the reader and the drawing.
- How much of each file in the table moves; line counts come with the split.

## Next

Stage 1 landed on 2026-12-31: tracks and routes (#3858, plugin #118), block rules (#3863, plugin #119). HART's builders lost about 1,150 code lines and the plugin gained about 800.

Stage 2, by the standard above, in this order:

1. Done: `mast_rule.py`, `mast_plan.py` and `direction_breaks.py` moved with HART's masts unchanged. An independent review follows, since this is signal logic.
2. Done (#3866 and #3867, plugin #121 and #122): the four changes of the standard, with one override for HART, and a track cut between two bands read whole.
3. Done (#3868, plugin #123): the main line and the interlockings are proposed from the plan and compared with HART's lists (above).
4. Try CSX-1998 on a copy of HART's panel, and answer the open points.

For the worker: HART's facts reach the mast rules as `mast_rule.Rules` and `mast_plan.Naming`. `LOOP_HALF` is in `schematic.block_layer`, `TAU` in `schematic.core`, and `layer(posts=...)` takes the masts that decide a short link's block. Commit the plugin pin before running the tests: some refuse to run while the submodule is off its pin.
