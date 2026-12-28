# Plan 5.6I (2026-12-27)

Status: active (2026-12-28)
Lead: Track plan lead, since 2026-12-28 00:36
Goal: Make AnyRail plan 5.6I the source of the schematic, the Layout Editor panels and the CATS desks in place of plan 5.3c. Build the lower level like any other level and keep its installed wiring unchanged.

The proposed decision is [ADR-046](../decisions/ADR-046-anyrail-5-6e-master-plan.md). It replaces [ADR-026](../decisions/ADR-026-anyrail-5-3c-master-plan.md) when accepted.

## Done when (D1227-8be8)

- ADR-046 is accepted and supersedes ADR-026.
- The schematic sheet, the Layout Editor panels and the CATS desks are rebuilt from the `.any` file and approved by the owner.
- The lower level's installed devices are unchanged and built through the general path with a frozen list.
- Panels, desks and sheets say "Lower Level".
- The hosts and the site are deployed.

## Decisions

Owner, 2026-12-27 unless dated.

| Id | Decision |
|----|----------|
| D1227-4791 | Plan 5.6E is the new schematic source and the move is a project. The build reads the AnyRail `.any` file only, with no XML export. |
| D1227-17d6 | The -15 in level is the "lower level". The main level's 0 in deck is the "low line" and its +4 1/4 in deck the "high line". "Off-island staging" keeps the word, and so does Operations Pro and STS "staging". The site was renamed in #3225. Code, data, panels and desks still say staging. |
| D1227-b27b | The staging-only build path and its locked-reference checks go. The lower level builds like any other level (ADR-030, ADR-033). Its installed and wired devices are frozen. |
| D1227-3311 | Frozen means every wired row: turnouts, buttons, turnout feedback and block detectors keep their addresses and names. Only head 6LB is wired, so signal wiring is open work. Lower level masts should not need to change ("not a hard rule"). |
| D1227-8be8 | The definition of done, above. |
| D1227-f21e | The plywood cut sheets and the site's `/cuts/` pages are separate work. |
| D1228-fb11, D1228-1ab2, D1228-87d9 | 2026-12-28: no new tests, no new factory and no change to the lower level. No guard test, pin file, parity test, new lock or second ADR. |
| D1228-133a | 2026-12-28: the old staging-only modules are deleted when proven. |
| D1228-4025 | 2026-12-28: the ADR is required. Work that does not depend on the new file name being locked into the ADR goes ahead now. The final `.any` file is pending, and the track will not change. |
| D1228-959b | 2026-12-28: plan 5.6I is final and frozen. It replaces 5.6E as the source named in D1227-4791. |
| D1228-392f | 2026-12-28: renumber the main level so every turnout on the railroad has its own number. The lower level keeps its wired numbers. D1228-da1c sets the number scheme. |
| D1228-d87e | 2026-12-28: main and upper level stations become desk areas with codes and sheets like the lower level's. The owner has already given the station names. |
| D1228-ebf8 | 2026-12-28: the helix coils may stand one column further east than on the approved draft ("The second drawing is fine"). |
| D1228-da1c | 2026-12-28: main level turnouts take odd numbers 101 to 145, west to east. It replaces the "plan number plus 100" proposal and D1228-22e6 (115 and 117 for the three-way). The lower level keeps 1 to 39. |
| D1228-ab6c | 2026-12-28: the main level may reuse keys 101 to 131, which the old plan's never-built rows held ("placeholders in the 5.3f plan ok to reuse and shift"). It is a one-time exception to "a key is never reused" ([`factory/data/README.md`](../../factory/data/README.md)). ADR-046 will list the reused keys. Before the reuse, a lane checks that no live file still holds an old 101 to 131 row. |
| D1228-9230, D1228-3ef5 | 2026-12-28: the off-island staging station is McKees Rocks, code MR; the other six codes are accepted. The lower level's "McKees Rocks" and "McKeesport" labels on the two helix tracks were placeholders and go when the rebuilt look is approved. Operations Pro and STS are not touched (R71). |
| D1228-eb48 | 2026-12-28: the recorded lengths of blocks 37B-helix and 39B-helix follow 5.6I; the helix itself does not change. The swap lane must show piece by piece that all the extra length lies past the top of the helix, or stop. |
| D1228-764e | 2026-12-28: the lower level band's fold moves so that switches 1 and 3 are below on the loop. Drawing only; the look is approved from a picture. Picture picked 2026-12-28: turnout 1 flipped and two columns left. |
| owner, 2026-12-28 | 5.6I answers anything the plan itself settles. Looks, ADR-046, the lower level's installed devices and the Coke Works stub still go to the owner. |

