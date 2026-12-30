# Repo trim (2026-12-11)

Status: done (2026-12-14)

Goal: A smaller repo after platform-modularity: Factory under a falling ceiling, files split at real seams, docs and Layout scripts sorted by subject, and tests cut only where their code is gone. Reusable seams stay.

History before the restart (decisions D1 to D13, finished lane detail, the 12-11 replan, hand-offs, lessons) is in [repo-trim-history](../../archive/history/wiki/projects/repo-trim-history.md). No decision in it is dropped; the plan below replaces its lane order.

## Why

An architecture review at `f7158f4`, after platform-modularity, found:

- Tests outweigh code: 162k test lines against 161k of code; Factory has 65.6k test lines for 42.5k of code.
- Every agent got every ruling (30 of 57 were `scope = "all"`); `make rules` now prints by domain.
- About 26k test lines sat outside the domain they test, and `tools/` still held four domains.
- `hartlib.layout` was published whole (52 modules), and 28 non-test files had 700 lines or more.
- Factory grew about 45 process files in a day (56,658 lines at `d9b7fd7da`); the bar for what existed at F0 is 45,000.

## Closed (2026-12-14)

Close-out report (criterion 18): https://claude.ai/artifact/GZ4mbfUchG3Tkav1qrQT6x, private to the owner. It has the before and after diagrams, the criteria (6 and 8 missed, by owner D1213-e443 and D1213-c048), the phase-2 lines, the #2551 incident and the comparison across the cleanup waves.

