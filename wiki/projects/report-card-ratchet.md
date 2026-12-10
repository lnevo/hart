# Report cards only go up (2026-12-09)

Status: in progress (all three lanes merged; waits on the first unattended daily run to record and land its own PR)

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
- Standing ruling: R59 in [`rulings.toml`](../rulings.toml), enforced by `tools/agent/report_cards_gate.py` in `make ready` and CI's `report-cards` job (#2066).

## Lanes

The main session coordinates the lanes.

| Lane | What | Status |
|---|---|---|
| RC-L1 | Recorder and daily ship (`process-engineer`) | merged #2061 |
| RC-L2 | PR gate in `tools/agent/ready.py` and `.github/workflows/check.yml`: one clock for both sides, a pass that reads `drops.csv` | merged #2066 |
| RC-L3 | These docs: this page, R59, `wiki/report-cards.md`, the dashboard skill | merged #2060 |
