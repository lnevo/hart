# Report cards

Detail for the `dashboard` skill's "Report cards" section; not a skill. Scores: [`docs/report-cards/scores.json`](../../../docs/report-cards/scores.json); the cards' text, measurements and "how to measure again": [`wiki/report-cards.md`](../../../wiki/report-cards.md).

## Rescore a category

Rescore at most monthly, or when the owner asks (owner, 2026-11-29); not at a wave's end.

1. Measure the way the category's "How to measure again" says in `wiki/report-cards.md`. A review by agents goes to the named reviewer that fits (`repo-auditor`, `site-reviewer`), briefed with the files and the last card's measurements, not with a score to confirm. Read from `origin/main` and say which commit; an agent that cannot fetch reads a checkout that may be behind, so check what it missed.
2. Append one score `{date, value, label}` to the category in `scores.json` (dates in order; the label says what changed: `after wave 6`, `after #1377`). A rescore that lands on a date the category already has adds a point only when it is higher than that date's last score, so improvements show as a curve; a lower or equal one adds no point and goes only into the wiki (owner, 2026-11-28). Replace its `table` with this rescore's areas and measurements; keep the earlier table only in the wiki. A new category gets an `id`, `title`, `scale` (10, or 4 for grade points), `what`, `wiki` and optional `target`, `link`, `notes`.
3. Update the category's section in `wiki/report-cards.md` (score, date, the table, what was held back) in the same PR.
4. Run `python3 tools/agent/report_cards_page.py slippage`. A line starting `SLIP` is a drop: say it to the owner with the reason (a real regression, or a wider or stricter look than last time) and note it in `notes`.
5. Merge the PR. The status portal shows the new score within a minute; there is no page to refresh (ADR-040 amendment of 2026-11-30).

A score is a judgment resting on measurements; never raise or keep one without a measurement taken that day.

## The portal and the earlier dashboards

- The status portal's Home and Work pages read `scores.json` from origin/main at every build and show each score as a letter with + or -, the number beside it (owner, 2026-11-28). The cutoffs live once, in `report_cards_page.py` (`LETTERS`, `CUTOFFS`), and the build copies them into `cards.json`; the wiki page lists them too.
- `dashboards` in `scores.json` keeps the claude.ai wave dashboards from before 2026-11-30; the Work page lists them as earlier dashboards. Add none: projects show on the portal from their events.
- `report_cards_page.py build` and `report-cards.html` built the retired claude.ai master page; `check` and `slippage` are still the tools for a rescore.

## Update or slippage check

When the owner asks how the cards stand, run `slippage`, read the latest table of each category, and answer with one line per category: score, date, change and the reason for any drop, then the link. Name categories not rescored for more than a week; offer a rescore, do not start a costly one unasked.
