# Repo trim (2026-12-11)

Status: active
Lead: repo-trim lead, since 2026-12-13 09:39

Goal: A smaller repo after platform-modularity: Factory under a falling ceiling, files split at real seams, docs and Layout scripts sorted by subject, and tests cut only where their code is gone. Reusable seams stay.

History before the restart (decisions D1 to D13, finished lane detail, the 12-11 replan, hand-offs, lessons) is in [repo-trim-history](../../archive/history/wiki/projects/repo-trim-history.md). No decision in it is dropped; the plan below replaces its lane order.

## Why

An architecture review at `f7158f4`, after platform-modularity, found:

- Tests outweigh code: 162k test lines against 161k of code; Factory has 65.6k test lines for 42.5k of code.
- Every agent got every ruling (30 of 57 were `scope = "all"`); `make rules` now prints by domain.
- About 26k test lines sat outside the domain they test, and `tools/` still held four domains.
- `hartlib.layout` was published whole (52 modules), and 28 non-test files had 700 lines or more.
- Factory grew about 45 process files in a day (56,658 lines at `d9b7fd7da`); the bar for what existed at F0 is 45,000.

## State (2026-12-13, hand-over at 14:2x from repo-trim lead to le-lead)

- Restarting under owner answer D1213-6568; overnight run pre-approved by D1213-dec8. Lead rt-lead (was hart-04) took over at 09:03 and hands off at about 72% context; the desk names the next lead.
- Merged: R1, R2, R3, M1 (Layout), M-b, T1b, T1c, F1a to F1c, F2, F3 (#2412), E1 (#2471), O, OS1, S1-Fa (#2484), S1-Fb (#2439), S1-Fc (#2481), S1-Fe (#2503), SA-0, LE-T (#2493), S1-Fg (#2514), S1-Fh (#2517), PG (#2520), G0 (#2525), LC (#2523), G0b (#2536), C-Site (#2539), X1 (#2543).
- **Step 1 closed as measured (owner D1213-7550 A, D1213-b62a C):** 6 test lines cut (C-Site); the other lanes found nothing past the old age test. Verdicts per lane: `.claude/progress/rt-step1/` (gitignored, main checkout).
- **Cut report answers (2026-12-13, D1213 ids below, on spare-1's report https://claude.ai/artifact/WduFrbABi27ha6GWYbEmQD):** they partly supersede D1213-b62a C. Cut: D1213-5068 parked CTC, NX/EX, Dispatcher System and the parked helix-join code leave tests, checks and normal runs and move to `archive/` as reference; D1213-31af the promo videos (a note kept); D1213-d9b9 the Pi upgrade tools leave normal runs, the process archived; D1213-7565 (duplicate 270a) the 13 dead names now; D1213-b378 the portal and mimic login installers (both login agents already removed from the Mac); D1213-4b0f `factory/ci/mutant_sample.py` and its two trim-score rows, in C-Factory. Keep: D1213-7085 the AI dispatcher (in progress); D1213-3f88 the schematic evolution and panel films, with one smoke test each; D1213-42ef the exam and play answers.
- **Step 1b** (one PR, desk-approved batch): all the cuts above but `mutant_sample.py`. The parked scripts go to `archive/code/parked/`; the parked DATA stays in `jmri/layouts/hart/parked/`, because the boundaries check forbids live code reading `archive/`. Work is on worktree `agent-a873c41e591d368d4` (local branch `agent/claude/rt-1b` is the WIP 4251b8605); its `make ready` (BRANCH=agent/claude/rt-1b-2, body in the lead's scratchpad `rt-1b/body.md`) stopped at the golden compare: the path text in the parked DISPATCHER_GUIDE.md and site-guide.html, `site/ai/control.html`, `site/behind/jmri-additions.html`, `site/library/repository-guide.html` and `site/search-index.json` changed. Desk ruling: these are expected outputs of the cut; name them in the PR body and accept them the usual way. Left: re-run make ready, then a high review (rulings.toml R13 and R33 scopes changed), make triage, land. Habits' test-count drop (11975 to 11822) is tests of cut code (D1213-06a3).
- **P1** (#2550): merged. Its 7 review nits are a line in `wiki/lessons.md` (desk: no separate PR).
- **G0c** (#2553): high review, 1 confirmed finding not fixed. A skip still takes a heavy slot first, and the skip line prints "golden contract: golden contract: …". The fix is in `ready_tools.py` (a `removeprefix` at about line 139; check `needs_build` before `GOLDEN_GATE`), as its own small ready-file PR (D1213-fd94: ready files are not batched). The landing was started at 14:1x. Measured: a warm www-only change takes 93 s against 338 s cold; a wiki-only PR skips in about 1 s.
- **The golden gate and the pipeline map:** every new or moved file changes the pipeline-map page, so `golden.toml` compares that page by name only (merged in X1; also in P1's branch, identical lines).
- LE-20 (#2547), P1 (#2550) and the loose-ends ready batch (#2554) have merged; C-Factory is unblocked.
- **GitHub conflicts on `factory_ceiling.csv`:** it merges cleanly only through the local merge driver, so `make land` stops with "GitHub's answer is stale". In the PR's worktree, `git merge origin/main`, then `make ready PR=N`, then land.
- Owner D1213-c873: fixes go; no new checks, hooks, skills or measuring scripts until the clean baseline is tagged.
- **Not repo-trim, held:** the report-card split #2551 (one-off, D1213-7668) waits on D1213-7668's rebaseline choice. Under the split rubric both cards score below their last points (Project 9.594 against 9.723; Agent experience 9.327 against 9.716), and the desk has put the rebaseline choice to the owner. Land it only once that choice is recorded. One-offs started 14:0x: the 2 CodeQL high alerts (site-builder; Project goes to about 9.82 when they close) and two false-positive guard rules (process-engineer, high review). Land both once green and reviewed.
- **Report-card measures, after the baseline tag (D1213-8761 A):** credit a fix by cause. A fix whose test reproduces the scenario earns the score; the same cause recurring loses it; a new cause is a new fault; guard against a fix loop. Same-cause must be keyed on data (failing CI job and test), not on agent text. Per the D1213-8761 note, findings_confirmed_share is a bad measure (22 samples a week, parsed from PR text). A guard audit found false_block_share counts obeyed rewrites as false, so it needs a better test too. Advisor (Fable) analysis: in the 14:1x hand-over to le-lead.
- Next, batched (desk, 2026-12-13): land G0c, then its ready_tools fix; finish and land Step 1b; then, on `make capacity`, CF1 (cuts, with `mutant_sample.py` and its two trim-score rows, D1213-4b0f) and the X2+X5 schematic-builder PR side by side; then W1+W2 as one PR after Step 1b; then CF2 (one `git()`, `main_checkout()`, PR-list reader and work-state module per side); then M-a, J, H1+H2, K1+K2, Control and Jython, Close. Estimate at 09:55: about 36 slot-hours, close 12-14 about 20:00. Step 1b's slip and the stalled hours from 11:00 to 14:00 push that to about 12-15 midday.
- **Page PRs (owner D1213-fd94):** one per lead tenure, shipped at hand-over (early only for an owner decision another session must read from main). Lane rows are not edited on their own; orient reads lane state from the PRs' Lane lines.
- Last measures (`make trim-score`): not re-measured since S1-Fe (C12 Factory 52,983; F0-scope 49,634 against 45,000).

## Restart plan (owner D1213-6568, in order)

0. G0 alone with E0, this page rewrite (lane PG) and one lifecycle lane beside it. P1 right after G0, because both edit `ready.py` (D1213-429c).
1. Cut lanes for Site, Ops, Docs, Layout build side and Core side by side. They skip the 12 C and D code-card files that loose-ends owns (D1213-c43c).
2. C-Factory, one PR at a time, after loose-ends lands LE-16, LE-17 and LE-20.
3. The moves one at a time: W1, W2, M-a, J, H, K, with X1, X2 and X5 beside them. Never two lanes on `domains.toml` at once.
4. Control and Jython, alone, and never while the operating flag is set (R3).
5. Close: lowers the F3 ceiling, then the close-out report (criterion 18).

Dropped: T2 to T6, the mutant replay, coverage outside lanes 2 and 4, S1 and S1-P as separate lanes, S2. Held: F4 and X4 (open only if the cuts fall short).

## Cut rules (owner answers, 2026-12-13)

- **D1213-93bd (replaces tests b and c of D1213-bdf7, Fable's rule):** cut a file when nothing reaches it and no living page gives it a reason. A file under 60 days old by its added date and tied to an in-progress project waits for 2027-01-25, unless a recorded decision retired what it served.
- **D1213-fd94 batching:** batch lanes only when they have the same lead, the same review tier and the same domain, share no files with another open PR, and would revert as one. Never batch cuts with new helpers, and never batch ready or gate files with anything else.

- **D1213-d3f4:** keep every test; cut only tests that repeat built values.
- **D1213-8955:** trim them last, with the tests and the coverage proof kept.
- **D1213-826b:** the cut agent runs an off-the-shelf dead-code finder once; its list goes in the PR body and nothing is committed.
- **D1213-06a3:** cut only tests of deleted code; the 1.0 test-to-code ratio is waived for Factory.
- **D1213-4ca2:** the proof is "compare identical and kept test classes intact"; coverage is measured only for Factory (lane 2) and the Control and Jython lane (lane 4).
- **Owner direction (D1213-6568):** the project, the layout and AI keep growing and the tools are to be abstracted and made available. Keep reusable seams. Keep generic engines apart from HART data. Never inline a general tool into HART-specific code to cut lines.
- **D9 plugin trigger, as written:** `make trim-score` lists a Factory folder as a plugin candidate when it changed on at most 4 of the last 28 days and imports nothing of HART but `hartlib.root`. Nothing moves without the owner.
- Every PR body starts "Lane <id> of wiki/projects/repo-trim.md". Lane agents do not edit this page; the lead updates the rows. A guard, hook or `rulings.toml` change takes a high review; each finding goes through finding-verifier.
- No lane deploys, acts on a layout host, publishes to MQTT or pushes to STS (R1, R2, R3). A move changes no behaviour and shows W0 byte-identical.

## Definition of done

Targets confirmed by the owner at the 12-11 replan (Q1 to Q5); `make trim-score` prints each with its value.

1. **Rules.** At most 4 global rows print; no scope glob crosses domains; `make rules` feeds lane briefs.
2. **R31, R48 and R49 dormant** behind their guards.
3. **Agent docs.** Every domain has an `AGENTS.md`; root plus one is under about 800 words.
4. **Tests in place.** No test file imports only another domain's code (imports of Core do not count).
5. **Crossings.** Boundary baseline at most 40 rows, none from a test, none from Control to Layout.
6. **Tests trimmed.** Tests are at most 0.85 × code repo-wide, and 1.0 per domain except Control and Factory (D1213-06a3), or the proven list is empty.
7. **Protection kept.** Compare identical and kept test classes intact (D1213-4ca2); coverage is not lower in lanes 2 and 4.
8. **Code.** Non-test Python at most 155k lines; `hartlib.layout` publishes at most 12 modules; `hartlib.layout` and `hartlib.ops` leave `tools/` (H0, option A: `jmri/lib/hartlayout/`, `ops/lib/hartops/`).
9. **Size.** Files of 700 lines or more at most 14 (from 28), and the code report card score not lower.
10. **Moves.** Every move PR shows the W0 snapshot byte-identical.
11. **Scoreboard.** `make trim-score` prints each criterion with value and target.
12. **Factory size.** The code that existed at F0 is at most 45,000 non-test lines; each tool added since F0 has a reason row in `factory/audit/factory_since_f0.csv`, and the F3 ceiling only moves down.
13. **Factory helpers.** One `git()`, one `main_checkout()` and one PR-list reader per side; one work-state module.
14. **Checks earn their place.** Every `checks.toml` step has a catch in 60 days, names a ruling, or is younger than the window (re-measure 2027-01-25).
15. **Seams.** The seven seam-table files are each at most 600 lines.
16. **Layout scripts.** `jmri/layouts/hart/scripts` holds only Jython and `run_*.sh`; speedmatch is at `jmri/speedmatch`.
17. **Docs by subject.** `docs/data` is gone; every `docs/` folder is in its subject's domain.
18. **Close-out report.** Whoever closes the project publishes a private claude.ai artifact the owner shares, at a high-school level with diagrams: the architecture, before and after, what is good, what would be better, next steps, and the metrics over the project's days as charts. The link goes to the desk and the owner.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| PG | This page on the one-page template; history archived | docs-keeper | | #2520 | Merged |
| G0 | Golden contract: W0 snapshot widened, compared in `make ready` against main's cached snapshot | process-engineer, high review | | #2525 | Merged |
| E0 | Roots and unreached files (read-only) | repo-auditor | | | Done; D1213-b62a answered C (delete none) |
| LC | Lifecycle: R59 floors, retro on a miss, one process card, monthly cadence | process-engineer, high review | | #2523 | Merged |
| G0b | No false golden difference on the LCOS xlsx | process-engineer, high review | | #2536 | Merged |
| P1 | Live progress on long checks in `make ready`, `make test` and coverage runs; the owner previews the log | process-engineer, high review | G0 | | Owner approved (D1213-0fe5); make ready re-running after two test fixes |
| G0c | Golden step reuses unchanged build steps; cache keeps 10 (warm run about 1 to 2 min) | process-engineer, high review | P1 | | Brief ready: `.claude/progress/g0c-brief.md` |
| Site, Ops, Docs, Layout build, Core | Step 1 cut lanes, side by side; skip the 12 C and D files | tool-fixer, schematic-builder | G0 | #2539 | Closed as measured: 6 test lines (C-Site); the rest found nothing past the 60-day test |
| 1b | Owner cuts from the cut report in one PR: parked code to `archive/` (5068), promo videos (31af), Pi upgrade tools archived (d9b9), the 13 dead names (7565), the two login installers (b378), film tests to one smoke test each (3f88) | tool-fixer | step 1 | | Running since 09:48 |
| C-Factory | Step 2, one PR at a time | process-engineer, high review | LE-16, LE-17, LE-20 | | |
| W1, W2 | `domains.toml` paths by subject (D13); `docs/data` to `factory/data/` and Layout's data folder | docs-keeper, data-lane | step 1 | | |
| M-a, J, H, K | Site tests and `film_pace`; CPython tools and speedmatch out of the scripts folder; H1 then H2 (`hartlib.ops`, `hartlib.layout` out of `tools/`); Site reads published, baseline to 40 | tool-fixer | step 2 | | |
| X1, X2, X5 | `cats_panel.py`, then `device_map_staging.py` and `device_map_masts.py`; 700-line files | schematic-builder | beside the moves | #2543 | X1 merged (cats_panel.py 800 to 148, three modules); X2 next |
| Control, Jython | Step 4, alone; coverage proof kept; operating flag clear | tool-fixer | step 3 | | |
| Close | Lower the F3 ceiling; criterion 18's report | lead | all | | |
| S1-Fg, S1-Fh | Factory trim | process-engineer, tool-fixer | | #2514, #2517 | Merged |
| S1-Fd | Shared `check_*.py` entry point | process-engineer | | #2518 | Closed: C12 fell 3 lines |
| F4, X4 | Retire live tools; a second seam pass | | | | Held |
