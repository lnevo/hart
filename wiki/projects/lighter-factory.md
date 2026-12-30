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

## Sub-projects

| # | Name | Round 1 work | Lead | Workers |
|---|------|--------------|------|---------|
| 1 | Rules and close-out | The `AGENTS.md` cuts (#3578); drafts of the light close-out, the PR template and plain News lines | This page's first lead | open |
| 2 | Controls review | From the real refusal logs and transcripts, which guards and checks agents work around and what exceptions they need | This page's first lead, who does the review directly | Helpers, which only report |
| 3 | Tests | What blocked the earlier trims and how many tests review findings added; every factory test sorted by what it protects. Reports only, nothing is deleted in round 1 | This page's first lead | Cloud Engineer 1 (JOB 125, trims and findings), Cloud Engineer 2 (JOB 126, sorting) |
| 4 | Ways of working | A trial of one front window with background workers through the crew job scripts; `make capacity` recommends a pool; the design of one place for state; GitHub project boards (looked at, not used). **Done 2026-12-30** | None, closed | None |
| 5 | Railroad data | Where names are used as keys today; where layout facts still sit inside the tools, starting from what plan 5.6E forced. **Switch numbers done 2026-12-30**; the remaining layout facts in code are next | Railroad data and website window | One builder at a time |
| 6 | Website split | Scope, recommendation and alternatives. **Done 2026-12-30**: one repo, and the site reads one folder of railroad data | Railroad data and website window | None |

Round 1 is analysis, proposals and the small rule cuts. It removes no data and no built feature. Later rounds are open until the round 1 reports are in.

## Open

- What the controls review will change.
- Which tests go.
- Whether review findings should keep adding tests.
- Which of the remaining layout facts in code move to data.

## Hand-off

Round 1 launched 2026-12-29 16:58. Results come to each lead's own window.

Ways of working closed 2026-12-30. The state of who works on what is in the job and lead records (#3591, #3593, #3599, #3600, #3605). Small jobs run on the Mac or headless on Windows; Cloud Engineer 1 takes work only when both are busy (#3607, #3622). The Windows Engineer code is out of `make clear-engineer`, and `make job-close` ends a remote job (#3625).

Railroad data, 2026-12-30: a switch's number is edited in one place, the `label` in the relabel edit of `plan_overrides.json`, and the lists point to its permanent number (#3609, #3620). A real renumbering still needs PanelPro, and that part is not tested. Next: list the layout facts still typed in code (sheet names, band panel names, levels, switch ranges), then move them to data.

Website split, 2026-12-30: the site stays in this repo and takes its railroad data only from `site-package/`, which `make site-package` builds (#3629). The folder also holds the listed documents, logos and remote profile (#3637) and the numbers shown in pages (#3643). A separate repo is not planned.
