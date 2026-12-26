# Report cards

Four cards have a score: the project as a whole, the code, the data and the website's UX. The Lean factory counts have no score. Scripts do all the scoring, and no pull request is gated on a card.

The status portal (www.hartrailroad.com/status/work/) and the admin pages show the old points, then the nightly results ([`dashboard`](../.claude/skills/dashboard/SKILL.md) skill).

| Card | Label now | In the nightly run |
|---|---|---|
| Project overall | `v3` | yes |
| Code quality | `v2` | yes |
| Data | `v2-repo` | yes |
| Website UX | `v2` | not yet; the portal shows its older score |
| Lean factory (counts) | `counts` | yes |

## The nightly run

- The Mac runs `factory/agent/report_cards_nightly.py` at 04:37, one card at a time, from a crontab line ([rerail](projects/rerail.md)).
- It scores `origin/main` in a temporary clone. The GitHub counts and the housekeeping state are read live.
- One line per date goes to `~/.cache/hart/report-cards/nightly.jsonl`, outside git. The same crontab line then copies the file to a folder in the Mac's Documents, as a second copy.
- A second run on one date replaces the cards it ran and keeps the others.
- One card by hand: `hart-python factory/agent/report_cards_nightly.py --only <card>`, with `project`, `lean`, `data`, `code` or `ux`.
- The tables and weights are in `factory/agent/report_cards_rubric.toml`. Each score keeps the commit and the rubric's hash.

## Scores and letters

- Scores are on a 10-point scale. An area is the mean of its measures, and a card is the mean of its areas.
- A card with a measure that could not be read gets no score that night.
- Every score shows as a letter with + or -, the number beside it (owner, 2026-11-28).
- Cutoffs: A+ 9.6, A 9.3, A- 9.0, B+ 8.7, B 8.3, B- 8.0, C+ 7.7, C 7.3, C- 7.0, D+ 6.7, D 6.3, D- 6.0, F below. The portal takes them from `factory/status/cards_read.py`.
- A label names one comparable line of points. A change is worked out only inside one line. An old point's line is its scoring method.
- The portal marks a score "old" when the card has no nightly score, and "late" when the nightly score is more than two days old.

## Project overall

| Area | Measures |
|---|---|
| Workflow | CI fail share of pull request runs, median minutes of a green run, reverts per 100 merges (last 7 days) |
| CI feedback, pull request runs only | Median minutes of a green pull request run |
| Privacy and security | Open Dependabot, secret scanning and CodeQL alerts; unpinned actions; the public text and private host checks |
| Housekeeping | Worktree and progress leftovers, stale rows, passed ETAs, owner questions over an hour old and never shown |

## Code quality

- One area: the line-weighted grade point of the `.py`, `.js` and `.sh` files, times 2.5.
- Each file starts at 4 and loses points for size. A Python file also loses them for habits, no test, long or untyped functions and some lint findings.
- Tests, archived and third-party code, and the parked scripts the rubric lists are not graded.
- `v2` is also the method of the old points, so the change runs on from them.

## Data

| Area | Measures |
|---|---|
| 1 Catalogue | Share of the catalogue's masters that exist |
| 2 Sidecars and schemas | CSV masters with a column file, JSON masters checked, column files that pass |
| 3 Stable keys | Kinds with a key, retired key problems |
| 5 No spreadsheet as an input | Scripts that read a spreadsheet |

The run reads the repo only. Live drift is not measured, so `v2-repo` started a new line.

## Website UX

The nightly script can score UX, but the crontab line does not run it yet. The card keeps its older score, A+ 9.714 of 2026-12-22, marked old.

- Ten areas by script, rubric `ux-6`: navigation, layout, mobile, accessibility, clarity, consistency, weight, links, facts sourced and value to readers.
- When UX joins the nightly run it needs a label of its own, since its older points were scored with other rules.

How to measure again:
- `make ux-measure` (`www/scripts/ux_measure.py`) scores the pages of the three slices below on the live site. Facts come from `factory/data/site_facts.csv` and `site_sources.csv`.
  - Slice 1, navigation and hubs (14 pages): `/`, about, history, operators, behind, ai, build, crew, layout, photos, articles, roster, helix, sitemap.
  - Slice 2, railroad content (21 pages): plants, railroads, helix, history, layout, photos, roster, articles, build, build/roadbed, build/track-plan, and the library pages chartiers-valley-railroads, kirwan-heights-industrial-district, neville-island-coke-cement-chemical-history, pittsburgh-ohio-valley-railway, pohc-line-industries, coke-making-in-beehive-ovens, pcc-pig-iron-1951, coraopolis-record-opinion, voices-of-the-pov, repository-guide.
  - Slice 3, crew and behind the scenes (34 pages): every page under /crew/ (the hub, ck1, colors, d749, dispatcher, industries, nvl, scale, tt23, yardmaster, maps/ and its barn, east-end, shenango, south-yard and west-yard pages, maps/archive/ and the same five under it), /behind/ (the hub, agents, bridge, jmri-additions, layout-docs, panel-evolution, signals, tables-file, wiring) and /operators/ (the hub, cards, glossary).
  - Added on 2026-12-07 so every sitemap page is in a slice (the 35 the first pass left out). Slice 2 also takes the other library pages (car-cards-article, how-it-was-built-article, lcos-differences, lcos-sheets, operations-pro-article, opspro-showcase-guide, pipeline-map, schematic-maps-article, stl-studio-article, sts-operations-article) and /docs/ with the publication standards. Slice 3 also takes the ten /ai/ pages (clinic, construction, control, electronics, locomotives, mmr, operations, research, speed-runs, workshop), /ap/ (hub, log, opsig), /briefing/, the four build/files cut sheets, /exam/ (hub, run, answers) and /play/ (hub, answers).

## Lean factory

Plain counts with no score and no letter:

- Factory lines, railroad lines, and factory lines per railroad line.
- Factory test lines, and test lines per factory code line.
- CI minutes, median hours from a pull request to its merge, and the share of merges that changed only factory files (last 7 days).

## Agent experience

Retired: it keeps its last score, A 9.556 of 2026-12-24, marked old. Its Housekeeping and CI feedback areas are now on the project card.

## Taken out, and history

- On 2026-12-26 the owner took out Shipping and merging, Subagents and Reusable seams (D1226-bd60). They do not come back.
- The old points stay in [`docs/report-cards/`](../docs/report-cards/scores.json). Never edit a value there by hand.
- This page as it was until 2026-12-26, with the measurements behind the old points: [archive](../archive/history/wiki/report-cards.md).
