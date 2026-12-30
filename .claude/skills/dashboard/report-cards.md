# Report cards

Detail for the `dashboard` skill's "Report cards" section; not a skill. Scores: [`docs/report-cards/scores.json`](../../../docs/report-cards/scores.json); the cards' text and measurements: [`wiki/report-cards.md`](../../../wiki/report-cards.md).

## Scores

Five cards are scored nightly on the Mac from 2026-12-26 (Agent experience since 2026-12-28) by `factory/agent/report_cards_nightly.py`, kept outside git in `~/.cache/hart/report-cards/nightly.jsonl` (`HART_REPORT_CARDS_CACHE` names another folder). The portal build (`factory/status/cards_read.py`) puts those lines after the old points of `scores.json` and `breakdowns.json`:

- A card with no nightly result shows its old score and date, marked "old". A nightly score more than two days old is marked "late". Lean factory shows counts with no letter, and Agent experience says "no score yet" and shows its numbers until its first scored night.
- A change is worked out only between points of one line: a nightly point's `label`, an old point's `method`.
- A missing file or a line that cannot be read is a build warning; the portal still builds.

No pull request is gated on a card, and `make ready` has no report card step.

- Do not start a rescore or write a point.
- Never edit a value, area or table in `scores.json` by hand.
- Cutoffs and letters live in `factory/status/cards_read.py` (`LETTERS`, `CUTOFFS`); the status build copies them into `cards.json`.
- `dashboards` in `scores.json` keeps the claude.ai wave dashboards from before 2026-11-30; the Work page lists them as earlier dashboards. Add none.

## When the owner asks how the cards stand

Answer with one line per card from the portal's numbers: score, date ("old" or "late" when marked) and the link to `wiki/report-cards.md`.
