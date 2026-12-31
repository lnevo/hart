# Lighter factory

Status: done (2026-12-31)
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
- All report cards score the last 24 hours in place of 7 days (#3577). The five cards stay.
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

- CI answers only whether a merge breaks main. General tests run with `make test` when a script or something it uses changes. There is no nightly test run (owner, 2026-12-30).
- One worker finishes a reversible change and the lead lands it on the automatic checks. An independent review is kept for a costly mistake: the layout and its computers, deploy gates, guards and hooks that block work, removed data or features, signal and panel logic, and PRs that mainly delete tests (owner 2026-12-30, #3731; replaces a lane review of every code PR).
- The System Map replaces the admin Organization chart page, and its generated lists are approved (#3630, #3639).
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

## Left at the close (2026-12-31)

Closed by the owner on 2026-12-31. What is still to do has a line in [`wiki/home.md`](../../../../wiki/home.md), under Open work; the details are here.

Sub-projects 1 to 3:

- Dropped at the close (owner, 2026-12-31): a workflow to review the enforcer list, a workflow to find tests to delete, an update of the "Lighter factory plan" artifact, and the queued API jobs `50-ci-step-timings`, `51-ci-pattern-sweep` and `64-audit-site`, which never ran.
- Whether the cuts moved a report-card score shows in the nightly run of 2026-12-30.

- Decision ids left in paths other work had open (31): `.claude/hooks/` (6), `.github/workflows/check.yml:27,295`, `tools/hosts/` (7), `www/scripts/deploy_hartrailroad.sh` and the build-times feed. `deploy_hartrailroad.sh:144` and `check.yml:27,295` still say the report cards are not scored; they are scored nightly.
- Guard forms the high review named and the lead declined as beyond a plain direct mistake: the flag file's name in other capitals or written through `uniq` or a trace option, a filename attached to curl's `-T`, a grouped pipeline into `gh pr comment`, `git push --repo=origin +HEAD:refs/heads/main`, and `gh pr -R owner/repo checkout`.
- `make land` on a draft: a PR behind main still needs a second `make land`; the wait is not shown to other sessions.
- The clear-self waiter's input-line check gave up 11 times in a week, 9 in one session; the cause was not found.
- Build Times page: "Checks after merging" still includes waiting when waiting is off, the security scan has no time in the feed, and the merge segments start on 2026-12-24.
- Not measured since the plain guards went live on 2026-12-30: guard refusals in 7 days (332 at the start).

From the outside reviews of 2026-12-30 (Neon and Astra, both 5 of 10 for "the factory stays out of the way"; reports in the owner's jobs folder `outsider-review-1230`), agreed with the owner and not started:

- The dashboards and report cards stay (owner). No nightly test run (owner).
- Not checked: a real publish against an STS since the `sts-helpers` changes, the `/admin/super/` context panel in a browser. The deploys of 2026-12-30 22:42 to the Pi and Windows ran with #3707 in.

Kept by the owner, not open: the AI dispatcher, the mumble bridge, native SML QA, the signal twin's `--probe` and `freeze_wiring.py`. Paused projects are current code held to today's standards; only parked code (`archive/`) is exempt.

Sub-project 5:

- The signals where LCOS alone would be less restrictive than JMRI (21 cases, listed in #3683) are reviewed with the owner once the new track plan is in, not before. Count them again then.
- The live STS keeps West Lead on the SOUTH-SCALE track and in the CK1 job text: it means Barn and Scale together, and the crew knows it (owner, 2026-12-30). The repo's lists say Scale (#3694); do not send that wording to the live STS.

## Hand-off

Round 1 launched 2026-12-29 16:58. Results come to each lead's own window.

Rules, controls and tests, 2026-12-30: start-up and `make orient` are shorter (#3613). CI runs one `checks` job without the tool tests (#3627, #3631, #3640). The System Map replaced the organization chart (#3630, #3632, #3634, #3639). Stale text was corrected (#3633, #3635, #3636, #3638, #3641, #3642). The Build times page (#3644), `make capacity` (#3645), the review rule (#3647) and the Build times headline (#3649) landed. The owner's seven picks of 2026-12-30 landed: `panel-tracer` (#3657), `docs/ops/README.md` (#3658), old names (#3659, #3663), `make triage` deleted (#3660), `unit_order.py` removed and no cancel on a failed guard (#3662). The enforcer tests were reviewed and the owner's four choices are carried out (#3675).

Later on 2026-12-30: the guard refuses a read-only agent any `ssh` on the Pi (#3670); the `lane` workflow takes outside review findings (#3668); six `docs/ops` files can be edited (#3667); old names are gone from `mast_cells.csv`, the views in `render_le_layout.py` and the signal head builder (#3680, #3676, #3666). The session inbox code and `make inbox-wait` are removed (#3678) and `~/.cache/hart/inbox` is deleted; a note with no pick stays a comment. R1's enforcers stay as they are. A failed guard was watched on GitHub (#3665): `guards` turns red, `checks` still runs and `check` is red. The instruction lines that asked for a test with every change are reworded (#3684). Deletion round 1 landed in six PRs (#3688, #3689, #3692, #3693, #3696, #3698). The code card is `v3` and takes no points off a file with no test (#3690). The evolution film scripts are kept, and are not run or added to unless the owner asks (#3697); `admin_contrast` stays deleted.

Afternoon of 2026-12-30: the "Ask for more info" button is back on the GM card (#3701). The second pass over the factory tool tests landed: trims (#3703, #3704, #3706), with the PanelPro round trip and `tables_roundtrip` retired, and CI narrowing, the deploy gate's skip on CI's full pass and `job_summary` retired (#3707), so a red PR's checks page no longer names the failed job; the log does. The 63 "covered" files were checked: 4 deleted (#3706), 9 kept, 50 covered only in part, and those 50 are trimmed (#3710, #3712, #3716). `make drift` and the single card script are deleted (#3708); `cats_inspect.py` is kept. `make cost` is retired (#3714), which replaces the owner's 2026-12-27 "stays". Restored on the owner's picks: #3711 (withdrawn rulings, the housekeeping line in `make orient`, one writer per file, lane review depth; PanelPro stop signals) and #3713 (admin missing-key checks). `sts_push.py` refuses a reversed min and max (#3709), and `bin/cars publish` no longer stamps a car as sent when the running STS does not list it (#3715). The film scripts' `--site` repair stays (owner, 2026-12-30).

Every trim PR of 2026-12-30 had cases restored after an itemised review: a builder's `--check` and golden pass again once an edited builder's output is regenerated, so a case that pins a specific value can be the only guard. Use `pr-reviewer` with an itemising brief for a deletion PR.

Ways of working closed 2026-12-30. The state of who works on what is in the job and lead records (#3591, #3593, #3599, #3600, #3605). Small jobs run on the Mac or headless on Windows; Cloud Engineer 1 takes work only when both are busy (#3607, #3622). The Windows Engineer code is out of `make clear-engineer`, and `make job-close` ends a remote job (#3625).

Railroad data, 2026-12-30: a switch's number is edited in one place, the `label` in the relabel edit of `plan_overrides.json`, and the lists point to its permanent number (#3609, #3620). A real renumbering still needs PanelPro, and that part is not tested. Sheet names, levels, band panel names and the timed run's name are read from the data or from one shared place (#3651). The levels are a master of their own, `jmri/layouts/hart/data/levels.csv`; the unused bean comment tables are gone, and their script with them (#3696). Main level DCC addresses come from the recorded ones (#3679). The eight drafted main switches stay as the motorised ones. The tools, the site and speed matching read their layout facts from data (#3673, #3674, #3677); no speed-matching run was made with it. Still typed, because each needs a redesign: the plan graph of each sheet and the views in `render_le_layout.py`. Neither is started.

Wiring and names, 2026-12-30: the unused main nodes are gone (#3672). Every signal head is planned with red, yellow and green pins; the aspects are the same and the added lamps stay dark (#3683). The station maps and the crew papers use today's track names: Scale, East Ext, East Lead, West Ext, EH-1 to EH-3, and Aristech Chemical (#3682, #3691, #3694).

Website split, 2026-12-30: the site stays in this repo and takes its railroad data only from `site-package/`, which `make site-package` builds (#3629). The folder also holds the listed documents, logos and remote profile (#3637) and the numbers shown in pages (#3643). A separate repo is not planned.

Evening of 2026-12-30: a full `make check`, `make panels CHECK=1` and a site build ran on main after the deletions; panels and site passed, and `make check` now runs ruff, mypy and the portal step on the repo's Python (#3718). A second publish sends a car the running STS does not list, and its photo is written only for the Mac's own STS (`sts-helpers` #13 and #14, pins #3721, #3723). CI checks the lower level desk addresses and desk discipline in `layout-facts` (#3720). Housekeeping archives and removes old comments on #2780 (#3727); the archive is `~/.local/share/hart/crew-channel-archive/`. After the outside reviews: the coordinate skill went from 7,377 to 2,190 words with the fewer-hands rule (#3731), a session hears about its context once, at 70% (#3730), session start leaves cleanup to housekeeping (#3732), the UX rubric is one file with the same scores (#3734), and `make ready` also runs tests that reach a change through imports, with a fallback when the choice fails (#3736; it misses a script run by path). Code and tests on main at 15:00: 310,878 lines (factory 73,694).

Night of 2026-12-30: the guard-evasion parsers are retired and one small module, `command_line.py`, serves the kept guards for the layout, privacy and the main checkout (#3739; two Codex rounds, 21 of 33 findings fixed). `make ready` ships a submodule pin, replaces the PR body on a rerun, scans only changed files for public text and lists golden differences without stopping; the fix-forward ledger, the `gh` allow-list, the test-chooser fallback and `AGENT=` are gone (#3743). `make land PR=<n>` waits for a draft's `check`, arms the merge and waits for it; agents no longer run `make capacity`, `make inflight`, `make wt-rm` or `make wt-submodules` by hand; a clear with a recap keeps the tab title; R21 says tests and controls may be removed without asking, except the report cards and build times; the API job queue is retired (#3750). Decision records are history: nothing tells an agent to cite an id, and the citations went from 434 to 131 (#3746). 30 railroad test files moved next to their code (#3740) and 17 worthless tests were deleted (#3744). The public pages say which changes get an independent review (#3738). A late lane is no longer an admin alert and keeps its label on the duty board (#3742). Up Next leaves out the crew channel PR (#3749). The Build Times page is reworked in plain language with an "Include waiting" box and a stacked chart of the stages (#3748). The hook that copies a project page's waiting questions into the tray stays (owner).

Late on 2026-12-30: the agent-experience card rescored at 9.21 (9.54 for agents managed well, 8.88 for work made easy); `make ready` passed on its own steps in 93.5% of 286 runs, and 13 of the 19 failures were merge conflicts with main. Four of those were the repository guide: its lists and counts are no longer committed and are filled when the site is built (#3758). A `make ready` conflict now names the next commands, and `make sync-main` runs with uncommitted work in the tree (#3762). The edit guard refuses an edit of a file main has a newer copy of and says to run `make sync-main` (rule `edit-stale-copy`, #3765; owner); a git command that fails there refuses nothing. Counted from git, it would have fired at most 61 times that day. A wait-and-release between lanes is not built (owner): read the merge failures per day in the event log from 2027-01-03, on days with several lanes running, before deciding. The crew channel PR is out of the status data, so no page lists it (#3752). On the Build Times page a stop's tasks are one chart on a shared time axis, a colour per task (#3753, #3757; Astra's layout, job `step-view-astra`). Not checked: the Build Times chart at a phone width, the live admin pages, the guard in a cloud session. The 31 command timeouts of that day were each a quick command chained with a slow one, about 20 of them a `make test`, under the default 120 s limit; `tools/AGENTS.md` now says to run a larger `make test` in the background or with a longer limit (#3769). One `git commit` timeout is not fully traced. Open: the "Each run" and "Longest first" buttons are faint in the dark theme.

Early on 2026-12-31: `make panels` logs CPU seconds per step, and the "Quick file checks, no cache" card is off the Build Times page (#3778, owner). The panel dials stay blank until `make panels` has run again and the site is deployed after it. Not checked: a no-cache panels run with the new code, and the live page.

Lines of Python, shell, JavaScript and make, counted the same way at each point (factory is `factory/` and `.claude/`; the railroad is the rest outside `archive/` and `external/`):

| End of day | Factory code | Factory tests | Railroad code | Railroad tests | Total |
|---|---|---|---|---|---|
| 2026-12-23 | 67,800 | 83,700 | 140,600 | 110,800 | 403,000 |
| 2026-12-28 | 42,500 | 61,300 | 147,400 | 112,500 | 363,700 |
| 2026-12-30 18:00 | 38,100 | 22,800 | 147,100 | 101,800 | 309,800 |
