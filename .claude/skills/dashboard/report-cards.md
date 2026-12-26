# Report cards

Detail for the `dashboard` skill's "Report cards" section; not a skill. Scores: [`docs/report-cards/scores.json`](../../../docs/report-cards/scores.json); the cards' text and measurements: [`wiki/report-cards.md`](../../../wiki/report-cards.md).

## Scores

Four cards are scored nightly on the Mac from 2026-12-26 by `factory/agent/report_cards_nightly.py`, kept outside git. The portal still shows the old scores (W8b is not built): the status portal's Home and Work pages and the admin pages that show a card read `scores.json`, `breakdowns.json` (each card's last area breakdown), `history-points.csv`, `drops.csv` and the wiki tables as before. No pull request is gated on a card, and `make ready` has no report card step.

- Do not start a rescore or write a point.
- Never edit a value, area or table in `scores.json` by hand.
- Cutoffs and letters live in `factory/status/cards_frozen.py` (`LETTERS`, `CUTOFFS`); the status build copies them into `cards.json`.
- `dashboards` in `scores.json` keeps the claude.ai wave dashboards from before 2026-11-30; the Work page lists them as earlier dashboards. Add none.

## When the owner asks how the cards stand

Answer from the last recorded scores with one line per card: score, date and the link to `wiki/report-cards.md`. Say that these are the old scores, as of their date.
