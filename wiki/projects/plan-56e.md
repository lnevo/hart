# Plan 5.6I (2026-12-27)

Status: active (2026-12-28)
Lead: plan-56e lead, since 2026-12-29 01:41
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
| D1228-fb11, D1228-87d9 | 2026-12-28: no new tests and no change to the lower level. No guard test, pin file, parity test or second ADR. The owner's later D1228-764e changed the lower level look. |
| owner, 2026-12-28 23:46 | The limit on factory changes in this project (it was read from D1228-1ab2, "no need to add more factory") is taken out: "freeze ended a while ago". Factory and check changes this project needs are allowed, by the usual process. |
| D1228-133a | 2026-12-28: the old staging-only modules are deleted when proven. |
| D1228-4025 | 2026-12-28: the ADR is required. Work that does not depend on the new file name being locked into the ADR goes ahead now. The final `.any` file is pending, and the track will not change. |
| D1228-959b | 2026-12-28: plan 5.6I is final and frozen. It replaces 5.6E as the source named in D1227-4791. |
| D1228-392f | 2026-12-28: renumber the main level so every turnout on the railroad has its own number. The lower level keeps its wired numbers. D1228-da1c sets the number scheme. |
| D1228-d87e | 2026-12-28: main and upper level stations become desk areas with codes and sheets like the lower level's. The owner has already given the station names. |
| D1228-ebf8 | 2026-12-28: the helix coils may stand one column further east than on the approved draft ("The second drawing is fine"). With the Coke Works on its own band, 35 no longer stands over 22; the owner accepted the draft without it. |
| D1228-da1c | 2026-12-28: main level turnouts take odd numbers 101 to 145, west to east. It replaces the "plan number plus 100" proposal and D1228-22e6 (115 and 117 for the three-way). The lower level keeps 1 to 39. |
| D1228-ab6c | 2026-12-28: the main level may reuse keys 101 to 131, which the old plan's never-built rows held ("placeholders in the 5.3f plan ok to reuse and shift"). It agrees with the owner's later rule that a retired name may be used again when the naming convention gives it again. ADR-046 will list the reused keys. Before the reuse, a lane checks that no live file still holds an old 101 to 131 row. |
| D1228-9230, D1228-3ef5 | 2026-12-28: the off-island staging station is McKees Rocks, code MR; the other six codes are accepted. The lower level's "McKees Rocks" and "McKeesport" labels on the two helix tracks were placeholders and go when the rebuilt look is approved. Operations Pro and STS are not touched (R71). |
| D1228-eb48 | 2026-12-28: the recorded lengths of blocks 37B-helix and 39B-helix follow 5.6I; the helix itself does not change. The swap lane must show piece by piece that all the extra length lies past the top of the helix, or stop. |
| D1228-764e | 2026-12-28: the lower level band's fold moves so that switches 1 and 3 are below on the loop. The look is approved from a picture. Picture picked 2026-12-28: turnout 1 flipped and two columns left. The fold, on Main West, goes in now. Masts are named by direction on the schematic, so masts 2 and 4 are renamed (2L and 2R swap, 4RA to 4LA, 4RB to 4LB). Done in #3464. |
| owner, 2026-12-28 | 5.6I answers anything the plan itself settles. Looks, ADR-046, the lower level's installed devices and the Coke Works stub still go to the owner. |
| owner, 2026-12-28 | Barn: the station bar no longer covers the engine house, and Engine House stands beside it. The station list for the maps may be kept by hand. |
| owner, 2026-12-28 | Brick and Plane are two places: two stations and two interlockings. |
| owner, 2026-12-28 | The "Neville Island West" label and the McKees Rocks and McKeesport labels are removed. The ENGINE HOUSE label on the panel is fine. The WEST YARD label goes beside its tracks. |
| owner, 2026-12-28 | A retired name may be used again when the naming convention gives that name again. |
| owner, 2026-12-28 | The HELIX OUTER and HELIX INNER labels stay where McKees Rocks and McKeesport stood ("yes I want the inner outer labels"). |
| owner, 2026-12-28 | Main level look: the draft "v9" replaces the one-band draft approved at 00:01 (see Main level look). |
| D1228-fb11, D1228-87d9 | With no new tests, the R1-T trial reports from the 5.6I trial build: the main level drawn with both heights, part numbers unchanged (there are no loose pieces to leave out), and no empty upper level on the page. |
| owner, 2026-12-28 | Mileposts (the ADR-024 change, in R1-E): MP 5.7 is at Switch 111's points. One count, east first: from 109 east along the island main, down the inner helix, across the lower level from Princess to Brick, up the outer helix past Kosmos and Calgon, closing at 109 as 11.07 = 5.92. The lower level's count reverses, so every printed milepost there changes; the owner gets the full old-to-new list before anything is renamed. Masts 67 and 68 are renamed by the rule, to 82 and 81. The Coke Works counts on from 125. Switch 109 is the McKees Rocks turnout. |
| owner, 2026-12-28 | Stations: 101 and 105 belong to Kosmos Cement; 119 and 121 to Aristech Chemical. |
| owner, 2026-12-28 17:02 | 115 is part of Aristech Chemical. McKees Rocks holds 111 and the two staging tracks beyond it; 109 stays on the island main. Stucki is the spur off 123 and Ferrell Gas the spur off 127. The quench track gets no label. |
| owner, 2026-12-28 18:36 | Switch 109 is part of McKees Rocks (this replaces "109 stays on the island main" in the row above). The upper stub at 145 is fine as drawn. The repo-built sheet must match the approved draft: the plugin gets the settings it lacks ("I want approved schematic so fix plugin to accomodate"). At 139 the left side is of normal length and the right side is the extended quench track. |
| owner, 2026-12-28 19:23 | Switches 135 and 137 keep the draft's one-column spacing on the sheet; only the CTC desk draws them further apart. Switch 1 stays as approved in #3464 (the main level through it, the yard one row up), not as on draft v9. Car counts: Calgon Carbon counts its spur (7) and McKees Rocks its two staging tracks (46 and 24, so 70); "my guess". The Coke Works mileposts at a 0.1 step (6.8 and 6.9) may stay ("idc"). |
| owner, 2026-12-28 20:55 to 21:51 | After the deploy of #3474 ("just deploy it", 20:58). Track plan drawings: the switch labels must not cover the tracks (done, #3478). CATS desks, seen live: station labels as on the schematic, and the Main Level gets them; the Main Level stretched in width; the Coke Works about two thirds to the right with better spacing; the jog in the 133 to 141 leg gone; the two "Helix to Main Level" labels under West Ext and East Lead removed; an icon for the helix if CATS has one. Then: Brick-Plane shortened to give one or two columns to the loop around the helix tracks, a column each side of the coil, a margin column on the right and the spare left column out; the Engine House label at the bottom; all Main Level station labels at the bottom (a desk rule; the sheet keeps them above). |
| owner, 2026-12-28 22:08 | CATS desks: no "Helix to Staging" or "Helix to Main Level" wording; each coil carries its tag, H1 to the left of the Helix Outer coil and H2 to the right of the Helix Inner coil on the Main Level. The spur at 127 is extended and "A: TO COKE WORKS" gets room at full size. The lead applied the same to the lower level's coils and to "A: TO MAIN" at 129. |
| owner, 2026-12-28 23:28 | CATS desks, seen live: the spur east of 127 one column shorter, "A: TO COKE WORKS" one column over with it, one column inserted at the left; "otherwise everything looks great". Done in #3504. |
| owner, 2026-12-28 23:39 to 23:43 | CATS desks: the Main Level's Helix Inner (H2) end runs further east, its coil in line with the lower level's coils (lane R1-H3). |
| owner, 2026-12-28 23:31 to 23:39 | The word staging. Visible text changes to "Lower Level": the Layout Editor panel's name and labels, the sheet and desk titles, the site's text (R1-I). File names a visitor sees in a link stay. Internal names change (lane R1-M): LCOS node ids and data keys say lower, and no code file names a level. The owner allows the `wiring.csv` id change and the `golden.toml` path edit this needs. |
| D1228-6c9d | 2026-12-28 23:55: the station sheet titled "Staging level" becomes "Lower level" and its file `lower-level.svg`; only this sheet file moves. |
| owner, 2026-12-29 00:03 to 00:09 | CATS desks: the 133 to 141 leg is shortened to give North Yard's name room; a jog is fine if it is a longer one. Done in #3515. |
| D1229-fc48 | 2026-12-29 00:38: no "HELIX TO" wording on the Layout Editor panels or sheets; the helix ends carry H1 and H2 only. Built in R1-I by a step that puts the tags in after the layout, so no track moves (lead's pick for the owner's review; laying out with the tags would move Main 32 to 46 px and drop a block label). `helix_to` stays as the unprinted value that holds the label's room. |
| D1229-96cb | 2026-12-29: PanelPro runs on the Mac only when the owner has closed CATS there. |
| owner, 2026-12-28 | The Coke Works gets its own Layout Editor panel. No main level switch is wired ("nothing even close to wiring"), so every main level row goes in as planned. |
| owner, 2026-12-28 | The old main and upper level keys (692, never built) go without retired rows. The check's exemption is in #3470. |