- Merged in the last tenure: X2+X5 #2566, HL #2570, G0e #2571, CF1 #2565, CF2 #2573, Step 1b #2574, W1 #2576, W2 #2578. The new report-card areas went to a one-off (U-2579, #2579).
- No manual rescore (owner): the daily ratchet records the scores.
- Phase 2 (owner D1214-30a6): H1 is done; H2 and K are parked, saved, to be revisited with a packaging decision; J, M-a, Control and Jython stay parked.
- Last step: main is tagged `clean-baseline-20261214` after this page lands, and `FLOOR_TAG` points at it in its own PR (high review). The tag lifts the freeze (D1213-c873) and switches on Rework after landing.
- Follow-ups, none a lane yet: the land path refuses a PR the owner holds and stops a land job at hand-over (#2551 incident); a review of `hartlib.layout`'s 51 published modules; repeats per PR as a measure; CF2b (one PR-list reader, the work-state module); slimming the four film and evolution test files Step 1b restored; `without_track_word` has no caller.

## Retro

Agent outcomes: 322 lane PRs closed, 318 merged; first-time share 0.98; 450 guard blocks, 0 false; 36 review findings, 26 confirmed; 1 turn-limit stop (12-11 to 12-14, counted by time).

What worked:

- Lanes that open in draft and land only after triage: CF2's two behaviour changes and W2's three findings were fixed before merge.
- Replacing a blocked approach instead of working around a guard (Step 1b kept `tables.py` unchanged rather than needing the plugin submodule).

What to fix:

- none: a land job outlived its lead and merged a held PR (#2551); rt-lead's hold fix makes the land path refuse held PRs and stop at hand-over.
- Builds per PR (Step 1b ran about 11 `make ready` and 3 CI rounds), measured after the baseline tag from the tighten backlog: none.

## Tighten backlog (owner D1214-fb2a)

Small CI-time and Lean-factory items any agent may pick up, each measured against the `clean-baseline-20261214` numbers in the Closed section. Take one, put its PR number here, strike it when merged.

- Non-standard `sys.path` edits: the 69 the packaging advice lists (the habits count reads 9 non-test files; the advice counts every site, tests included). Replace each with the standard hartlib bootstrap.
- Slow CI shards: the longest jobs in `check.yml`'s shards; split or cache the slowest.
- Factory files nothing reaches: lone Factory scripts from P-11's list; cut or merge.
- Facts in code: a real measure (literals equal to a master key, special cases keyed on one place) once the freeze lifts; the rough count is 1,484.
- From the comparison: PR-list readers (12 to 1, CF2b); `main_checkout()` copies (6); `hartlib.layout`'s 51 published modules (review first).
- Per-domain CI (run only the changed domains' checks): a project, not a lane.

## State (2026-12-13 17:2x, hand-over from le-lead to [95c405])

- **Scope (owner D1213-83c9 A):** the project closes after CF2. What is left, in order: land Step 1b; the G0c ready_tools fix; CF1 beside X2+X5 (on `make capacity`); W1+W2 after 1b; CF2; Close with the criterion 18 report. LE-24 and the rescore interleave as queued. **Phase 2, parked to be re-evaluated (not just deferred):** H1+H2, K1+K2, J, M-a, Control and Jython. J conflicts with the owner's 2026-11-23 row "CPython repo tools in jmri/layouts/hart/scripts/ ... do not propose moving them". The Close report gives each parked lane a one-line value and cost case, so the owner can keep, reshape or drop it.
- **Criteria 6 and 8 stay as written (owner D1213-e443, D1213-c048):** they cannot be met under D1213-06a3 and D1213-b62a, so the Close report records them as missed (tests 1.046 × code against 0.85; non-test Python 173k against 155k).
- Restarted under owner answer D1213-6568. Leads today: rt-lead to 09:39, repo-trim lead to 14:14, le-lead to 17:2x, [95c405] since (owner: hand over early; no new lanes from le-lead).
- Merged: R1, R2, R3, M1 (Layout), M-b, T1b, T1c, F1a to F1c, F2, F3 (#2412), E1 (#2471), O, OS1, S1-Fa (#2484), S1-Fb (#2439), S1-Fc (#2481), S1-Fe (#2503), SA-0, LE-T (#2493), S1-Fg (#2514), S1-Fh (#2517), PG (#2520), G0 (#2525), LC (#2523), G0b (#2536), C-Site (#2539), X1 (#2543).
- **Step 1 closed as measured (owner D1213-7550 A, D1213-b62a C):** 6 test lines cut (C-Site); the other lanes found nothing past the old age test. Verdicts per lane: `.claude/progress/rt-step1/` (gitignored, main checkout).
- **Cut report answers (2026-12-13, D1213 ids below, on spare-1's report https://claude.ai/artifact/WduFrbABi27ha6GWYbEmQD):** they partly supersede D1213-b62a C. Cut: D1213-5068 parked CTC, NX/EX, Dispatcher System and the parked helix-join code leave tests, checks and normal runs and move to `archive/` as reference; D1213-31af the promo videos (a note kept); D1213-d9b9 the Pi upgrade tools leave normal runs, the process archived; D1213-7565 (duplicate 270a) the 13 dead names now; D1213-b378 the portal and mimic login installers (both login agents already removed from the Mac); D1213-4b0f `factory/ci/mutant_sample.py` and its two trim-score rows, in C-Factory. Keep: D1213-7085 the AI dispatcher (in progress); D1213-3f88 the schematic evolution and panel films, with one smoke test each; D1213-42ef the exam and play answers.
- **Step 1b** (one PR, desk-approved batch; now branch `agent/claude/rt-1b-3`, worktree `agent-a081d31b33a6ba314`, waits on G0d): all the cuts above but `mutant_sample.py`. The parked scripts go to `archive/code/parked/`; the parked DATA stays in `jmri/layouts/hart/parked/`, because the boundaries check forbids live code reading `archive/`. Work is on worktree `agent-a873c41e591d368d4` (local branch `agent/claude/rt-1b` is the WIP 4251b8605); its `make ready` (BRANCH=agent/claude/rt-1b-2, body in the lead's scratchpad `rt-1b/body.md`) stopped at the golden compare: the path text in the parked DISPATCHER_GUIDE.md and site-guide.html, `site/ai/control.html`, `site/behind/jmri-additions.html`, `site/library/repository-guide.html` and `site/search-index.json` changed. The gate had no way to accept them; owner D1213-81b2 chose rename normalisation (lane G0d) over an accept list or a looser compare. Left: re-run make ready, then a high review (rulings.toml R13 and R33 scopes changed), make triage, land. Habits' test-count drop (11975 to 11822) is tests of cut code (D1213-06a3).
- **P1** (#2550): merged. Its 7 review nits are a line in `wiki/lessons.md` (desk: no separate PR).
- **G0c** (#2553): merged. Its 1 confirmed review finding is the G0c-fix lane: A skip still takes a heavy slot first, and the skip line prints "golden contract: golden contract: …". The fix is in `ready_tools.py` (a `removeprefix` at about line 139; check `needs_build` before `GOLDEN_GATE`), as its own small ready-file PR (D1213-fd94: ready files are not batched). Measured: a warm www-only change takes 93 s against 338 s cold; a wiki-only PR skips in about 1 s.
- **The golden gate and the pipeline map:** every new or moved file changes the pipeline-map page, so `golden.toml` compares that page by name only (merged in X1; also in P1's branch, identical lines).
- LE-20 (#2547), P1 (#2550) and the loose-ends ready batch (#2554) have merged; C-Factory is unblocked.
- **GitHub conflicts on `factory_ceiling.csv` (retired 2026-12-22; `boundaries_baseline.csv` uses the same driver):** it merges cleanly only through the local merge driver, so `make land` stops with "GitHub's answer is stale". In the PR's worktree, `git merge origin/main`, then `make ready PR=N`, then land.
- Owner D1213-c873: fixes go; no new checks, hooks, skills or measuring scripts until the clean baseline is tagged.
- **Report-card split #2551 (one-off, D1213-7668), held by owner D1213-a792 A:** no rebaseline and no lower point. It lands only when the split cards measure at least 9.723 (Project) and 9.716 (Agent experience) after fixes. Its review nits are fixed and it is kept green. Fixes: the CodeQL highs (#2559, merged; Project about 9.82 once the scan closes them), the two guard false positives (#2560), and lane CC.
- **Lane CC, cause-based fault credit (#2561):** owner D1213-29dc A builds it now (it overrides D1213-8761's timing); a fix to existing measures, so the freeze does not block it. Rules: D1213-031b scores faults, not days: a closed cause costs 0 at once, and the same cause recurring, same day included, is flagged and scores worse. D1213-c526: a delta guard (habits, trim, report-cards) closes only on a proven fix. D1213-acef: a cause with no test stays open until one exists. D1213-0837: findings_confirmed_share is recorded but not scored until it can be rebuilt (200+ verdicts, after the baseline tag); false blocks are rebuilt as "allowed on retry" (the identical command later allowed). The rubric change is its own openly labelled point. Fable projects Agent experience at 9.81 to 9.95 under the split.
- **Hand-over at 17:2x (le-lead to [95c405]).** Merged since 15:2x: #2561 CC, #2562 G0c-fix, #2563 page, #2564 G0d. The subagents below were launched from le-lead's session, so their reports arrive there; le-lead relays each one to the new lead. Their PRs, worktrees and progress notes carry the same state.
  - **CF1 #2565** (`agent/claude/rt-cf1`, worktree `agent-ae9b03deede74ac47`): 631 lines cut, including `mutant_sample.py` and its trim-score rows (D1213-4b0f); high review gave 4 findings, none confirmed. Synced with main and re-running `make ready` (checks on Windows), then `make land` (job log `/private/tmp/claude-501/s/903080898915/scratchpad/land2565.log`). The c6 trim-score row is kept; only its mutant-killer subtraction went (agent unsure whether D1213-4b0f meant the whole row).
  - **X2+X5 #2566** (`agent/claude/rt-x2x5`, schematic-builder): split `device_map_staging.py` and `device_map_masts.py`; review and triage running. Land after the report, with `make sync-main` first.
  - **G0e** (process-engineer, worktree `agent-a47b114da57d78e8e`, no PR yet): the golden check accepts inventory count changes only when they match the PR's own deleted or added files (owner D1213-7af2). Today that is only `site/library/repository-guide.html`, which recounts through the guide's own `counts()`. G0d has merged; G0e syncs, then high review. ETA 18:45.
  - **Step 1b** (`agent/claude/rt-1b-3`, worktree `agent-a081d31b33a6ba314`, tool-fixer, no PR yet): G0d's run showed 4 outputs naming the parked folder as `archive/code/parked/`, but the folder did not move (its data stays). The agent fixed that text in 11 sources (uncommitted until `make ready`). The repo guide's script count, 44 to 43, waits on G0e. When G0e lands, tell the agent; it syncs, runs `make ready`, then a high review (R13 and R33 scopes) and triage. ETA 19:30.
  - **HL** (docs-keeper, no PR yet): D1213-76e1, internal docs name machines as dev, uat and prod, with a glossary; told to leave the parked-path lines in `docs/agent/folder-rules-background.md` alone (1b edits them). ETA 18:30.
  - **CF2** (process-engineer, launched 17:0x): criterion 13, one `git()`, `main_checkout()` and PR-list reader per side, and one work-state module; if it is over about 600 changed lines, `git()` and `main_checkout()` go first and the rest is a second PR. High review. ETA 20:30.
  - **#2551, the report-card split (held, D1213-a792):** synced with CC (`review-2551` worktree, head 0b1707eb7; CC's measures moved under `ax`; new rubric `d31a2b6616e8` kept; report-card tests pass, not yet pushed with `make ready`). Measured: Project 9.842, at least 9.723. Agent experience 9.750 and then 9.650, against 9.716: Shipping and merging 9.90; Housekeeping 9.4 to 9.6, from 2 or 3 worktree leftovers. Plan (desk): when Step 1b opens its PR, `make wt-rm WT=agent-a873c41e591d368d4` (the old 1b; its commits are on `rt-1b-3`). Re-measure with `report_cards_v2.py measure --card ax` twice; if both runs are at least 9.716, `make ready PR=2551` from `review-2551` (body in le-lead's scratchpad `2551-body.md`; add the rubric file), then land. coke-guide-car (rt-lead's, #2567 merged) is being swept.
  - **Next:** W1+W2 after Step 1b lands, then Close: the criterion 18 report, criteria 6 and 8 recorded as missed (D1213-e443, D1213-c048), and one value and cost line for each phase-2 lane.
  - **ETA (17:2x):** CF1 and X2+X5 land by about 18:15; HL about 18:30; G0e about 18:45; Step 1b about 19:30; #2551 after Step 1b's PR, about 19:45; CF2 about 20:30; W1+W2 about 21:30; Close about 23:00.
  - **Lessons:** a subagent cannot check out another branch or write in another worktree. To hand an unpushed lane to a new agent, point the agent's own isolation branch at the lane's commit, and ship with `make ready BRANCH=` under a new name. Estimate on the clock (`date`), not from memory. A land job ran on a PR the owner had held: `make land PR=2551` ran at 17:02 and 17:24, started by a subagent and not the lead, and outlived the hand-over. At 17:51 it marked #2551 ready, armed auto-merge and updated the branch before the D1213-a792 measures were taken. The new lead turned auto-merge off at 17:56 and put the PR back to draft. Only the lead runs `make land`. A fix to the existing land path (for example, refusing a held PR) can go in under the freeze; one that needs a new check waits for the baseline tag.
- **Page PRs (owner D1213-fd94):** one per lead tenure, shipped at hand-over (early only for an owner decision another session must read from main). Lane rows are not edited on their own; orient reads lane state from the PRs' Lane lines.
- Last measures (`make trim-score`): not re-measured since S1-Fe (C12 Factory 52,983; F0-scope 49,634 against 45,000).

## Restart plan (owner D1213-6568, in order)

0. G0 alone with E0, this page rewrite (lane PG) and one lifecycle lane beside it. P1 right after G0, because both edit `ready.py` (D1213-429c).
1. Cut lanes for Site, Ops, Docs, Layout build side and Core side by side. They skip the 12 C and D code-card files that loose-ends owns (D1213-c43c).
2. C-Factory, one PR at a time, after loose-ends lands LE-16, LE-17 and LE-20.
3. The moves one at a time: W1 and W2, with X1, X2 and X5 beside them. Never two lanes on `domains.toml` at once. M-a, J, H and K are phase 2 (D1213-83c9).
4. Control and Jython: phase 2 (D1213-83c9); when run, alone and never while the operating flag is set (R3).
5. Close, after CF2: lowers the F3 ceiling, then the close-out report (criterion 18).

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
2. **R31, R48 and R49 dormant** behind their guards. Later withdrawn by the owner: R49, and R48 (D1221-1919).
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
| P1 | Live progress on long checks in `make ready`, `make test` and coverage runs; the owner previews the log | process-engineer, high review | G0 | #2550 | Merged |
| G0c | Golden step reuses unchanged build steps; cache keeps 10 (warm run about 1 to 2 min) | process-engineer, high review | P1 | #2553 | Merged |
| G0c-fix | A golden skip takes no heavy slot; one "golden contract:" prefix | process-engineer | G0c | #2562 | Merged |
| G0d | Golden compare maps the PR's own git renames old to new before diffing (D1213-81b2) | process-engineer, high review | G0c | #2564 | Merged |
| G0e | Golden check accepts count changes matching the PR's own deleted or added files (D1213-7af2) | process-engineer, high review | G0d | | Running |
| HL | Internal docs: dev, uat and prod labels for machines (D1213-76e1) | docs-keeper | | | Running |
| CF1 | Factory cuts: `mutant_sample.py` (D1213-4b0f), dead code | process-engineer, high review | | #2565 | Landing |
| CF2 | One `git()`, `main_checkout()` and PR-list reader per side; one work-state module | process-engineer, high review | | | Running |
| CC | Cause-based fault credit for report-card measures (D1213-29dc, 031b, c526, acef, 0837) | process-engineer, high review | | #2561 | Merged |
| Site, Ops, Docs, Layout build, Core | Step 1 cut lanes, side by side; skip the 12 C and D files | tool-fixer, schematic-builder | G0 | #2539 | Closed as measured: 6 test lines (C-Site); the rest found nothing past the 60-day test |
| 1b | Owner cuts from the cut report in one PR: parked code to `archive/` (5068), promo videos (31af), Pi upgrade tools archived (d9b9), the 13 dead names (7565), the two login installers (b378), film tests to one smoke test each (3f88) | tool-fixer | step 1, G0d | | Branch `agent/claude/rt-1b-3`; waits on G0d |
| C-Factory | Step 2, one PR at a time | process-engineer, high review | LE-16, LE-17, LE-20 | | |
| W1, W2 | `domains.toml` paths by subject (D13); `docs/data` to `factory/data/` and Layout's data folder | docs-keeper, data-lane | step 1 | | |
| M-a, J, H, K | Site tests and `film_pace`; CPython tools and speedmatch out of the scripts folder; H1 then H2 (`hartlib.ops`, `hartlib.layout` out of `tools/`); Site reads published, baseline to 40 | tool-fixer | step 2 | | Phase 2, parked for re-evaluation (D1213-83c9) |
| X1, X2, X5 | `cats_panel.py`, then `device_map_staging.py` and `device_map_masts.py`; 700-line files | schematic-builder | beside the moves | #2543, #2566 | X1 merged (cats_panel.py 800 to 148, three modules); X2+X5 #2566 in review |
| Control, Jython | Step 4, alone; coverage proof kept; operating flag clear | tool-fixer | step 3 | | Phase 2, parked for re-evaluation (D1213-83c9) |
| Close | Lower the F3 ceiling; criterion 18's report, with a value and cost line per phase-2 lane | lead | CF2 | | |
| S1-Fg, S1-Fh | Factory trim | process-engineer, tool-fixer | | #2514, #2517 | Merged |
| S1-Fd | Shared `check_*.py` entry point | process-engineer | | #2518 | Closed: C12 fell 3 lines |
| F4, X4 | Retire live tools; a second seam pass | | | | Held |
