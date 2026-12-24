# Report cards

Detail for the `dashboard` skill's "Report cards" section; not a skill. Scores: [`docs/report-cards/scores.json`](../../../docs/report-cards/scores.json); the cards' text and measurements: [`wiki/report-cards.md`](../../../wiki/report-cards.md).

## Report cards are not scored (D1224-86e7)

The owner scrapped scoring for now (2026-12-24): no card is scored, no pull request is gated on one, no daily run or rescore workflow runs, and `make ready` has no report card step. The pages keep the last recorded scores: `scores.json`, `history-points.csv`, `drops.csv` and the wiki tables stay where they are, and the status portal's Home and Work pages and the admin pages that show a card read them as before. One `git revert` of the PR that made this change brings scoring back.

- Do not run the `report_cards_v2.py` commands that record a point (`record`, `daily`), and do not start a rescore. The `report-card-points` check still runs: it fails when a point in `scores.json` is edited by hand (R64).
- Never edit a value, area or table in `scores.json` by hand.
- Cutoffs and letters live in `report_cards_page.py` (`LETTERS`, `CUTOFFS`); the status build copies them into `cards.json`.
- `dashboards` in `scores.json` keeps the claude.ai wave dashboards from before 2026-11-30; the Work page lists them as earlier dashboards. Add none.

## When the owner asks how the cards stand

Answer from the last recorded scores with one line per card: score, date and the link to `wiki/report-cards.md`. Say that scoring is off and the numbers are as of their date.
