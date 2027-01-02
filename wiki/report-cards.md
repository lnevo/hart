# Report cards

Five cards: the project as a whole, the code, the data, the website's UX and Agent experience. All five have a score. The Lean factory counts have none. Scripts do all the scoring, and no pull request is gated on a card.

The Superintendent page (www.hartrailroad.com/admin/super/) and Headquarters show the old points, then the nightly results ([`dashboard`](../.claude/skills/dashboard/SKILL.md) skill).

| Card | Label now | In the nightly run |
|---|---|---|
| Project overall | `v6` | yes |
| Code quality | `v3` | yes |
| Data | `v2-repo` | yes |
| Website UX | `v3-visitor` | yes, from 2027-01-02 |
| Agent experience | `v5` | yes, scored since 2026-12-28 |
| Lean factory (counts) | `counts-v2` | yes |

## The nightly run

- The Mac runs `factory/agent/report_cards_nightly.py` at 04:37, one card at a time, from a crontab line. The line itself is only in the Mac's crontab.
- It scores `origin/main` in a temporary clone. The GitHub counts and the housekeeping state are read live.
- One line per date goes to `~/.cache/hart/report-cards/nightly.jsonl`, outside git. The same crontab line then copies the file to a folder in the Mac's Documents, as a second copy.
- A second run on one date replaces the cards it ran and keeps the others.
- One card by hand: `hart-python factory/agent/report_cards_nightly.py --only <card>`, with `project`, `lean`, `data`, `code`, `ux` or `ax`.
- The tables and weights are in `factory/agent/report_cards_rubric.toml`. Each score keeps the commit and the rubric's hash.

## Scores and letters

- Scores are on a 10-point scale. An area is the mean of its measures, and a card is the mean of its areas.
- A card with a measure that could not be read gets no score that night.
- Every score shows as a letter with + or -, the number beside it (owner, 2026-11-28).
- Cutoffs: A+ 9.6, A 9.3, A- 9.0, B+ 8.7, B 8.3, B- 8.0, C+ 7.7, C 7.3, C- 7.0, D+ 6.7, D 6.3, D- 6.0, F below. The portal takes them from `factory/status/cards_read.py`.
- Every card that counts over time counts the last 24 hours (owner, 2026-12-29); before that it was 7 days.
- A label names one comparable line of points. A change is worked out only inside one line. An old point's line is its scoring method.
- The portal marks a score "old" when the card has no nightly score, and "late" when the nightly score is more than two days old.

## Project overall

| Area | Measures |
|---|---|
| Workflow | CI fail share of pull request runs, median minutes of a green run, reverts per 100 merges (last 24 hours) |
| CI feedback, pull request runs only | Median minutes of a green pull request run |
| Privacy and security | Open Dependabot, secret scanning and CodeQL alerts; unpinned actions; the public text and private host checks |
| Housekeeping | Worktree leftovers, lost jobs, running jobs past their due time, owner questions over an hour old and never shown |

## Code quality

- One area: the line-weighted grade point of the `.py`, `.js` and `.sh` files, times 2.5.
- Each file starts at 4 and loses points for size. A Python file also loses them for habits, long or untyped functions and some lint findings.
- Tests, archived and third-party code, and the parked scripts the rubric lists are not graded.
- A file with no test loses nothing for that (owner, 2026-12-30). `v2`, the method of the old points, took 0.1 off, so `v3` starts a new line.

## Data

| Area | Measures |
|---|---|
| 1 Catalogue | Share of the catalogue's masters that exist |
| 2 Sidecars and schemas | CSV masters with a column file, JSON masters checked, column files that pass |
| 3 Stable keys | Kinds with a key, retired key problems |
| 5 No spreadsheet as an input | Scripts that read a spreadsheet |

The run reads the repo only. Live drift is not measured, so `v2-repo` started a new line.

## Website UX

The nightly run scores UX from 2026-12-27. Until its first nightly score the card keeps its older one, A+ 9.714 of 2026-12-22, marked old.

- Ten areas by script, rubric `ux-6` (`factory/agent/ux_rubric.toml`): navigation, layout, mobile, accessibility, clarity, consistency, weight, links, facts sourced and value to readers.
- From 2027-01-02 a first-time visitor test takes the place of two areas, clarity and value to readers (owner, 2027-01-01). It starts the line `v3-visitor`.
  - `www/scripts/ux_visitor.py` opens the live site in Chrome. A small model that knows nothing of the site is the visitor, and a second model marks it. The errands, expected answers, pages and models are in `factory/agent/ux_visitor.toml`.
  - Finding things: the visitor starts on the home page with an errand, such as "find out how big this layout is", and follows links until it has an answer. The answer must quote a page it read, so a guess from memory earns nothing.
  - Understanding: the visitor says what each link on the hub pages leads to, and what each of 24 pages is about from its first screen. Both are marked against the page itself.
  - Each night's answers and marks are kept in `~/.cache/hart/ux-visitor/`.
- The two old areas are still measured and recorded every night. When the visitor test fails, the card is scored on them, on the older line `v2-nightly`.

