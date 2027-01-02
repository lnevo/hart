# ADR-046 — AnyRail plan 5.6I is the schematic source

- **Status:** Accepted (owner, 2026-12-29), amended 2026-12-30 (5.6J, then 5.6K) and 2026-12-31 (5.6L, then 5.6M is the source)
- **Date:** 2026-12-28
- **Deciders:** lnevo
- **Supersedes:** [ADR-026](../../archive/history/wiki/decisions/ADR-026-anyrail-5-3c-master-plan.md) (AnyRail plan 5.3c is the master plan)
- **Builds on:** [ADR-030](ADR-030-level-is-a-column.md) (the level is a column), [ADR-033](ADR-033-generated-then-owner.md) (generated values, then the owner's, then frozen wiring)
- **Project:** [plan 5.6I](../../archive/history/wiki/projects/plan-56e.md)

## Plan file

`HART-56I-Track.any`, kept outside the repo, frozen by the owner on 2026-12-28. Its sha256 starts `6384ae7fd1c2f0ff`, and it has 329 parts in one piece. The file from before the Legacy pieces were removed is kept beside it as `HART-56I-Track-withLegacy.any`.

The work was started on 5.6E, and the track is the same: the plugin's plan reader, run before the Legacy pieces were removed, found all 373 track parts, 386 connections, 36 open ends and three connected pieces equal. Scenery was not compared. The desktop AnyRail check of the full revision that the plan's notes ask for is the owner's and is not done.

## Context

ADR-026 makes plan 5.3c the source of the schematic, the Layout Editor panels and the CATS desks. Plan 5.6E draws the same track on the lower level (all 23 switches within 0.04 cm, and all 349 track ends). Its low and high lines are new, with 22 live turnouts numbered 01 to 24. Numbers 17 and 23 are unused, and 15 is a three-way. Two loose hidden "Legacy" pieces are left out by layer. The frozen 5.6I has the same track as 5.6E. The Legacy pieces were removed from the 5.6I file on 2026-12-28, so it needs no `loose` declaration and no `--leave-out`.

The build still has a path of its own for staging, with checks that compare its output to a locked reference. ADR-030 and ADR-033 already say no level is special.

## Decision

Owner decisions of 2026-12-27 unless dated.

- **Source.** AnyRail plan 5.6I is the schematic source (the owner named 5.6E on 2026-12-27 and froze 5.6I on 2026-12-28). The build reads the AnyRail `.any` file only, with no XML export.
- **Names**. The -15 in level is the "lower level". On the main level the 0 in deck is the "low line" and the +4 1/4 in deck is the "high line". "Off-island staging" keeps the word. Operations Pro and STS "staging" is a different thing and stays.
- **One build path**. The staging-only build path and its locked-reference checks go. The lower level builds like any other level.
- **Frozen wiring**. What is installed and wired on the lower level is frozen. Its turnouts, buttons, turnout feedback and block detectors keep their addresses and names. Only head 6LB is wired today, so signal wiring is open work. Lower level masts should not need to change, which the owner called "not a hard rule".
- **Order** (2026-12-28). Work that does not depend on the new plan's file name goes ahead before this ADR is accepted.

## Done when

- This ADR is accepted and supersedes ADR-026.
- The schematic sheet, the Layout Editor panels and the CATS desks are rebuilt from the `.any` file and approved by the owner.
- The lower level's installed devices are unchanged and built through the general path with a frozen list.
- Panels, desks and sheets say "Lower Level".
- The hosts and the site are deployed.

The plywood cut sheets and the site's `/benchwork/` pages are separate work.

## Consequences

- ADR-026 keeps its text; its status says it is superseded by this ADR.
- The approved fingerprints (`check_approved.py`) stop a changed panel or desk until the owner approves it.
- The raw `.any` file stays outside the repo.

## Amendment 2026-12-30: plan 5.6J

AnyRail plan 5.6J replaces 5.6I as the schematic source (owner, 2026-12-30). It is the repaired AnyRail file with the same track: all 329 parts are in the same place, and only AnyRail's part numbers and their order changed. The file is `HART-56J-Track-noLegacy.any`, kept outside the repo; its sha256 starts `1889995dfa367cd4`. The rest of this ADR holds for 5.6J.

## Amendment 2026-12-30: plan 5.6K

AnyRail plan 5.6K replaces 5.6J as the schematic source (owner, 2026-12-30). 327 of its 329 parts are the same as in 5.6J. The other two are the last pieces of West Yard's W-1 and W-2, which now end at the wall (room Y 302.5 in), about 5 in shorter each. The plan also holds the plywood and foam cuts and the lower level benchwork on layers of their own, which the schematic does not read. The file is `HART-56K-Track-noLegacy.any`, kept outside the repo.

## Amendment 2026-12-31: plan 5.6L

AnyRail plan 5.6L replaces 5.6K as the schematic source (owner, 2026-12-31). The track is the same: all 329 parts are in the same place. Only the benchwork changed (B1, a flat W2, the S2 edge and the helix structure), which the schematic does not read. The file is `HART-56L-Track-noLegacy.any`, kept outside the repo; its sha256 starts `3e8ee417522a0801`. The file beside it, `HART-56L-Track-noLegacy-Helix.any`, adds the helix construction and is not the one the build reads.

## Amendment 2026-12-31: plan 5.6M

AnyRail plan 5.6M replaces 5.6L as the schematic source (owner, 2026-12-31). All 329 parts keep their ends and joins. One lower level flex piece beside the engine house (part 296) has its 0.042 in double-back smoothed, which makes it 0.09 in shorter. The benchwork changes (the 10 in northwest corner on N1 and L2, the helix edge at 32.136 in) are on layers the schematic does not read. The file is `HART-56M-Track-noLegacy.any`, kept outside the repo; its sha256 starts `0b3e605df9254df1`.