## The plan

The frozen source is `HART-56I-Track.any`, kept outside the repo; its sha256 starts `6384ae7fd1c2f0ff`. It has 329 parts in one piece. On 2026-12-28 Astra removed the Legacy pieces from the file on the owner's order. The old file is kept beside it as `HART-56I-Track-withLegacy.any`, and the two were compared part by part. 5.6I needs no `loose` declaration and no `--leave-out`.

The work so far was done on 5.6E, and the track is the same. Before the rebuild, and before the Legacy pieces were removed, the lead compared 5.6E with 5.6I using the plugin's plan reader:

- 373 track parts (313 track, 58 turnouts, 1 double crossover, 1 three-way) are equal part for part in every end's position, height and angle, part type and layer.
- The 386 connections, 36 open ends and three connected pieces (329, 41 and 3 parts) are equal.
- Scenery was not compared, and by its notes 5.6I changed scenery only.
- The desktop AnyRail check of the full revision that the plan's notes ask for is the owner's and is not done.

- 5.6E's lower level is the same track as 5.3c (all 23 switches within 0.04 cm, and all 349 track ends).
- The low and high lines are new, with 22 live turnouts numbered 01 to 24. Numbers 17 and 23 are unused, and 15 is a three-way.
- Two loose hidden "Legacy" pieces, left out by layer in 5.6E, are no longer in the 5.6I file.
- The owner approved the look of a draft 5.6E sheet on 2026-12-28 ("that looks great"). The draft was built outside the repo and is not a panel approval. The draft "v9" replaced it the same day (see Main level look).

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

