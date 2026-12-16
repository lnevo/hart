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

| Id | What | Agent | State |
|----|------|-------|-------|
| L1 | Rulings: approved merges and drops; promotes become rows with an enforcer or "none" | process-engineer | planned, ETA 20:00 |
| L2 | Agent rules: one home per rule (the several-places sets); check what Cursor reads by itself and mirror only what it needs | process-engineer | planned, ETA 20:30 |
| L3 | ADRs, wiki and docs: approved merges and archives; archive the done project pages; parked vs pending | docs-keeper | planned, ETA 20:30 |
| L4 | Tooling: the approved merges and drops of make targets, hooks, agents and CI | process-engineer | planned, ETA 21:00 |
| M | Memory notes | the desk | done by the desk, not this project |

Each lane gets its answer list from the review (`~/.cache/hart/api-jobs/rules-trim/`, private) and runs on the API, one launch at a time.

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

Lead started 2026-12-15 18:05. Next: land this page, then launch L1 to L4 one at a time.
