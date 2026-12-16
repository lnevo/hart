# Rules trim (2026-12-15)

Status: active (owner's review answered 2026-12-15 17:59; budget is what is left of the owner's $25 review cap, about $19, on the API)
Lead: rules-trim lead, since 2026-12-15 18:05
Goal: Apply the owner's answers from the rules review: one home for each rule an agent follows, no duplicate or out-of-date rulings, decision records, pages or tools, and parked kept apart from pending. Agents today read the same rule in up to five places, and some of those copies disagree.

## Done when

- Every approved merge, drop, archive and promote from the review is merged, each lane reviewed by its risk (`wiki/rulings.toml` with a high review and a Reviewed: line; hooks and CI through process-engineer).
- The rules written in several places have one home each, and the other places link to it or are gone.
- Parked and pending are two states in `wiki/not-pending.md` and the whats-left skill.
- The proposals below are answered by the owner, or handed on as their own work.

## Lanes

| Id | What | State |
|----|------|-------|
| L1 | Rulings merges, drops and promotes | merged #2701 |
| L2 | One home per agent rule | merged #2700; partial, see hand-off |
| L3 | ADRs, wiki and docs; parked vs pending | merged #2702; partial, see hand-off |
| L4 | Tooling merges and drops | merged #2703; 4 items skipped, reasons in the PR |
| L5 | The Yardmaster layout-access rule (R74) and its guards | merged #2704 |
| L6 | Five memory rules into their repo homes | merged #2705 |

## Milestones

- L1, L2, L3, L4, L6: done 2026-12-15.
- L5: done 2026-12-15, 22:48.
- Proposals answered by the owner: not yet checked.

## Held for the owner (not applied)

- One rule for when the computers and when the layout may be touched (today's turnout, operating flag and layout safety rules), with room for agents to act on the layout outside test, build and operating, perhaps with a flag of its own. Safety rulings: owner and advisor.
- Sensor mimic: when the layout is off and that is confirmed, lighting a sensor on the mimic panel is allowed; the sensor status page and its rule to say so.
- Panel placements are the agents' call; the track plan and the general layout are what need the owner.
- The code score rule, agents' own broker, the Cursor decision record and a daily Dependabot run: relook answers to bring back reworded.
- Score floors and score-only goals: saved for a later conversation; not touched.
- One ruling the owner denied is waiting on the owner's question back; not touched.

## Parked

- Password-grant agent holder (sudo, root-owned flag) so an agent cannot forge the Yardmaster flag; parked 2026-12-15 (D1215-334d).

## Hand-off

All six lanes are merged (2026-12-15). API spend: about $7 for L1 to L4 and L6 with reviews, about $11.20 for L5 (owner and desk approved each raise), $5.09 of review prep before the project.

Left for whoever takes this up:
- L2: rule repeats in the site and wiring agent files, the session and desk skill paragraphs, and home paths in skills were not trimmed.
- L3: 26 done project pages and 9 docs not archived (code references them); the AGENTS_GIT merge, the LCOS promote, the ADR 8 pointers and ANYRAIL_LENGTHS not done.
- L1: R63's enforcer (`check_approved.py` and the panel-approval skill) is still stricter than R63's new text.
- The "Held for the owner" list below predates the lanes: the first, second and third items were decided and applied (L1, L5). Re-read the rest before raising any.
- L5's flag is a guard, not a lock; the password grant is parked.

Lead practice from 2026-12-15 21:25: leads run on Sonnet, stay thin, and clear after each landing.
