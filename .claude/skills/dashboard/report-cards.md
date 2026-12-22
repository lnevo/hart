# Report cards

Detail for the `dashboard` skill's "Report cards" section; not a skill. Scores: [`docs/report-cards/scores.json`](../../../docs/report-cards/scores.json); the cards' text, measurements and "how to measure again": [`wiki/report-cards.md`](../../../wiki/report-cards.md).

## Rescore a category

A card gets a point when it is complete and its value differs from its last one, higher or lower: the card is what was measured, nothing added (R62, owner D1221-e3ce). The daily run records it and ships it with make ready and make land. A PR may not take a card or area a letter below its base; a fall is fixed, or accepted or rejected with the advisor, and verdicts are rows in `drops.csv` beside `scores.json` (R59; wiki/projects/report-card-ratchet.md). The five cards are Project overall (id `project`), Code, Data, Website UX and Agent experience (id `ax`; owner D1213-7668 split the one-day Process card of D1213-4854); the UX rubric stays at ux-6.

1. Run `python3 factory/agent/report_cards_v2.py record --label "after <what changed>"` from an up-to-date worktree of `origin/main`, with the operating flag clear (the data card's drift is read live; while operating, data comes out incomplete and gets no point). It scores every card by script from `factory/agent/report_cards_v2.toml` (wiki/projects/kpi-v2.md), with no agent. It appends one point per complete card to `scores.json` (`method` v2, with its `provenance`), keeps the measures under `docs/report-cards/measures/` and the rubric under `docs/report-cards/rubrics/`, and adds no point equal to the last one. When it adds a point it rebuilds each card's area table in `scores.json` (the last three v2 days, and what each area measured); `report_cards_v2.py tables` rebuilds them alone. The UX card's eight measured areas, Facts sourced and Value to readers all come from the last `make ux-measure` under rubric ux-6 (`factory/agent/ux_rubric_6.toml`), which scores the two content areas from the facts register (`factory/data/site_facts.csv`, `factory/data/site_sources.csv`) with no agent.
Between rescores, the portal's cron runs `report_cards_v2.py daily` once a day and the Work page shows that measure as each card's headline, with its change from the last recorded score; the run records what it measured. A rescore the owner asks for, `report_cards_v2.py record --card <id> --label "<why>"` on main, records the same way and updates that card's headline (R62; partial runs and commits off main do not count). A point a letter below the last is printed and shown by `make orient` until the next run; the lead files it as a lane. A tree-only run is in the nightly CI job's summary. When `make orient` says the monthly hand check is due, run `report_cards_v2.py handcheck`, grade the 10 files by hand, look at a few UX pages on a phone, and add a row to `docs/report-cards/hand-checks.csv`; a disagreement is a rubric change, never a score change.

No agent judgement is a metric (R65, owner D1214-b7ea): every point comes from `report_cards_v2.py record` (or `rescale` after a rubric change). The `rescore` workflow runs measures and copies what the scripts print; an agent's findings go in the wiki text or the card's notes, never into a value, an area or a table. An area with no scripted measure is not measured, and its card gets no point.
A hand adjustment, for a new rubric or to cancel a wrong finding, is a one-off the owner decides: `python3 factory/agent/report_cards_v2.py adjust --card <id> --to <value> (or --by <change>) --reason "<why>"`. It appends a point with `method` adjust, its reason, the v2 point it adjusts and that point's rubric. Record, rescale and the PR gate compare with the last scripted point, so no later run reads it. The code card takes no adjustment (R65).

2. `python3 factory/agent/report_cards_page.py check` (the `report-card-points` check runs the same `verify`) scores every v2 point again from its kept measures and rubric and fails on any difference, and on a point that is neither v2, a recorded adjustment nor one of the v1 points pinned as history on 2026-12-14 (`report_cards_adjust.HISTORY`): never edit a value by hand.
3. Update the category's section in `wiki/report-cards.md` (score, date, what moved) in the same PR.
4. Run `python3 factory/agent/report_cards_page.py slippage`. A line starting `SLIP` is a drop: say it to the owner with the area that fell.
5. Merge the PR. The status portal shows the new score within a minute; there is no page to refresh (ADR-040 amendment of 2026-11-30).

Points without `method: v2` (everything before the switch on 2026-12-08) are v1, a reviewer's judgment on measurements; they stay as scored, with no rebaseline (R65 lets them pass as history). The code card takes the automatic grader's grade point as measured, times 2.5 for the 10-point scale, with nothing else added or taken off (R65).

## The portal and the earlier dashboards

- The status portal's Home and Work pages read `scores.json` from origin/main at every build and show each score as a letter with + or -, the number beside it (owner, 2026-11-28). The cutoffs live once, in `report_cards_page.py` (`LETTERS`, `CUTOFFS`), and the build copies them into `cards.json`; the wiki page lists them too.
- `dashboards` in `scores.json` keeps the claude.ai wave dashboards from before 2026-11-30; the Work page lists them as earlier dashboards. Add none: projects show on the portal from their events.

## Update or slippage check

When the owner asks how the cards stand, run `slippage`, read the latest table of each category, and answer with one line per category: score, date, change and the reason for any drop, then the link. Name categories not rescored for more than a month; offer a rescore, do not start a costly one unasked.

## Monthly review on the rescore day

Once a month, on the rescore day (owner D1213-6e87), review [`wiki/lessons.md`](../../../wiki/lessons.md) with `python3 factory/agent/friction.py --since <last review> --json`: at most 3 fixes, each a lane or a PR; every other lesson is dropped or marked watching. A retro is asked only on a missed definition of done, an incident or an owner ask (D1213-8412).