## The plan

The frozen source is `HART-56I-Track.any`, kept outside the repo; its sha256 starts `af5b20c7039d269c`. The work so far was done on 5.6E, and the track is the same. Before the rebuild the lead compared the two with the plugin's plan reader:

- 373 track parts (313 track, 58 turnouts, 1 double crossover, 1 three-way) are equal part for part in every end's position, height and angle, part type and layer.
- The 386 connections, 36 open ends and three connected pieces (329, 41 and 3 parts) are equal.
- Scenery was not compared, and by its notes 5.6I changed scenery only.
- The desktop AnyRail check of the full revision that the plan's notes ask for is the owner's and is not done.

- 5.6E's lower level is the same track as 5.3c (all 23 switches within 0.04 cm, and all 349 track ends).
- The low and high lines are new, with 22 live turnouts numbered 01 to 24. Numbers 17 and 23 are unused, and 15 is a three-way.
- Two loose hidden "Legacy" pieces are left out by layer.
- The owner approved the look of a draft 5.6E sheet on 2026-12-28 ("that looks great"). The draft was built outside the repo and is not a panel approval.

## Main level numbers and stations

**Turnout numbers** (D1228-da1c), west to east. The three-way 15 has two sets of points and takes two numbers. The main level has no crossovers (checked on the plan's connections), so 22 turnouts take 23 numbers.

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

**Station codes** (D1228-d87e, D1228-9230). The names are the station bars of the 5.6E draft sheet (D1227-bf0d), with McKees Rocks for off-island staging.

| Station | Code |
|---------|------|
| Kosmos Cement | KC |
| Calgon Carbon | CC |
| Aristech Chemical | AC |
| A. Stucki Co. + Ferrell Gas | SF |
| Shenango Coke Works | CW |
| North Yard | NY |
| McKees Rocks (off-island staging) | MR |

## For the owner's review

Lead's calls on the advisor's picks. Both main lines (low line and high line) are level 2 in the data, and level 3 stays in the code, empty. The old Switch 121 was never installed (a virtual row), so its wiring exception of 2026-11-30 lapses with the old rows; this was sent to the owner, with no word yet.

## Lanes

| Lane | What | State | PR |
|------|------|-------|----|
| L0 | This page and ADR-046 (Proposed) | Merged | #3418 |
| P | Read-only plan of the lower level unification | Done (no PR) | |
| S3 | Rename the shared code: `strand_keys.py`, `strand_records.py`, the writer name and row type in `device_map_rows.py` | Merged | #3419 |
| S2 | The lower level's part block numbers come from `block_numbering.csv`, not from the builder's last output | Merged | #3420 |
| S4a | The general switch rows can take the lower level's as-built wiring; no output changes | Merged | #3423 |
| S4b | The build uses that path for the lower level's switch rows; `device_map_staging_switches.py` is deleted. A review found one stop the old module made and the new path did not (a turnout or feedback row bound by a name that is neither its wired address nor its user name); it is kept as `check_staging_bindings` | Merged | #3424 |
| S5a | The general path can make the lower level's block and part rows (`device_map_as_built.py`, not called by the build yet); no output changes. A review found one stop the new path lacked (a line role on an OS block); it is added, and the PR lists 21 stops | Merged | #3428 |
| S5b | The general path can make the lower level's occupancy and spare rows; no output changes. A review ran the old and new paths on about 1,800 altered inputs and found no lost or wider stop | Merged | #3430 |
| S5c1 | The build uses that path for the lower level's block, part, occupancy and spare rows; every generated file is unchanged. The two test cases that expected an owner's `cp` or `node` to be overwritten now expect the stop. For the owner's review, differences on data that does not exist today: with renamed blocks in a swap or a chain, the new build names the right block where the old one named the other; an owner's role `fb` or `turnout` on a wired block gets a description ending "on LCOS node N" | Merged | #3432 |
| S5c2 | `device_map_staging.py` and `device_map_staging_beans.py` are deleted; the names still used moved with their code unchanged, and the old path's test cases moved to the new path | Merged | #3433 |
| S6a1 | The general path can make the inputs of the lower level's mast plan (`device_map_as_built_masts.py`, not called by the build yet); no output changes. A review found one stop the new path lacked (a drawing key on a row of the wrong layer); it is added. For the owner's review, on data that does not exist today: each key must now sit on the row of its own ID, so some altered rows the old path let through now stop, and five stop messages have new words | Merged | #3436 |
| S6a2 | The general path can make the lower level's mast and head rows and plan facts, cell for cell (65 rows); not called by the build yet, no output changes. Every lower level cell stays as built: names, control point, comments, notes and Head 6LB's address. A review ran the old and new paths on about 1,100 altered inputs and found no code fault; the differences on data that does not exist today are in the PR's `Decision:` comment | Merged | #3438 |
| S6b | The build uses that path for the lower level's mast and head rows; every generated file is unchanged and Signal Mast Logic needed no rediscovery. For the owner's review, on data that does not exist today: `build_masts.py` run on its own now also checks `block_overrides.csv` against the drawing, so a dropped split row stops it where it passed (`build_device_map.py` stops on it before and after) | Merged | #3441 |
| S6c | `device_map_masts.py` is deleted and its test cases moved to the new path. `device_map_mast_place.py` stays as the placement rule and no longer reads through `staging_device_map.py`. For the owner's review: the deleted module's long description held two details now written only in `archive/` (the Mast 67 west and Mast 68 east example, and why heads are internal) | Merged | #3443 |
| S7a | Names that `staging_device_map.py` only passed on are read from their own modules; `build_masts.py`, `build_device_map.py`, `build_cats_panel.py` and `cats_panel_bound.py` no longer import it. No output changes; a review found nothing | Merged | #3446 |
| S7g | Names in `staging_device_map.py` that nothing uses are deleted (three functions and the names it only passed on; 543 lines to 495). No output changes; a review found nothing that breaks. Two texts still give the old place of a name, left on purpose: an error message (message texts stay as they are until S9) and a line in a test file another worktree is changing | Merged | #3448 |
| S7 (rest) | Not done, for the owner's review (lead's call on the advisor's pick, confidence medium to high): `staging_device_map.py`, `staging_mast_rows.py` and `staging_records.py` stay as the lower level's as-built reader. After S6 they hold no build path; they read the committed master and `masts.csv`. The main and upper readers cannot take the lower level without changing `signals.json` and `tables.xml` (frozen Layout Editor idents, JMRI names, several blocks on one strand, masts at end bumpers), so deleting the modules would only move the same code to other files, and the Layout Editor move is the one step that can disturb `tables.xml`. ADR-046 asks for the staging-only build path to go, which S6 finished. The owner can still choose the move (into existing files, or into one new module) | Stopped | |
| S8 | Station sets for any level. Not done before the frozen file, for the owner's review (lead's call on a read-only scoping, about 80% sure): the lower level's station sets come from `stations.csv` and `sheets.csv`, which hold lower level rows only; main and upper get placeholder control points from `interlockings.csv` in another shape (no desk code, no station tracks, no detail sheets), and neither builder can make the other's output. A builder that takes a level would have nothing to run on until the rebuild brings station rows for the other levels, so it moves to R1, and the names to S9 | Became R1-D; the names are S9 | |
| S9 | Labels renamed from staging to lower level | Later | |
| R1-A | ADR-046 names the 5.6I file. Where the file lives for the build is still open | Merged | #3453 |
| R1-B | A graph from the `.any` file alone, in two steps: proof on the 5.3c file, then the swap to 5.6I | Step 1 trial running on the plugin's draft (model-railroad-skills#112) | |
| R1-C | The plan readers take the plan path from `ANYRAIL_PLAN` and read only the largest connected piece | In review; three review findings being fixed; the three added test methods come out | #3456 |
| R1-D | Station sets for any level (was S8). D1: station sets take the level and section. D2: the rest, with R1-E | D1 merged; D2 goes with R1-E | #3455 |
| R1-T | Trial build with throwaway numbers, to list every stop and every lower level byte that moves | Not started; waits on R1-B | |
| R1-E | Main level data: numbers, station codes, the key exception | Not started; waits on R1-B, R1-D and R1-T | |
| R1-F | The schematic sheet | Not started; waits on R1-E and the owner's approval of the sheet | |
| R1-G | Layout Editor panels, `tables.xml` and Signal Mast Logic | Not started; waits on R1-F, the owner's approval and a clear operating flag | |
| R1-H | CATS desks | Not started; waits on R1-G and the owner's approval | |
| R1-I | Labels to "Lower Level" (S9) | Not started; waits on the owner's approval, with R1-F to R1-H | |
| R1-J | Track plan page and the other site pages that show the plan | Not started; waits on R1-C and R1-F | |
| R1-K | ADR-026 superseded, the schematic recipe and pipeline pages | Not started; waits on R1-E | |
| R1-L | Pull the tables, then deploy the hosts and the site | Not started; waits on all the lanes above | |
| Debt | Move the `.any` reader into the schematic-maps plugin (model-railroad-skills#94 item 15). A plugin setting for a switch's row (model-railroad-skills#97) is drafted as model-railroad-skills#98: its third round draws the 5.6E sheet with no faults and one difference from the approved draft (the track from 20 to 19 is one column shorter); it is merged with its follow-up (model-railroad-skills#103), and hart pins that plugin commit (#3427, sheets unchanged). Plugin drafts model-railroad-skills#101 (reader fixes) and model-railroad-skills#102 (the `switch_side` setting) are merged after a trial on the real sheet, and hart pins plugin 0.1.60 (#3431): the sheet, the plan lengths and the fingerprints did not move. The other means the sheet needs to state and override its look are asked for in model-railroad-skills#99: the `mirror` setting (model-railroad-skills#104) and the `column_offset` setting (model-railroad-skills#105) are merged after a trial on the real sheet, and a faster search for it (model-railroad-skills#107) and a switch moved within the band's width (model-railroad-skills#106) are merged after a trial on the real sheet, and hart pins plugin 0.1.64 (#3435, #3437, #3442, nothing of ours moved). With the width kept, the track from 20 to 19 is drawn at the approved length and the upper stub beyond 19 ends one column short, which the owner has been asked about. A stub shortened to its bumper, picked by its leg (model-railroad-skills#108), is merged after a trial on the real sheet, and hart pins plugin 0.1.65 (#3445, nothing of ours moved); the sheet does not use it, since its stubs are short already. A switch lined up with one of another band (model-railroad-skills#109) is merged after a trial, and hart pins plugin 0.1.66 (#3449, nothing of ours moved): with it switch 35 stands over 22 without the owner script's step, and the helix coils come out one column further east than on the approved draft, which the owner has accepted (D1228-ebf8, `align_column {"35@39": "22"}`); the sheet does not use it yet. The helix tag letters and side (model-railroad-skills#110, plugin 0.1.67) and relabel by place with levels by height (model-railroad-skills#111, plugin 0.1.68) are merged after trials. hart pins 0.1.67 (#3451, merged) and 0.1.68 (#3452, merged). A graph builder that reads the `.any` file alone is drafted as model-railroad-skills#112 | Running | |

The S lanes run one at a time, in the order shown. Each lane is proven by what exists: the generated files come out byte-identical after a regenerate, the current tests pass and the approval fingerprints do not move. A lane that cannot show that stops and reports.

Left open after S5 (lead's call after the advisor's check on #3420, for the owner's review): a lower level block that is no part and has no bean names from the owner still takes the next free number without a row in `block_numbering.csv`. No such block exists today, and two builds of the same data agree. If a field row is removed or loses both names, that block's number can move when other names change.

## What the rebuild has to change

These are later lane work, found in the repo on 2026-12-28.

- The schematic recipe ([`schematic-system-draft.md`](../../docs/ops/schematic-system-draft.md)) reads AnyRail's XML export and picks each graph with a `Staging` section filter.
- `jmri/build/anyrail/levels_svg.py` and `jmri/build/schematic/plan_lengths.py` default to the 5.3c file name. `levels_svg.py` also reads the version from a `Version <number>` file name and expects exactly three switch heights with main at 0.
- ADR-026 names plan 5.3c as the master.
- Unique bare switch numbers are enforced (hartlib `railroad_invariants.py`). All 527 generated rows of the old level 2 and level 3 go in R1-E.

## Hand-off

- Decided: as the tables above say. There are no new tests in this project (D1228-fb11, D1228-87d9): #3455 stays as merged and #3456 lands without its three added test methods.
- Waits on the owner:
  1. How the fold reaches the repo. The picture is picked ("the first one is good"): turnout 1 flipped and two columns further left; a draft full sheet with it, built outside the repo, was sent and is not a panel approval. A, move the fold everywhere and pin the block ids (lead's pick); the pin list may count as a "pin file" (D1228-1ab2), so nothing is built on A before the owner's yes. C, leave the repo's fold as it is. B, the sheet only, is not possible today.
  2. The Coke Works upper stub beyond 19: whether it may end one column short (plugin `keep_width`). A true picture pair is still owed.
  3. Accepting ADR-046.
  4. Approving the sheet, the panels and the desks when they are rebuilt.
- Next: fix the findings on #3456 and land it; the R1-B trial is running on the new head of model-railroad-skills#112; then R1-T, R1-E and R1-F in that order.
