# Report cards only go up (2026-12-09)

Status: in progress (RC-L1 in progress, RC-L2 to do after RC-L1, RC-L3 this page)

Goal: a report card records each improvement and no drop goes unseen. A drop is fixed, or accepted or rejected with a recorded verdict, so a PR cannot lower a score unnoticed.

The ruling (R59): "If the score improves it should be recorded. If the score drops it should be corrected or the code rejected."

## Rules

- A card of [report cards v2](kpi-v2.md) gets a new point only when it is complete and higher than its last recorded point.
- The daily portal run records improvements itself and ships them with `make ready` and `make land`.
- A PR that lowers any card at 3 decimals is refused by `make ready` and by CI. Only tree measures count, so drift never blocks a PR.
- The advisor (Fable, `.claude/skills/advisor`) is consulted only before a drop is accepted or a change is rejected, or when the cause is unclear. An agent that sees and can fix the cause fixes it.
- Verdicts are rows in `docs/report-cards/drops.csv`.
- A drop not caused by code and still unfixed after 7 days is recorded with its reason.

## Retired and kept

- Retired: "rescore at most monthly" (`wiki/report-cards.md`, the dashboard skill's `report-cards.md`) and "the daily run records nothing" (kpi-v2, step 6).
- Kept: the monthly hand check, which changes the rubric and never a score. Slippage becomes the report of accepted drops.
- Standing ruling: R59 in [`rulings.toml`](../rulings.toml), enforcer pending until RC-L2.

## Lanes

The main session coordinates the lanes.

| Lane | What | Status |
|---|---|---|
| RC-L1 | Recorder and daily ship (`process-engineer`) | in progress |
| RC-L2 | PR gate in `tools/agent/ready.py` and `.github/workflows/check.yml`: one clock for both sides, a pass that reads `drops.csv` | to do, after RC-L1 |
| RC-L3 | These docs: this page, R59, `wiki/report-cards.md`, the dashboard skill | this PR |