## Main level look

The owner approved the draft "v9" on 2026-12-28 at 14:35 ("this looks fantastic. you can build off of this"). It was built outside the repo and is not a panel approval: the repo-built sheet still needs the owner's approval in R1-F. A copy with its scripts is kept outside the repo, in the owner's Working Schematic folder under `5.6I/approved-draft-2026-12-28`.

- Three bands: Lower Level, Main Level and Coke Works. The Coke Works is its own band again, as on the 5.3f sheet. The track is split between 127 and 129 (127 and its spur stay on Main) and joined by connector A. "TO COKE WORKS" stands right of Main's A, and "TO MAIN" left of the Coke Works' A.
- Main Level: the band is as wide as the Lower Level's. The 101-103-105 runaround is one column west. The Stucki and Ferrell Gas turnouts are flipped back, so their tracks draw above the main (123, 125, 127).
- Main Level station bars: Kosmos Cement, Calgon Carbon, Aristech Chemical and A. Stucki Co. + Ferrell Gas (spanning 123 to 127) above the band; McKees Rocks below. HELIX INNER is centered on its track, and the number 127 stands above its track.
- Coke Works: the band is centered between the title block's right edge and the frame's right edge, with the title COKE WORKS at the left margin. Its columns are as wide as Main's, and the quench track (the level track through 139) is drawn longer.
- Coke Works station bars: Shenango Coke Works above and North Yard below. The Shenango Coke Works station starts after the Ferrell Gas turnout (127), at 129.
- Lower Level on the full sheet: station bars for Brick, Plane, Barn, South Yard, East End and Princess below; West Yard inside the loop above its tracks; Engine House above the top line. The LOOP TURN label is dropped.
- The label moves of the last rounds were made by script on the draft, so R1-F needs plugin settings or sheet data for them.

## For the owner's review

Lead's calls on the advisor's picks. Both main lines (low line and high line) are level 2 in the data, and level 3 stays in the code, empty. The old Switch 121 was never installed (a virtual row), so its wiring exception of 2026-11-30 lapses with the old rows; this was sent to the owner, with no word yet.

