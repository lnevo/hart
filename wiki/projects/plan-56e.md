# Plan 5.6E (2026-12-27)

Status: active (2026-12-28)
Lead: Track plan lead, since 2026-12-27 23:40
Goal: Make AnyRail plan 5.6E the source of the schematic, the Layout Editor panels and the CATS desks in place of plan 5.3c. Build the lower level like any other level and keep its installed wiring unchanged.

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
| D1228-4025 | 2026-12-28: the ADR is required. Work that does not depend on the new file name being locked into the ADR goes ahead now. The final `.any` file is pending, and the track will not change. |

## The plan

- 5.6E's lower level is the same track as 5.3c (all 23 switches within 0.04 cm, and all 349 track ends).
- The low and high lines are new, with 22 live turnouts numbered 01 to 24. Numbers 17 and 23 are unused, and 15 is a three-way.
- Two loose hidden "Legacy" pieces are left out by layer.
- The owner approved the look of a draft 5.6E sheet on 2026-12-28 ("that looks great"). The draft was built outside the repo and is not a panel approval.

## Lanes

| Lane | What | State | PR |
|------|------|-------|----|
| L0 | This page and ADR-046 (Proposed) | In review | |
| P | Read-only plan of the lower level unification | Not started (running, no PR) | |
| S1 | Guard and bean fixture | Not started | |
| S2 | Read-back numbers into data | Not started | |
| S3 | Rename the shared code | Not started | |
| S4 | Switch rows through the general freeze | Not started | |
| S5 | Block and occupancy rows through the general path | Not started | |
| R1 onward | Rebuild from the 5.6E `.any`: sheet, Layout Editor panels, CATS desks, names on panels | Not started (waits for the frozen file) | |
| Debt | Move the `.any` reader into the schematic-maps plugin (model-railroad-skills#94 item 15) and add a plugin setting for a switch's row (model-railroad-skills#97) | Not started | |

S1 to S5 are the lead's proposed order. Lane P confirms the order and the split.

## What the rebuild has to change

These are later lane work, found in the repo on 2026-12-28.

- The schematic recipe ([`schematic-system-draft.md`](../../docs/ops/schematic-system-draft.md)) reads AnyRail's XML export and picks each graph with a `Staging` section filter.
- `jmri/build/anyrail/levels_svg.py` and `jmri/build/schematic/plan_lengths.py` default to the 5.3c file name. `levels_svg.py` also reads the version from a `Version <number>` file name and expects exactly three switch heights with main at 0.
- ADR-026 names plan 5.3c as the master.

## Hand-off

- Decided: the source, the names, one build path, the frozen lower level wiring and the definition of done. The table above has each.
- Waits on the owner: freezing the plan file, which sets ADR-046's open item. Approving the panels and desks when they are rebuilt.
- Next: lane P's plan, then S1. None of P or S1 to S5 needs the new file.
