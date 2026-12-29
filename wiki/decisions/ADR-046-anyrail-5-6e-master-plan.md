# ADR-046 — AnyRail plan 5.6I is the schematic source

- **Status:** Accepted (owner, 2026-12-29)
- **Date:** 2026-12-28
- **Deciders:** lnevo
- **Supersedes:** [ADR-026](../../archive/history/wiki/decisions/ADR-026-anyrail-5-3c-master-plan.md) (AnyRail plan 5.3c is the master plan)
- **Builds on:** [ADR-030](ADR-030-level-is-a-column.md) (the level is a column), [ADR-033](ADR-033-generated-then-owner.md) (generated values, then the owner's, then frozen wiring)
- **Project:** [plan 5.6I](../projects/plan-56e.md)

## Plan file

`HART-56I-Track.any`, kept outside the repo, frozen by the owner on 2026-12-28 (D1228-959b). The work so far was done on 5.6E, and the track is the same ([comparison](../projects/plan-56e.md#the-plan)).

## Context

ADR-026 makes plan 5.3c the source of the schematic, the Layout Editor panels and the CATS desks. Plan 5.6E draws the same track on the lower level (all 23 switches within 0.04 cm, and all 349 track ends). Its low and high lines are new, with 22 live turnouts numbered 01 to 24. Numbers 17 and 23 are unused, and 15 is a three-way. Two loose hidden "Legacy" pieces are left out by layer. The frozen 5.6I has the same track as 5.6E. The Legacy pieces were removed from the 5.6I file on 2026-12-28, so it needs no `loose` declaration and no `--leave-out`.

The build still has a path of its own for staging, with checks that compare its output to a locked reference. ADR-030 and ADR-033 already say no level is special.

## Decision

Owner decisions of 2026-12-27 unless dated.

- **Source.** AnyRail plan 5.6I is the schematic source (D1227-4791 named 5.6E; D1228-959b, 2026-12-28, freezes 5.6I). The build reads the AnyRail `.any` file only, with no XML export.
- **Names** (D1227-17d6). The -15 in level is the "lower level". On the main level the 0 in deck is the "low line" and the +4 1/4 in deck is the "high line". "Off-island staging" keeps the word. Operations Pro and STS "staging" is a different thing and stays.
- **One build path** (D1227-b27b). The staging-only build path and its locked-reference checks go. The lower level builds like any other level.
- **Frozen wiring** (D1227-3311). What is installed and wired on the lower level is frozen. Its turnouts, buttons, turnout feedback and block detectors keep their addresses and names. Only head 6LB is wired today, so signal wiring is open work. Lower level masts should not need to change, which the owner called "not a hard rule".
- **Order** (D1228-4025, 2026-12-28). Work that does not depend on the new plan's file name goes ahead before this ADR is accepted.

## Done when (D1227-8be8)

- This ADR is accepted and supersedes ADR-026.
- The schematic sheet, the Layout Editor panels and the CATS desks are rebuilt from the `.any` file and approved by the owner.
- The lower level's installed devices are unchanged and built through the general path with a frozen list.
- Panels, desks and sheets say "Lower Level".
- The hosts and the site are deployed.

The plywood cut sheets and the site's `/cuts/` pages are separate work (D1227-f21e).

## Consequences

- ADR-026 keeps its text; its status says it is superseded by this ADR.
- The approved fingerprints (`check_approved.py`) stop a changed panel or desk until the owner approves it.
- The raw `.any` file stays outside the repo.