Also lead's calls of 2026-12-28: take the plugin's new track lengths, which are longer and correct; R1-B step 1 was the plugin pin only.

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
| R1-B | A graph from the `.any` file alone, in two steps: proof on the 5.3c file, then the swap to 5.6I | Merged: step 1, the plugin pin at 0.1.69 (#3460); step 2, the lower level graph and parts from 5.6I (#3467, sheets at rev 23) | #3460, #3467 |
| R1-B0 | Switch relabels keyed by plan position | Merged 11:16 on 2026-12-28 (45e9774f) | #3461 |
| R1-C | The plan readers take the plan path from `ANYRAIL_PLAN` and read only the largest connected piece | Merged | #3456 |
| R1-D | Station sets for any level (was S8). D1: station sets take the level and section. D2: the rest, with R1-E | D1 merged; D2 goes with R1-E | #3455 |
| Look | Lower level look change (D1228-764e): the fold and the mast renames | Merged; look approved 14:03 on 2026-12-28; hosts and site deployed (see below) | #3464 |
| Golden | The 8 built outputs that follow the changed masters are compared by their sources | Merged | #3463 |
| R1-T | Trial build with throwaway numbers, to list every stop and every lower level byte that moves. It also reports the main level heights, part numbers and upper level page (see Decisions) | Done 2026-12-28 (no PR, nothing committed). The main level builds through every builder only with hand patches at 15 points; 133 of 1,232 schematic tests failed in the trial, so the swap carries a large test update. Both heights draw as one Main band, part numbers are unchanged (329) and the empty upper level page is gone. The swap needs one Signal Mast Logic discovery in the sandbox (32 new masts and bumpers have no logic). Not expected: the lower level Layout Editor panel shrinks (width 2542 to 2137, 54 items shift); R1-E tries to keep it as approved first | |
| R1-E | Main level data: numbers, station codes, the key reuse, built to the three-band look (station codes unchanged) | In five steps. 1, the golden tie for `inputs/main.json`: merged (#3466, #3468). 2, plugin fixes (model-railroad-skills#114) and the pin at 0.1.71: merged (#3469). 3, level-neutral code with identical outputs: merged (#3470; its body lists what the swap does by hand). 4, the swap, with discovery and the owner's approvals of the sheet, the panels and the desks in the same PR: next. 5, docs | #3470 |
| R1-F | The schematic sheet, built to the three-band look, with the draft's label moves as plugin settings or sheet data | Not started; waits on R1-E and the owner's approval of the sheet | |
| R1-G | Layout Editor panels, `tables.xml` and Signal Mast Logic | Not started; waits on R1-F, the owner's approval and a clear operating flag | |
| R1-H | CATS desks | Not started; waits on R1-G and the owner's approval | |
| R1-H2 | CATS desks, the owner's verdict of 23:28: a shorter A spur on Main (`desk_link_run` by band), one empty column at the left (`desk_left_columns`). High review: nothing found | Merged 23:45 on 2026-12-28; approvals recorded on the owner's direction | #3504 |
| R1-H3 | CATS desks: Main's Helix Inner coil in line with the lower level's coils (`desk_helix_run` by tag). High review: nothing found | Merged 23:55, deployed 23:58 on 2026-12-28 | #3505 |
| R1-H4 | CATS desks: 141 two rows above 133, the leg level for two cells into 141, so North Yard's name stands a row higher. Settings only, no code review needed | Merged and deployed 00:28 on 2026-12-29 | #3515 |
| R1-I | Visible text to "Lower Level": the Layout Editor panel's name and labels in `tables.xml`, the level title (`level_title`) on sheets and desks, the site's text | Built and committed in the worktree `agent-acda5ec4f76554c1d` (head d98c3033, not pushed): SML discovery ran and gave identical logic; `make ready` stops at the golden compare on five LCOS and wiring outputs whose only difference is the word. Waits on R1-I0 | |
| R1-I0 | `golden.toml` only: those five outputs follow the scripts that word them, as #3482 | Not started (an agent was stopped at 00:54 on 2026-12-29 for the lead's clear); brief in `~/.cache/hart/plan-56e/brief-R1-I0-golden.md` | |
| R1-M | Internal names (was S9's names): LCOS node ids and data keys to lower, code files named by what they do | N1 merged (#3531, 01:52 on 2026-12-29; hartlib's `lcos_nodes.py` id pattern follows) and N2 merged (#3532, `d140b4b5`, 02:20; the fingerprint's key and `script` hash edited by hand, the drawing and approval checks match). N3 merged (#3541), N4 merged (#3547) and N6 merged (#3545); see the hand-off. Left: N7, then N5. The plan of 23:52 on 2026-12-28: N1 the 9 LCOS node ids (`wiring.csv` level 1 cells by hand, retired-key rows), N2 `inputs/staging.json` to `lower.json` with the factory paths, N3 the `staging` section to `lower`, N4 13 files named by what they do (`build_station_sets.py`, `device_map_as_built_reader.py`), N6 the track plan's level key, N7 prose, N5 public names in code last | |
| R1-J | Track plan page and the other site pages that show the plan | Not started; waits on R1-C and R1-F | |
| R1-K | ADR-026 superseded, the schematic recipe and pipeline pages | Pipeline page, unpark page and track lengths page merged (2026-12-28). Left: ADR-026's status, which waits on the owner accepting ADR-046, and the recipe page, which the golden compare refused (see Open follow-ups) | #3498, #3499 |
| R1-L | Pull the tables, then deploy the hosts and the site | Not started; waits on all the lanes above | |
| Debt | Move the `.any` reader into the schematic-maps plugin (model-railroad-skills#94 item 15). A plugin setting for a switch's row (model-railroad-skills#97) is drafted as model-railroad-skills#98: its third round draws the 5.6E sheet with no faults and one difference from the approved draft (the track from 20 to 19 is one column shorter); it is merged with its follow-up (model-railroad-skills#103), and hart pins that plugin commit (#3427, sheets unchanged). Plugin drafts model-railroad-skills#101 (reader fixes) and model-railroad-skills#102 (the `switch_side` setting) are merged after a trial on the real sheet, and hart pins plugin 0.1.60 (#3431): the sheet, the plan lengths and the fingerprints did not move. The other means the sheet needs to state and override its look are asked for in model-railroad-skills#99: the `mirror` setting (model-railroad-skills#104) and the `column_offset` setting (model-railroad-skills#105) are merged after a trial on the real sheet, and a faster search for it (model-railroad-skills#107) and a switch moved within the band's width (model-railroad-skills#106) are merged after a trial on the real sheet, and hart pins plugin 0.1.64 (#3435, #3437, #3442, nothing of ours moved). With the width kept, the track from 20 to 19 is drawn at the approved length and the upper stub beyond 19 ends one column short, which the owner has been asked about. A stub shortened to its bumper, picked by its leg (model-railroad-skills#108), is merged after a trial on the real sheet, and hart pins plugin 0.1.65 (#3445, nothing of ours moved); the sheet does not use it, since its stubs are short already. A switch lined up with one of another band (model-railroad-skills#109) is merged after a trial, and hart pins plugin 0.1.66 (#3449, nothing of ours moved): with it switch 35 stands over 22 without the owner script's step, and the helix coils come out one column further east than on the approved draft, which the owner has accepted (D1228-ebf8, `align_column {"35@39": "22"}`); the sheet does not use it yet. The helix tag letters and side (model-railroad-skills#110, plugin 0.1.67) and relabel by place with levels by height (model-railroad-skills#111, plugin 0.1.68) are merged after trials. hart pins 0.1.67 (#3451, merged) and 0.1.68 (#3452, merged). A graph builder that reads the `.any` file alone (model-railroad-skills#112) is merged, and hart pins plugin 0.1.69 (#3460, sheets unchanged) | Running | |

**Look lane** (#3464). The owner saw the sheet, the panel as PanelPro paints it in the sandbox and the desks from the repo's renderer, and said at 14:03 "the lower level looks good". The le-panel, cats-ctc and cats-abs approvals are recorded. The high review found nothing. The site is deployed, and the Pi and Windows were deployed at 14:15 on the merge commit (451e0c424). The fold went in without a pin list: two drawn pieces took re-spelled row ids (Track Main West `block:1A-23A` to `block:1A-23A#1+1A-23A#2`; Track Brick-Plane `block:1C-5A#1+1C-5A#2` to `block:1C-5A`), with the old ids in `retired_keys.csv`. Track names, addresses, nodes and pins are unchanged.

The S lanes run one at a time, in the order shown. Each lane is proven by what exists: the generated files come out byte-identical after a regenerate, the current tests pass and the approval fingerprints do not move. A lane that cannot show that stops and reports.

Left open after S5 (lead's call after the advisor's check on #3420, for the owner's review): a lower level block that is no part and has no bean names from the owner still takes the next free number without a row in `block_numbering.csv`. No such block exists today, and two builds of the same data agree. If a field row is removed or loses both names, that block's number can move when other names change.

## Open follow-ups

- [`SCHEMATIC_SPEC.md`](../../docs/ops/SCHEMATIC_SPEC.md) and [`schematic-system-draft.md`](../../docs/ops/schematic-system-draft.md) still describe `map`. The golden compare holds them byte for byte, so they need a process PR first. Lane R1-K wrote the recipe's change for plan 5.6I and the check refused it (`changed outputs/docs/ops/schematic-system-draft.md (source)`); the patch is kept at `~/.cache/hart/plan-56e/recipe.patch`, and its new commands gave `parts.json`, `staging.json` and `main.json` byte for byte. `SCHEMATIC_SPEC.md` still names plan 5.3b. Since lane N2 (#3532) the page's commands also write `staging.json`, which nothing reads (`lower.json` is the file; a review finding on #3532, held by the same refusal). The process PR can be done in this project since the owner took out the limit on factory changes (23:46 on 2026-12-28).
- The `repo-guide` check runs only in `make static`, not in `make ready`.

## What the rebuild has to change

These are later lane work, found in the repo on 2026-12-28.

- The schematic recipe ([`schematic-system-draft.md`](../../docs/ops/schematic-system-draft.md)) reads AnyRail's XML export and picks each graph with a `Staging` section filter.
- `jmri/build/anyrail/levels_svg.py` and `jmri/build/schematic/plan_lengths.py` default to the 5.3c file name. `levels_svg.py` also reads the version from a `Version <number>` file name and expects exactly three switch heights with main at 0. R1-C (#3456) let both take `ANYRAIL_PLAN` and added the version for the 5.6I file name.
- ADR-026 names plan 5.3c as the master.
- Unique bare switch numbers are enforced (hartlib `railroad_invariants.py`). All 527 generated rows of the old level 2 and level 3 go in R1-E.

## Hand-off

- Decided: as the tables above say. There are no new tests in this project (D1228-fb11, D1228-87d9). The first lead's session (Track plan lead) ended at 16:40 on 2026-12-28 in the fix round of #3470; the lead since 16:49 is named on the Lead line. Dispatch's standing go carries over. Nothing is blocked.
- Waits on the owner:
  1. Accepting ADR-046.
  2. The look of the CATS desks on the live screen (the Main band, the Coke Works' place).
  3. Whether a closing lane is added: a new plan goes through in one pass (the builders' read-your-own-output order, the look edits as settings, the new-plan recipe, proven by one clean rebuild of 5.6I; about half a day after the swap).
  4. Plugin draft model-railroad-skills#113 (`station_layers`, stations from the plan's layers) is not this project's; it is left alone unless the owner wants it in the swap.
- R1-E4, the swap, is merged (#3474, `f82cdcb6`, 21:04 on 2026-12-28) with the minimum of R1-J, plugin 0.1.72 and the draft v9 look. The owner saw the sheet, the three panels, both desks and the track plan page and said at 20:58 "just deploy it"; the le-panel, cats-ctc and cats-abs approvals are recorded. The site, the Pi and Windows are deployed on that commit (21:06).
- Track plan labels: merged and on the site (#3478, `c8dbfd05`).
- CATS desks (lane R1-H1): merged (#3484, `199e6d16`, three rounds, each with a high review) and deployed to the site, the Pi and Windows at 23:00 on 2026-12-28 (host stamps at `72bb22bd`). The cats-ctc and cats-abs approvals are recorded on the owner's direction; the owner judges the desks on the live screen and has not yet done so. What the desks now have: station names from the sheet's own stations, at the bottom on the lower and Main levels; a wider Main Level; the Coke Works about two thirds across; the 133 to 141 leg straight; blocks back for 107-109, 123-125, 131-133 and 133-135; Brick-Plane shortened with a margin right of the helix loop; a coil image at the four helix ends (`jmri/resources/misc/cats_helix.png`; CATS has no helix element, a cell can hold an image) with H1 and H2 tags; longer A connector spurs. Two gate lines were added for this project: #3473 and #3482 (`golden.toml`).
- To look at on the live desks: the coil image has never been seen in a running CATS; on the lower level H2 sits close between its coil and the K loop's mast; "A: TO COKE WORKS" ends near the right edge; Helix Outer on the Main Level is not centred on its track; Engine House at the bottom stands right of its tracks; the Mast 32R hotspot is 26 px from Switch 31's on the site's desk picture.
- Left behind on disk, safe to remove once the owner has looked: renders in `~/.cache/hart/plan-56e-v9/`. Other worktrees also change the desk files (`agent-a2e55eff73f1e5094`, `agent-af129c4cf24510171`): whichever lands next must rebuild the desks.
- Known flaws in the merged build: Mast 108R's label crosses the area bracket at 107 on the sheet (needs a plugin setting); track 107 to 109 has no block of its own on the desks; on the Main Level station sheet the 106RB label sits over the number 103; the share card `www/assets/share/layout-index.jpg` was not rebuilt. Not checked: the hart-ops tests, PanelPro and CATS on a screen.
- Docs (lane R1-K): `wiki/pipelines/schematic-panels.md`, `docs/parked/UNPARK.md` and `docs/jmri/TRACK_LENGTHS.md` (with its script and three code comments) say plan 5.6I (#3498, #3499, merged 23:17 on 2026-12-28). #3499 changed comments in one file the hosts get (`hartlib/layout/block_lengths.py`); it rides with the next host deploy. It landed without a `/code-review` (five lines of text, no behaviour).
- R1-I0 is merged (#3520, `bcade2e9`, 01:16 on 2026-12-29): `golden.toml` names the scripts that word the LCOS sheets, the wiring deck, the signal plan workbook and the wiring inventory as their sources. The lead allowed an edit to the one existing test from #3463 that pinned `lcos_head_rules.py` as not freeing the sheets; it is listed for the owner's review. High review: two findings, one fixed, one judged wrong by the finding-verifier.
- R1-I with R1-H5 is merged (#3526, `3db8a673`, 01:35 on 2026-12-29): the panel, sheets, desks, wiring pages and the LCOS differences page say Lower Level, helix ends say H1 and H2, and on the desks Main's HELIX INNER stands three cells nearer H2 (D1229-969c). The approvals for le-panel, cats-ctc and cats-abs are recorded (R21). The site is deployed (01:40). The Pi, Windows and the Mac were deployed by the Superintendent at 07:06 on 2026-12-29 on the owner's yes (`253c1bbf`, `tables.xml` equal to main); #3516 is merged since.
- `A: TO COKE WORKS` stays as deployed (owner, 07:13 on 2026-12-29, his pick of three drawn options): it starts at the 127 track's end, LEFTCENT on (59,15), and runs along the row above the coil and H2. Lane R1-H6 was closed with no change. Why the label cannot start east of H2: both desks already use all 63 columns their window fits (`host_screen` in `preferences.json`: the 1920 px monitor less 20 px, at 30 px a cell), CATS has no scrollbar, and the text is about 4.4 cells wide. The two options not taken: the coil and H2 four cells west (settings only: `desk_helix_run` and `desk_helix_name` H2 dropped), or the short text `A: COKE` (a desk-only code change, since the wording comes from `plan_overrides.json`'s bands). The drawings are in `~/.cache/hart/plan-56e/R1-H6/`.
- The PanelPro test: plain `make panelpro-test` fails for a lane that changes a deployed jython script with the tables (it loads the branch's `tables.xml` with the last deploy's scripts; here `hide_band_panels.py`). It passed as a rehearsal on a copy of the profile and user files with a local empty broker (`panelpro_session.sh`, the rehearsal steps; an unreachable broker makes JMRI skip every startup action). A process lane is owed. The log also holds 64 lines "CATS desk window class failed: getName(): expected 1 args; got 0" from `hide_cats_desk_windows.py`, not looked into.
- The site's pages say lower level (lane R1-J2, #3530, merged and deployed 01:52 on 2026-12-29; seen live on the roadbed and signals pages): the clinic photo's alt, the layout-docs drawings D2, D3, P0, P1 and P2 (kept by hand; their builder is archived), the signals, JMRI additions, roadbed and repository guide pages, and the briefing, videos and gallery data. Held out of it by the golden compare: the track plan share card (its caption and alt still say Staging; `composites.py` `TRACK_PLAN_LEVELS`, its test, the image, `share-cards.json`) and the `publications.json` blurb "Staging, main and upper level on one sheet". Both are done since (lane R1-J3, #3538, `9f946bf4`, merged and deployed 07:20 on 2026-12-29, medium review, no finding; seen live: the blurb and the track plan page's card alt).
- The session 4 signs are merged (lane R1-K, #3536, `45cbac6a`, 07:14 on 2026-12-29; medium review, no finding; owner's yes to the 9-plate sheet at 07:04): nine plates, LOWER on the five lower ones (CP 101 and CP 115 added; CP 127, 201, 211, 217, 223 and 225 dropped; CP 107 lists 107 and 109). One existing test was edited, listed for the owner: the level word, and the least count of interlockings from 11 to 9 (it failed on main; `make test` collects no test there). Printing the sheet is the owner's. The README's Re-run lines name a root `.venv` this Mac does not have (the ops venv ran it). The committed `Wiring_Schematic.pptx` (not published; it still says Staging) is left as it is: a rebuild also changes nodes (21 to 19), boards and pins.
- The golden compare refused four intended changes on 2026-12-29 (the track plan page's head, `docs/index.html`, `docs/ops/session4`, `schematic-system-draft.md`). The advisor's answer (02:04, 80 percent sure, for the owner's review): one process lane, narrow source rules in `golden.toml`, an output follows the hand-edited file it is copied or filled from; the test is rows added to one existing case. Brief: `~/.cache/hart/plan-56e/brief-R1-G-golden-sources.md`; trial copy beside it. High review before it lands.
- The golden lane is merged (R1-G, #3534, `3211ddd7`, landed by the Superintendent at 07:07 on 2026-12-29 on the owner's yes). It adds narrow source rules to `golden.toml`: the track plan page follows `share-cards.json`, `docs/index.html` and the search index follow `publications.json`, `docs/ops/session4` follows its own folder, and `schematic-system-draft.md` and `SCHEMATIC_SPEC.md` each follow their own file. It edits two existing tests (D1228-fb11: the one case of `test_snapshot_golden.py`, 806 lines on main and 817 now, over its limit, and the pinned set in `test_snapshot_outputs.py`). A high review gave four findings: the red test (fixed), folder-wide note rules (confirmed, now per file), the search index on revision bumps (wrong as claimed) and any card edit freeing the track plan page (stated in the comment). The fixes were reviewed again with no finding. A second rule of the same kind is merged (R1-G2, #3540, `b8f39a5f`, 07:17; high review, no finding; no test edited): `layout-index.json` may differ when the same PR changes `www/assets/layout/HART_le_schematic.png`, whose input hash it holds. The owner's yes (07:13) covers that one rule; anything wider goes back to him.
- Lane N3, the section key `staging` to `lower`, is merged (#3541, `1d62e72b`, 07:26 on 2026-12-29; high review, no finding): 8 data files, 21 code files, 3 factory lists, the docs that name the key, the fingerprint and the restamped `HART_le_schematic.png` (pixel for pixel the same). 27 existing test files follow the key, listed for the owner; no new test. It also added a `main line` row to `retired_keys.csv`, and `schematic-system-draft.md`'s notes name `lower.json` and the `lower` section. Panels, tables, desks and drawings do not move. Five hartlib files of it are files the hosts get (`hand_lists.py`, `layer_files.py`, `plan_facts.py`, `track_names.py`, `wiring_rows.py`); they ride with the next layout deploy, which is also the first real run of #3516's Pi apply step: tell the Superintendent before starting one and watch the Pi part.
- Lane N6, the track plan's level key `staging` to `lower`, is merged (#3545, `440ea4e6`, 07:57 on 2026-12-29; the lead read the whole diff, no `/code-review`): in `jmri/build/anyrail/` the key in `levels_svg.py`, `levels_facts.py`, `levels_page.py` and `levels_meta.json`, and `levels/staging.svg` is `lower.svg`. `levels_svg.py --check` against the plan and the page check pass; the track plan page is byte for byte the same, and its anchors stay `#staging` (a visitor's link). Three existing test files follow the key, listed for the owner; one loop in `test_levels_page.py` changed beyond a literal, since it used the key as the page anchor. Left for N5: `staging_text`, `from_staging`, `staging_switch` and the `staging` field.
- Lane N4, no code file names a level, is merged (#3547, `de4d997d`, 08:12 on 2026-12-29; medium review, no finding; the site deployed with it for the engineering page's step name). The four modules are `build_station_sets.py`, `device_map_as_built_reader.py`, `as_built_mast_rows.py` and `as_built_records.py`; the pipeline step is `station-sets`; seven existing test files are renamed by `git mv` with no case changed (listed for the owner: `test_build_station_sets.py`, `test_device_map_as_built_reader.py`, `test_device_map_as_built_reader_rules.py`, `test_device_map_as_built_rows.py`, `test_block_layer_as_built.py`, `test_as_built_wired_heads.py`, `test_as_built_device_names.py`); two data files are `docs/wiring/lcos-lower-plan.json` and `jmri/layouts/hart/parked/lower_panel_lamps.json`. A fix round made the "Written by" notes in `plan_generated.json` and `preferences_generated.json` name the new file, so two input hashes of the drawing fingerprint were edited by hand after every sheet was redrawn equal; panels, tables, desks and drawings do not move. Left as they are: `archive/code/parked/occupancy_lamps_display_only.py` still opens the old lamps path (it needs the new one if unparked); the engineering page may show no description for past `staging-sets` timings; the worktree `agent-af129c4cf24510171` also changes `plan_generated.json` and the fingerprint, so it must rebuild them when it lands.
- Next (08:15 on 2026-12-29): 1. R1-M N7, prose, in three PRs one after another (a `jmri/build/schematic/`; b hartlib, the other code folders and the data notes; c the wiki and docs pages), brief `~/.cache/hart/plan-56e/brief-R1-M-N7-prose.md`: about 1,300 lines, about 100 message texts with existing tests that expect them. Then N5, public names in code: about 1,100 uses of 258 names (`StagingMapError` 108, `STAGING_LEVEL` 57), test function names among them. 2. Small lanes owed: one shared file for the level names (`lcos_head_rules.py`, `write_inventory.py`, hartlib's `wiring.py`); the PanelPro test above. 3. No layout deploy is owed for a look; the next one carries N3's five hartlib files. Open with the owner: whether tonight's test rows stay on #3520's case, move to a new case or both are reverted, and whether `test_snapshot_golden.py` (817 lines, over its limit) is split; whether `schematic-system-draft.md` keeps its tables.xml tie; ADR-046; the closing lane; plugin draft #113; medium review for desk-only look changes; his verdict on the live desks (the coil images, whether one row clears North Yard); the stale `Wiring_Schematic.pptx`.