How to measure again:
- `make ux-measure` (`www/scripts/ux_measure.py`) scores the pages of the three slices below on the live site. Facts come from `factory/data/site_facts.csv` and `site_sources.csv`.
  - Slice 1, navigation and hubs (14 pages): `/`, about, history, operators, behind, ai, build, crew, layout, photos, articles, roster, helix, sitemap.
  - Slice 2, railroad content (21 pages): plants, railroads, helix, history, layout, photos, roster, articles, build, build/roadbed, build/track-plan, and the library pages chartiers-valley-railroads, kirwan-heights-industrial-district, neville-island-coke-cement-chemical-history, pittsburgh-ohio-valley-railway, pohc-line-industries, coke-making-in-beehive-ovens, pcc-pig-iron-1951, coraopolis-record-opinion, voices-of-the-pov, repository-guide.
  - Slice 3, crew and behind the scenes (34 pages): every page under /crew/ (the hub, ck1, colors, d749, dispatcher, industries, nvl, scale, tt23, yardmaster, maps/ and its barn, east-end, shenango, south-yard and west-yard pages, maps/archive/ and the same five under it), /behind/ (the hub, agents, bridge, jmri-additions, layout-docs, panel-evolution, signals, tables-file, wiring) and /operators/ (the hub, cards, glossary).
  - Added on 2026-12-07 so every sitemap page is in a slice (the 35 the first pass left out). Slice 2 also takes the other library pages (car-cards-article, how-it-was-built-article, lcos-differences, lcos-sheets, operations-pro-article, opspro-showcase-guide, schematic-maps-article, stl-studio-article, sts-operations-article) and /docs/ with the publication standards. Slice 3 also takes the ten /ai/ pages (clinic, construction, control, electronics, locomotives, mmr, operations, research, speed-runs, workshop), /ap/ (hub, log, opsig), /briefing/, the four build/files cut sheets, /exam/ (hub, run, answers) and /play/ (hub, answers).

## Lean factory

Plain counts with no score and no letter:

- Factory lines, railroad lines, and factory lines per railroad line.
- Factory test lines, and test lines per factory code line.
- CI minutes, median hours from a pull request to its merge, and the share of merges that changed only factory files (last 24 hours).

## Agent experience

Back from 2026-12-27 (owner) to show how well agents are managed and how easy their work is. For this card only the owner allowed again the Subagents and Shipping and merging areas and Session start. Housekeeping and CI feedback stay on the project card.

- `factory/agent/report_cards_ax.py` reads this Mac's own logs of the last 24 hours, so it covers Mac sessions only. Only numbers, model names, skill names and guard rule ids leave the Mac.
- Scored without a first week of numbers only, on targets that need no owner approval (owner, 2026-12-28). The pages say "no score yet" until the first scored night. The last old score, A 9.556 of 2026-12-24, stays only as an old point in the history; label `v3` starts a new line.
- Opening a web page with the built-in `web-fetch` helper loses nothing (owner, 2027-01-01): agents have no other way to read one. `v4` counted it as a launch without a named agent, so `v5` starts a new line.
- Two areas of three measures, so each measure weighs the same. The targets say what good looks like and were not fitted to the first readings. Points between two targets are worked out in a straight line; the full tables are in the rubric.
- A source that cannot be read, or with over 1% of its rows in an unknown shape, shows as not measured.

| Area | Measure | How it is counted | 10 points | 8 points | Why this target |
|---|---|---|---|---|---|
| Agents managed well | Helpers that finish | The last reply is a hand-back or an end of turn; workflow helpers and running ones are left out | 99% | 95% | A helper that stops halfway loses its work; 1 in 100 leaves room for one stopped on purpose |
| Agents managed well | Launches with a named agent | Agents of `.claude/agents/`; the code-review skill's own helpers and the web page reader (`web-fetch`) are left out and counted apart | 90% | 80% | The named agent that fits is the rule; about 1 job in 10 fits none |
| Agents managed well | Sessions whose context reached 85% | Each session's highest context reading | 0% | 5% | A session should hand off or clear before it is that full |
| Work made easy | `make ready` runs not stopped by the tool itself | A run that fails at start, commit, merge or push counts against it, also when it refuses a wrong argument or meets a merge conflict; a red check or test does not | 99% | 95% | Every agent ships through it, so its own steps should almost never send one back |
| Work made easy | Session start hooks | Median seconds per session, all hooks added up | 2 s | 5 s | Every session pays this before any work, so it should be hardly noticed |
| Work made easy | Failed calls we could fix | Permission, bad arguments and timeouts, as a share of calls; not exit codes, guard refusals or cancels | 0% | 1% | Each one is a wasted turn; 1 in 100 calls is the most that is still good |

Shown and never scored: context at a fresh start (interactive sessions and sdk-cli runs apart) and after a clear, how often each of our skills was used in 24 hours and which were not used in 30 (the Skill tool or a typed command), the three guard rules that refuse most, jobs that ended, helper models, and the most agents at once.

## Taken out, and history

- On 2026-12-26 the owner took out Shipping and merging, Subagents and Reusable seams. They do not come back to the project card.
- The old points stay in [`docs/report-cards/`](../docs/report-cards/scores.json). Never edit a value there by hand.
- This page as it was until 2026-12-26, with the measurements behind the old points: [archive](../archive/history/wiki/report-cards.md).
