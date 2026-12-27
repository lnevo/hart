# Report cards only go up (2026-12-09)

Status: done (2026-12-10)

Goal: a report card records each improvement and no drop goes unseen. A drop is fixed, or accepted or rejected with a recorded verdict, so a PR cannot lower a score unnoticed.

The ruling (R59): "If the score improves it should be recorded. If the score drops it should be corrected or the code rejected."

## Rules

- A card of [report cards v2](kpi-v2.md) gets a new point only when it is complete and higher than its last recorded point.
- The daily portal run records improvements itself and ships them with `make ready` and `make land`.
- A PR that lowers any card at 3 decimals is refused by `make ready` and by CI. Only tree measures count, so drift never blocks a PR.
- The advisor (Fable, `.claude/skills/advisor`) is consulted only before a drop is accepted or a change is rejected, or when the cause is unclear. An agent that sees and can fix the cause fixes it.
- Verdicts are rows in `docs/report-cards/drops.csv`.
- A lower point is recorded for an `accept` row in `docs/report-cards/drops.csv` against the card's last point (its reason becomes the label), or for a drop not caused by code that is still unfixed 7 days after it was first seen. A drop on the UX card or in a `ux_` measure counts as caused by code. A row is spent once a newer point is recorded for its card.
- UX is not measured in CI: the gate fills UX from the last kept measures, and the daily run catches a UX drop.

## Retired and kept

- Retired: "rescore at most monthly" (`wiki/report-cards.md`, the dashboard skill's `report-cards.md`) and "the daily run records nothing" (kpi-v2, step 6).
- Kept: the monthly hand check, which changes the rubric and never a score. Slippage becomes the report of accepted drops.
- Standing ruling: R59 in [`rulings.toml`](../../../../wiki/rulings.toml), enforced by `factory/agent/report_cards_gate.py` in `make ready` and CI's `report-cards` job (#2066).

## Lanes

The main session coordinates the lanes.

| Lane | What | Status |
|---|---|---|
| RC-L1 | Recorder and daily ship (`process-engineer`) | merged #2061 |
| RC-L2 | PR gate in `tools/agent/ready.py` and `.github/workflows/check.yml`: one clock for both sides, a pass that reads `drops.csv` | merged #2066 |
| RC-L3 | These docs: this page, R59, `wiki/report-cards.md`, the dashboard skill | merged #2060 |

## Retro

Agent outcomes: 17 lane PRs closed: 17 merged (16 re-landed), 0 closed unmerged; first-time share 0.06; 117 guard blocks (subagent_guard: git-write 22, subagent_guard: interpreter-code 18, subagent_guard: expansion-subcommand 18): 114 real, 3 false (1.5 a day), 0 not sorted, 0 from tests; 13 review findings, 10 confirmed by finding-verifier (share 0.77), 14 lines with no count; 0 turn-limit stops.

What worked:

- The PR gate refused a real drop on #2101 (project 9.474 to 9.472, tested_share). The advisor gave a verdict, an accept row went into `docs/report-cards/drops.csv`, and the measure was then fixed to count a shell script that a Python test names by quoted path (#2102).
- The daily run recorded and landed its own PR (#2109) with no agent. No card has dropped since the gate landed.

What to fix, each a lane, a PR or none:

- #2103: the daily run failed three times on 2026-12-10 with git push exit 128 from the cron's environment; the push now goes through gh's credential helper.
- #2099: the daily run crashed with `KeyError: 'land'` when no lane PRs closed in the 7-day window; the lane_first_time_share measure now reports incomplete instead.
- #2102: a test asserted that `drops.csv` is empty and broke #2100 when the first accept row landed; it now checks each row.
- A failed daily run was seen only by reading the daily run log on the Mac. The cadence retries after 3 hours and records the failure in its stamp file, but neither the portal nor report_cards_cadence shows or alerts on it. The owner does not want an alert for now and fixed the daily run itself (2026-12-10): none
