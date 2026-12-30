# Lighter factory

Status: active (2026-12-29)
Goal: A smaller factory that gets in the way less, and railroad tooling that is generic with the layout's facts kept in data, without starting over.

## Why

Owner, 2026-12-29:

- Scores hid a fix for a week.
- Guards and hooks refuse ordinary work, so agents hack around them ("a self feeding cycle").
- There are rules he never made.
- There are too many hand-offs between him and the session doing the work.

## Numbers at the start (2026-12-29)

| Measure | Value |
|---------|-------|
| Factory | 44,400 lines of code, 62,000 of tests |
| Railroad | 142,700 lines of code, 111,400 of tests |
| `factory/agent/` | 14,100 lines in 72 files |
| Guard refusals in 7 days | 332 calls by 21 guards, about 300 of them by process guards |
| Agents in 7 days | up to 27 at once, 853 helper launches |

## Decisions

Owner, 2026-12-29:

- No starting over. The factory folder layout stays as it is.
- All report cards score the last 24 hours in place of 7 days (D1229-7eb5, #3577). The five cards stay.
- His 3 to 4 simultaneous requests stay. The overhead of coordination is cut.
- The window he talks to stays free. Work over about a minute goes to a background worker of that window. There are no relay roles between him and the work, and the Dispatcher desk has stood down.
- Ask him before removing data or a built feature. Tests and controls may go without asking, except his report cards and build times.
- No new rules unless he asks for one. "Do not cut existing tests or controls" and "never loosen a check" were not his, and #3578 removes them.
- The project question ("are we working on this as a project?") stays.
- The close-out (`/done`) keeps the housekeeping and loose ends. The review round is skipped when a review already happened during the work.
- The News list stays, written briefly and in plain language. One PR template holds the required fields with their explanations.
- There will be one place for the state of who is working on what.
- Names (devices, masts) are not keys. The data source gets an identity separate from names.
- Tools are generic and data is specific, so a new schematic runs through without bending rules, and the tools are reusable for other layouts. No second layout is available to test with.
- Live edits on the Pi stay as they are.
- The website split is analysed first: scope, a recommendation, and alternatives that separate it better without a split, including how the live data files are managed.
- Pools are used to offload compute and to use the subscriptions. `make capacity` is to recommend a pool. Cloud Engineers run on Opus.

Owner, the night of 2026-12-29 and 2026-12-30:

- CI answers only whether a merge breaks main. General tests run with `make test` (D1229-3e42).
- The `lane` workflow reviews every code PR. `/done` and the lead do no separate review. Docs and data are not reviewed (D1230-d1ac, #3647).
- The System Map replaces the admin Organization chart page, and its generated lists are approved (D1230-93f0, D1230-6edf; #3630, #3639).
- `make capacity` holds agents only at the agent ceiling or on real overload (#3645).
- The Build times headline is the factory's own time to merged, with the waits in a closed block. #3649, landed.

## Sub-projects

| # | Name | Round 1 work | Lead | Workers |
|---|------|--------------|------|---------|
| 1 | Rules and close-out | The `AGENTS.md` cuts (#3578); drafts of the light close-out, the PR template and plain News lines. **2026-12-30:** rule cuts and the review rule (#3647) landed; the template, plain News and light `/done` are drafted in #3650 for the owner | This page's first lead | open |
| 2 | Controls review | From the real refusal logs and transcripts, which guards and checks agents work around and what exceptions they need. **2026-12-30:** CI went from 198 jobs on three shards to 80 jobs in one `checks` job (#3627, #3631, #3640). Left: see Open | This page's first lead, who does the review directly | Helpers, which only report |
| 3 | Tests | What blocked the earlier trims and how many tests review findings added; every factory test sorted by what it protects. Reports only, nothing is deleted in round 1. **2026-12-30:** CI time went from a 160 to 190 s wait to about 100 to 133 s start to end. The tests that left CI still run with `make test`; the shard code and the CI test-selection declarations were deleted | This page's first lead | Cloud Engineer 1 (JOB 125, trims and findings), Cloud Engineer 2 (JOB 126, sorting) |
| 4 | Ways of working | A trial of one front window with background workers through the crew job scripts; `make capacity` recommends a pool; the design of one place for state; GitHub project boards (looked at, not used). **Done 2026-12-30** | None, closed | None |
| 5 | Railroad data | Where names are used as keys today; where layout facts still sit inside the tools, starting from what plan 5.6E forced. **Switch numbers, the simple layout facts, the list of levels and the first DCC address done 2026-12-30** | Railroad data and website window | None |
| 6 | Website split | Scope, recommendation and alternatives. **Done 2026-12-30**: one repo, and the site reads one folder of railroad data | Railroad data and website window | None |

Round 1 is analysis, proposals and the small rule cuts. It removes no data and no built feature. Later rounds are open until the round 1 reports are in.

## Open

Sub-projects 1 to 3:

- The owner's read of #3650 (draft).
- Owner's ruling: `panel-tracer.md` allows a read-only `ssh pi`, and `AGENTS.md` Safety allows defined host scripts only. The lead's pick is to bring the agent file in line.
- The 25 enforcer test files kept in CI were not reviewed.
- `unit_order.py` now shuffles only the test jobs CI still runs, and is a candidate to remove.
- Whether `make triage` still has a user. #3647 kept it for the findings of a Codex review.
- A failed guard shows its run as "cancelled" on GitHub, which cost about ten minutes on #3639.
- `/done` no longer lists the paths that got a high review. They get the depth the `lane` workflow picks unless added to `factory/ci/risky_paths.csv`.
- Old names remain in `lcos_nodes.csv` ("+ balloon"), `cats_turnout_io.py`, `render_le_layout.py`, `mast_cells.csv`, `briefing.json` and `publications.json` ("upper level").
- `docs/ops/README.md` cannot be edited, because the golden publications step compares it byte for byte.
- `factory/agent/decisions_ask.py` still names the Superintendent.
- A reviewer saw `test_body_file_in_the_hart_cache_accepted` fail in a scratch clone of main. The cause was not looked at.
- Offered and not started: a golden check that accepts an intended output change, a workflow to review the enforcer list, a workflow to find tests to delete, and an update of the "Lighter factory plan" artifact.

Sub-project 5:

- When the layout facts still typed in code move to data (listed in the hand-off).

## Hand-off

Round 1 launched 2026-12-29 16:58. Results come to each lead's own window.

Rules, controls and tests, 2026-12-30: start-up and `make orient` are shorter (#3613). CI runs one `checks` job without the tool tests (#3627, #3631, #3640). The System Map replaced the organization chart (#3630, #3632, #3634, #3639). Stale text was corrected (#3633, #3635, #3636, #3638, #3641, #3642). The Build times page (#3644), `make capacity` (#3645), the review rule (#3647) and the Build times headline (#3649) landed. #3650 is a draft. Next lead: take up the owner's read of #3650 and the `panel-tracer` ruling.

Ways of working closed 2026-12-30. The state of who works on what is in the job and lead records (#3591, #3593, #3599, #3600, #3605). Small jobs run on the Mac or headless on Windows; Cloud Engineer 1 takes work only when both are busy (#3607, #3622). The Windows Engineer code is out of `make clear-engineer`, and `make job-close` ends a remote job (#3625).

Railroad data, 2026-12-30: a switch's number is edited in one place, the `label` in the relabel edit of `plan_overrides.json`, and the lists point to its permanent number (#3609, #3620). A real renumbering still needs PanelPro, and that part is not tested. Sheet names, levels, band panel names and the timed run's name are read from the data or from one shared place (#3651). The levels are a master of their own, `jmri/layouts/hart/data/levels.csv`; the unused tables in `check_bean_comments.py` are gone; main and upper's first DCC address follows the lower level's highest. Still typed: the speed-matching routes and switches, which move to data when speed matching is next worked on (owner, 2026-12-30; on [home](../home.md)), and, because each needs a redesign, the plan graph of each sheet and the views in `render_le_layout.py`. Neither of those two is started.

Website split, 2026-12-30: the site stays in this repo and takes its railroad data only from `site-package/`, which `make site-package` builds (#3629). The folder also holds the listed documents, logos and remote profile (#3637) and the numbers shown in pages (#3643). A separate repo is not planned.
