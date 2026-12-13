# Repo trim (2026-12-11)

Status: active
Lead: repo-trim, since 2026-12-12 20:22

Goal: A smaller repo after platform-modularity: Factory under a falling ceiling, files split at real seams, docs and Layout scripts sorted by subject, and tests cut only where their code is gone. Reusable seams stay.

History before the restart (decisions D1 to D13, finished lane detail, the 12-11 replan, hand-offs, lessons) is in [repo-trim-history](../../archive/history/wiki/projects/repo-trim-history.md). No decision in it is dropped; the plan below replaces its lane order.

## Why

An architecture review at `f7158f4`, after platform-modularity, found:

- Tests outweigh code: 162k test lines against 161k of code; Factory has 65.6k test lines for 42.5k of code.
- Every agent got every ruling (30 of 57 were `scope = "all"`); `make rules` now prints by domain.
- About 26k test lines sat outside the domain they test, and `tools/` still held four domains.
- `hartlib.layout` was published whole (52 modules), and 28 non-test files had 700 lines or more.
- Factory grew about 45 process files in a day (56,658 lines at `d9b7fd7da`); the bar for what existed at F0 is 45,000.

## State (2026-12-13, hand-off at 06:50)

- Restarting under owner answer D1213-6568; overnight run pre-approved by D1213-dec8. Lead "repo-trim" [b97d3a1d] hands off to hart-04 [7cd782] at about 76% context, 08:0x.
- Merged: R1, R2, R3, M1 (Layout), M-b, T1b, T1c, F1a to F1c, F2, F3 (#2412), E1 (#2471), O, OS1, S1-Fa (#2484), S1-Fb (#2439), S1-Fc (#2481), S1-Fe (#2503), SA-0, LE-T (#2493), S1-Fg (#2514), S1-Fh (#2517), PG (#2520, this page), G0 (#2525, golden contract in `make ready`).
- S1-Fd (#2518) is closed: C12 fell 3 lines, against the 300 to 450 estimate.
- LC (#2523, R59 floors per D1213-1e89 and dec8, retro only on a miss, merged process card, monthly cadence): merged.
- **G0b (#2536):** G0's compare had failed some repo-trim PRs that change no outputs (`lcos_signal_manager_config_plan.xlsx` wrote wall-clock core dates). G0b fixes the dates and normalises them in the zip comparator; it merged in place of the gate-off fallback, which was never opened (worktree `g0-gate-off` can go).
- P1 (branch `agent/claude/p1`, worktree `wf_78539b5e-e59-1`, 3 local commits, no PR): its `make ready` was stopped by the golden gate. Re-run it with the body in `pr-body-p1.md`, then a `pr`-lane review. The PR waits for the owner's preview of the "Log preview"; do not land it before the owner says so.
- Owner questions open: D1213-b62a (which tool groups E0 found to delete) and D1213-7550 (the 60-day age test in the cut rules).
- E0 (read-only, done): 84 of 847 non-test code files (15,030 lines) are reached by nothing automatic: 9 unreached, 5 weak-only, 70 test-only. The list is in `.claude/progress/e0-roots.md` (gitignored, main checkout). Owner question D1213-b62a asks which tool groups to delete. Until it is answered, the cut lanes take only files nothing reaches at all.
- Next: step 1 cut lanes (Site, Ops, Docs, Layout build, Core) on `make capacity`, skipping the 12 C and D files.
- **GitHub conflicts on `factory_ceiling.csv`:** it merges cleanly only through the local merge driver, so `make land` stops with "GitHub's answer is stale". In the PR's worktree, `git merge origin/main`, then `make ready PR=N`, then land. G0 and LC both needed this.
- Owner D1213-c873: fixes go; no new checks, hooks, skills or measuring scripts until the clean baseline is tagged.
- Last measures (`make trim-score`): C12 Factory 52,983 after S1-Fe (not re-measured after G0 and LC, which add rows to `factory_ceiling.csv`); F0-scope 49,634 against 45,000; C13 `git()` copies 9 and 1; C15 4 seam files over 600 lines before S1-Fh took `orient.py` under 600 (not re-measured).

## Restart plan (owner D1213-6568, in order)

0. G0 alone with E0, this page rewrite (lane PG) and one lifecycle lane beside it. P1 right after G0, because both edit `ready.py` (D1213-429c).
1. Cut lanes for Site, Ops, Docs, Layout build side and Core side by side. They skip the 12 C and D code-card files that loose-ends owns (D1213-c43c).
2. C-Factory, one PR at a time, after loose-ends lands LE-16, LE-17 and LE-20.
3. The moves one at a time: W1, W2, M-a, J, H, K, with X1, X2 and X5 beside them. Never two lanes on `domains.toml` at once.
4. Control and Jython, alone, and never while the operating flag is set (R3).
5. Close: lowers the F3 ceiling, then the close-out report (criterion 18).

Dropped: T2 to T6, the mutant replay, coverage outside lanes 2 and 4, S1 and S1-P as separate lanes, S2. Held: F4 and X4 (open only if the cuts fall short).

## Cut rules (owner answers, 2026-12-13)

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
| E0 | Roots and unreached files (read-only) | repo-auditor | | | Done; D1213-b62a open |
| LC | Lifecycle: R59 floors, retro on a miss, one process card, monthly cadence | process-engineer, high review | | #2523 | Merged |
| G0b | No false golden difference on the LCOS xlsx | process-engineer, high review | | #2536 | Merged |
| P1 | Live progress on long checks in `make ready`, `make test` and coverage runs; the owner previews the log | process-engineer, high review | G0 | | Built, not pushed; owner previews the log |
| Site, Ops, Docs, Layout build, Core | Step 1 cut lanes, side by side; skip the 12 C and D files | tool-fixer | G0, P1 | | |
| C-Factory | Step 2, one PR at a time | process-engineer, high review | LE-16, LE-17, LE-20 | | |
| W1, W2 | `domains.toml` paths by subject (D13); `docs/data` to `factory/data/` and Layout's data folder | docs-keeper, data-lane | step 1 | | |
| M-a, J, H, K | Site tests and `film_pace`; CPython tools and speedmatch out of the scripts folder; H1 then H2 (`hartlib.ops`, `hartlib.layout` out of `tools/`); Site reads published, baseline to 40 | tool-fixer | step 2 | | |
| X1, X2, X5 | `cats_panel.py`, then `device_map_staging.py` and `device_map_masts.py`; 700-line files | schematic-builder | beside the moves | | |
| Control, Jython | Step 4, alone; coverage proof kept; operating flag clear | tool-fixer | step 3 | | |
| Close | Lower the F3 ceiling; criterion 18's report | lead | all | | |
| S1-Fg, S1-Fh | Factory trim | process-engineer, tool-fixer | | #2514, #2517 | Merged |
| S1-Fd | Shared `check_*.py` entry point | process-engineer | | #2518 | Closed: C12 fell 3 lines |
| F4, X4 | Retire live tools; a second seam pass | | | | Held |
