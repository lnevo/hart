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

- CI answers only whether a merge breaks main. General tests run with `make test` when a script or something it uses changes (D1229-3e42). There is no nightly test run (owner, 2026-12-30).
- The `lane` workflow reviews every code PR. `/done` and the lead do no separate review. Docs and data are not reviewed (D1230-d1ac, #3647).
- The System Map replaces the admin Organization chart page, and its generated lists are approved (D1230-93f0, D1230-6edf; #3630, #3639).
- `make capacity` holds agents only at the agent ceiling or on real overload (#3645).
- The Build times headline is the factory's own time to merged, with the waits in a closed block. #3649, landed.

## Sub-projects

| # | Name | Round 1 work | Lead | Workers |
|---|------|--------------|------|---------|
| 1 | Rules and close-out | The `AGENTS.md` cuts (#3578); drafts of the light close-out, the PR template and plain News lines. **2026-12-30:** rule cuts and the review rule (#3647) landed; the template, plain News and light `/done` landed in #3650 | This page's first lead | open |
| 2 | Controls review | From the real refusal logs and transcripts, which guards and checks agents work around and what exceptions they need. **2026-12-30:** CI went from 198 jobs on three shards to 80 jobs in one `checks` job (#3627, #3631, #3640). Left: see Open | This page's first lead, who does the review directly | Helpers, which only report |
| 3 | Tests | What blocked the earlier trims and how many tests review findings added; every factory test sorted by what it protects. Reports only, nothing is deleted in round 1. **2026-12-30:** CI time went from a 160 to 190 s wait to about 100 to 133 s start to end. The tests that left CI still run with `make test`; the shard code and the CI test-selection declarations were deleted | This page's first lead | Cloud Engineer 1 (JOB 125, trims and findings), Cloud Engineer 2 (JOB 126, sorting) |
| 4 | Ways of working | A trial of one front window with background workers through the crew job scripts; `make capacity` recommends a pool; the design of one place for state; GitHub project boards (looked at, not used). **Done 2026-12-30** | None, closed | None |
| 5 | Railroad data | Where names are used as keys today; where layout facts still sit inside the tools, starting from what plan 5.6E forced. **Done 2026-12-30**, speed matching included; what stays typed is in the hand-off | Railroad data and website window | None |
| 6 | Website split | Scope, recommendation and alternatives. **Done 2026-12-30**: one repo, and the site reads one folder of railroad data | Railroad data and website window | None |

Round 1 is analysis, proposals and the small rule cuts. It removes no data and no built feature. Later rounds are open until the round 1 reports are in.

## Open

Sub-projects 1 to 3:

- The "Ask for more info" button back on the GM card: in work. Nothing on the page sends an info request until then.
- D1230-3e93: the 63 test files classed as covered by another layer are held until each is checked against the layer that really covers it.
- D1230-890f: the second pass, per tool, over the 100 test files of the agent tooling (CI narrowing, `ship_tidy`, `ci_pass` full-pass skip, `panelpro_roundtrip`, `job_summary`, `golden_renames`, `land_python` and `land_words`). The owner gets a list before anything is deleted.
- The owner's answers are awaited on `make drift` (D1230-6995) and on `cats_inspect.py` and `generate_single_card.py` (D1230-6d00); his pick on each was to check use first.
- `make ready` never runs `factory/ci/guards.sh`.
- A "Send a ticket" ticket shows only at a session's start and in `make orient`, the line does not name `make ticket-done`, and it drops after 3 days.
- `sftp` to the Pi passes the subagent guard.
- `nx_contract.py` still holds masts 2035 and 2036 under its parked exemption.
- `repository-guide.html` has no row for `levels.csv`.
- R21 has no test, hook or check enforcer left.
- News and session titles still block LAN addresses.
- `make test` picks a Python without `docx` for the ops tests.
- The retired `make ready` variables `REMOTE`, `BG`, `ETA`, `BRANCH`, `TOPIC` and `ONEOFF` are ignored without a message.
- Nothing checks that a data master is among the `data-schemas` inputs.
- A lane review returns "0 findings" without a list; for a deletion PR, use `pr-reviewer` with an itemising brief.
- `/done` no longer lists the paths that got a high review. They get the depth the `lane` workflow picks unless added to `factory/ci/risky_paths.csv`.
- A reviewer saw `test_body_file_in_the_hart_cache_accepted` fail in a scratch clone of main. The cause was not looked at.
- Offered and not started: a golden check that accepts an intended output change, a workflow to review the enforcer list, a workflow to find tests to delete, and an update of the "Lighter factory plan" artifact.

Kept by the owner, not open: the AI dispatcher (D1230-4fa6), the mumble bridge (D1230-2862), native SML QA (D1230-6be9), the signal twin's `--probe` (D1230-d34a) and `freeze_wiring.py`. Paused projects are current code held to today's standards; only parked code (`archive/`) is exempt.

Sub-project 5:

- The signals where LCOS alone would be less restrictive than JMRI (21 cases, listed in #3683) are reviewed with the owner once the new track plan is in, not before (D1230-68b2). Count them again then.
- The live STS keeps West Lead on the SOUTH-SCALE track and in the CK1 job text: it means Barn and Scale together, and the crew knows it (owner, 2026-12-30). The repo's lists say Scale (#3694); do not send that wording to the live STS.

## Hand-off

Round 1 launched 2026-12-29 16:58. Results come to each lead's own window.

Rules, controls and tests, 2026-12-30: start-up and `make orient` are shorter (#3613). CI runs one `checks` job without the tool tests (#3627, #3631, #3640). The System Map replaced the organization chart (#3630, #3632, #3634, #3639). Stale text was corrected (#3633, #3635, #3636, #3638, #3641, #3642). The Build times page (#3644), `make capacity` (#3645), the review rule (#3647) and the Build times headline (#3649) landed. The owner's seven picks of 2026-12-30 landed: `panel-tracer` (#3657), `docs/ops/README.md` (#3658), old names (#3659, #3663), `make triage` deleted (#3660), `unit_order.py` removed and no cancel on a failed guard (#3662). The enforcer tests were reviewed and the owner's four choices are carried out (D1230-c7af, #3675).

Later on 2026-12-30: the guard refuses a read-only agent any `ssh` on the Pi (#3670); the `lane` workflow takes outside review findings (#3668); six `docs/ops` files can be edited (#3667); old names are gone from `mast_cells.csv`, the views in `render_le_layout.py` and the signal head builder (#3680, #3676, #3666). The session inbox code and `make inbox-wait` are removed (#3678) and `~/.cache/hart/inbox` is deleted (D1230-bac6); a note with no pick stays a comment (D1230-e417). R1's enforcers stay as they are (D1230-0f70). A failed guard was watched on GitHub (#3665): `guards` turns red, `checks` still runs and `check` is red. The instruction lines that asked for a test with every change are reworded (D1230-98eb, #3684). Deletion round 1 landed in six PRs (D1230-a8a8; #3688, #3689, #3692, #3693, #3696, #3698). The code card is `v3` and takes no points off a file with no test (#3690). The evolution film scripts are kept, and are not run or added to unless the owner asks (#3697); `admin_contrast` stays deleted (D1230-ad4a).

Ways of working closed 2026-12-30. The state of who works on what is in the job and lead records (#3591, #3593, #3599, #3600, #3605). Small jobs run on the Mac or headless on Windows; Cloud Engineer 1 takes work only when both are busy (#3607, #3622). The Windows Engineer code is out of `make clear-engineer`, and `make job-close` ends a remote job (#3625).

Railroad data, 2026-12-30: a switch's number is edited in one place, the `label` in the relabel edit of `plan_overrides.json`, and the lists point to its permanent number (#3609, #3620). A real renumbering still needs PanelPro, and that part is not tested. Sheet names, levels, band panel names and the timed run's name are read from the data or from one shared place (#3651). The levels are a master of their own, `jmri/layouts/hart/data/levels.csv`; the unused bean comment tables are gone, and their script with them (#3696). Main level DCC addresses come from the recorded ones (#3679). The eight drafted main switches stay as the motorised ones (D1230-fd9a). The tools, the site and speed matching read their layout facts from data (#3673, #3674, #3677); no speed-matching run was made with it. Still typed, because each needs a redesign: the plan graph of each sheet and the views in `render_le_layout.py`. Neither is started.

Wiring and names, 2026-12-30: the unused main nodes are gone (#3672, D1230-407f). Every signal head is planned with red, yellow and green pins; the aspects are the same and the added lamps stay dark (#3683, D1230-8f7b). The station maps and the crew papers use today's track names: Scale, East Ext, East Lead, West Ext, EH-1 to EH-3, and Aristech Chemical (#3682, #3691, #3694).

Website split, 2026-12-30: the site stays in this repo and takes its railroad data only from `site-package/`, which `make site-package` builds (#3629). The folder also holds the listed documents, logos and remote profile (#3637) and the numbers shown in pages (#3643). A separate repo is not planned.
