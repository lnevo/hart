Archived: the report card page as it stood until 2026-12-26, when the nightly script cards replaced what it describes; the current page is [`wiki/report-cards.md`](../../../wiki/report-cards.md).

# Report cards

Five report cards in one place: the project as a whole, the code, the data, the website's UX and the agent experience (owner D1213-7668). Each is a reviewer's judgment resting on the measurements beside it. Recommendations on these cards are kept for the next review; they are not owed work and are not in the Open work list.

The owner monitors the project through these cards and asks for updates when things change or at intervals, to catch slippage (owner, 2026-11-28). The scoring rules are rulings in [`wiki/rulings.toml`](../../../wiki/rulings.toml): when a card gets a new point and the floors, the daily run and re-measures (R64), a rubric change (R64: the cards show the state as measured, no lift, floor or rescale; a change of metric is labelled on the history), and no agent judgement as a metric (R64); the gate is `report_cards_gate.py`, and since 2026-12-22 (owner D1221-e3ce) a PR's floor is the letter each card and area holds on its base (the baseline tag `clean-baseline-20261214` and its numbers, under "Baseline at clean-baseline-20261214", are kept as history). Every score is also kept in [`docs/report-cards/scores.json`](../../../docs/report-cards/scores.json), and the status portal's Work page (www.hartrailroad.com/status/work/, ADR-040 amendment of 2026-11-30) shows each category's latest score, its change and its history within a minute of a merge. The [`dashboard`](../../../.claude/skills/dashboard/SKILL.md) skill ([`report-cards.md`](../../../.claude/skills/dashboard/report-cards.md)) says how to rescore and check for slippage; `factory/agent/report_cards_page.py check` validates the file. The daily portal run records the points ([ratchet](projects/report-card-ratchet.md)); drops accepted are in `docs/report-cards/drops.csv`.

Every card shows its score as a letter with + or -, the number beside it (owner, 2026-11-28). Every card is on the 10-point scale and takes the school percent cutoffs: A+ 9.6, A 9.3, A- 9.0, B+ 8.7, B 8.3, B- 8.0, C+ 7.7, C 7.3, C- 7.0, D+ 6.7, D 6.3, D- 6.0 (A+ and the code card on 10 points: owner, 2026-12-08; R57). A score under the lowest cutoff is F. A file's grade point (4-point) takes the same cutoffs as a share of 4: A+ 3.84, A 3.72, A- 3.6, B+ 3.48, B 3.32, B- 3.2. `factory/agent/report_cards_page.py` holds the cutoffs; the page and the slippage lines take the letter from it.

## Reference: before and through the cleanup waves (not scored)

Measured once on 2026-12-14 with today's measures at seven commits: the tag `pre-cleanup-20261031` (the history point, chosen by the desk), then the last main before each cleanup wave, then main. These are reference points only: they set no floor, add no card point and change no score. A blank (n/p) is a measure that could not exist at that commit. The standard hartlib bootstrap block is boilerplate and is not counted.

| Measure | 10-31 | 11-24 | 11-27 | 12-03 | 12-08 | 12-10 | 12-13 |
|---|---|---|---|---|---|---|---|
| Files that cross a domain boundary | 0 | 39 | 60 | 63 | 103 | 101 | 94 |
| Crossings | 0 | 70 | 106 | 114 | 172 | 172 | 171 |
| Boundary baseline rows | n/p | n/p | n/p | n/p | n/p | 247 | 159 |
| Factory non-test lines (incl. files deleted since) | 0 | 7,302 | 15,896 | 22,227 | 36,911 | 43,701 | 54,719 |
| Railroad code lines (every other domain) | 7,622 | 55,636 | 80,136 | 89,765 | 110,647 | 111,800 | 113,506 |
| Factory / railroad code | 0.0 | 0.10 | 0.18 | 0.23 | 0.33 | 0.38 | 0.48 |
| `git()` wrappers | 0 | 14 | 16 | 19 | 25 | 30 | 13 |
| `main_checkout()` copies | 0 | 4 | 5 | 9 | 11 | 13 | 6 |
| PR-list readers | 0 | 1 | 4 | 5 | 15 | 16 | 12 |
| Copied repo-root finders, not the bootstrap | 115 | 95 | 87 | 109 | 17 | 15 | 4 |
| `sys.path` edits, not the bootstrap | 65 | 94 | 152 | 192 | 21 | 19 | 9 |
| CI run, median minutes (100 runs before) | n/p | 3.3 | 6.7 | 4.4 | 4.5 | 4.7 | 6.5 |
| CI runs per PR branch (same runs) | n/p | 1.66 | 1.42 | 1.39 | 1.62 | 1.43 | 1.83 |
| Clean-merge rate (week) | n/p | n/p | n/p | 94% | 94% | 95% | 94% |
| `hartlib.layout` modules published | n/p | n/p | n/p | n/p | n/p | 51 | 51 |
| String literals equal to a master value (rough, unreviewed) | n/p | 436 | 1,073 | 1,603 | 1,585 | 1,596 | 1,484 |

Commits: 10-31 `e5ab848c4` (tag `pre-cleanup-20261031`), 11-24 `b8c5b922d`, 11-27 `b8ab3694d`, 12-03 `7a799feaf`, 12-08 `bcb4e6f45`, 12-10 `f6b1b7c10`, 12-13 `6a41783bf`. Paths are mapped to today's by git rename detection and today's `domains.toml`; one-source counts use `trim_score.py`'s helper patterns and `check_habits.climbs_and_edits()`; CI covers only the 100 runs before each commit (one to two days); land and merge events begin 11-28 and 11-30.

## Baseline at clean-baseline-20261214

Measured once at the tag `clean-baseline-20261214`, commit `a9b21cf83` (the merge of #2585), with the existing tools (owner D1214-fb2a). Every later project measures its close gain against these numbers. The cards' letters here are also the floors the gate holds.

| Measure | At the tag | How |
|---|---|---|
| CI run, median minutes | 6.65 | `gh run list --workflow check.yml`, the 100 runs before the tag, cancelled runs left out (83 runs), start to last update |
| CI run, mean minutes | 6.83 | the same runs |
| CI runs per PR branch | 1.97 | the same runs: 57 pull request runs on 29 branches |
| Factory non-test Python lines (the Factory ceiling) | 54,966 | `check_factory_ceiling.py` (retired 2026-12-22), the head count |
| Railroad code lines (every other domain) | 113,506 | `trim_score.py` non-test Python lines (168,472) less Factory |
| Factory / railroad code | 0.48 | the two lines above |
| Boundary baseline rows | 155 | rows of `factory/audit/boundaries_baseline.csv` |
| Crossings | 155 | `check_boundaries.py --list` rows |
| Files that cross a domain boundary | 97 | distinct `from` files in the same list |
| `factory_unreached_files` | 0 | `report_cards_v2.py measure`, Lean factory |
| `factory_helper_copies` | 4 | the same |
| `factory_path_edits` | 2 | the same |
| `checks_earning_share` | 1.0 | the same |
| Project overall | A+ 9.635 | Workflow 9.17, Subagents 9.93, Privacy and security 10.00, Reusable seams 7.49, Lean factory 9.25 |
| Agent experience | A 9.589 | Shipping and merging 9.88, Housekeeping 9.80, CI feedback 8.48 |

The cards' window measures cover 2026-12-08 to 2026-12-14. Crossings here are the list's rows, one per pair of file and domain path, so they are not the Reference table's count.

## Project overall

2026-12-22 slippage (run with the UX rescore at `a0b8559bfb61`; this card was not rescored in that run): the same SLIP line as below, `SLIP Project overall: B+ (8.865) on 2026-12-22, A- (9.134) on 2026-12-14 (-0.269; rubric 838782005c6a to 70de4b6678cd; the 5 areas both score: -0.186)`, with the same reason: a rubric change, and with it set aside the five areas still fall by 0.186.

2026-12-22 slippage (run with the data rescore at `e2a86705e8c7`; this card was not rescored in that run): `SLIP Project overall: B+ (8.865) on 2026-12-22, A- (9.134) on 2026-12-14 (-0.269; rubric 838782005c6a to 70de4b6678cd; the 5 areas both score: -0.186)`. Reason: the two points use different rubrics, and with the rubric change set aside the five areas both points score still fall by 0.186. Areas at `e2a86705e8c7`: Workflow 9.18, Subagents 8.93, Privacy and security 10.00, Reusable seams 7.77, Lean factory 8.39, against 9.50, 9.93, 10, 7.49 and 8.75 at `d3026bcb53ac`; Subagents (stops_per_100_launches 7.9), Lean factory (factory_path_edits 7.7) and Workflow (ci_fail_share 8.5) are the drops.

2026-12-21 (v2 at `c45ce2555cc3`, label "rescore", measures `437bb3e69024`, rubric `838782005c6a`): no point. Record measured A, 9.322, below its day value 9.461, so it was shown only (R64 before D1221-e3ce) and the score stayed as it was. Areas: Workflow 9.02, Subagents 8.79, Privacy and security 9.56, Reusable seams 7.79, Lean factory 9.12. Slippage: no SLIP line.

2026-12-14, rubric `838782005c6a` (one-off U-2579b; R64, owner D1214-05f7, D1214-1ee5, D1214-e747). It changes both process cards. The rows below for 12-13 tell how the areas came in.
- Full weight: Reusable seams, Lean factory and CI feedback weigh 1, like the areas they joined (D1214-1ee5); `[options.weights]` is gone from the rubric.
- Lean factory measures waste, not size (D1214-e747): `checks_earning_share` (kept), `factory_unreached_files` (Factory modules no non-test file imports by name, `check_habits.imported_stems`, and no tracked file names by path other than the module, its tests, the two Factory size ledgers and the pipeline map, `git grep`: the small function `report_cards_v2_measures.unreached`, allowed by the owner; the pipeline map, `traced.py` and P-11's list were not used), `factory_helper_copies` (`git()` and `main_checkout()` copies past one in `factory/` and one in `.claude/hooks`, trim_score criterion 13) and `factory_path_edits` (the habits ratchet's path-edit count in `factory/`, which leaves out the standard hartlib line). `factory_f0_scope_over_bar` is still recorded, unscored.
- Built at `d3026bcb53ac` (measures `c0abe53daed4`): Workflow 9.50, Subagents 9.93, Privacy and security 10, Reusable seams 7.49 (155 baseline rows 8.1, 5,453 foreign test lines 6.9), Lean factory 8.75 (all checks with a catch 10; 2 unreached files 8.0, `factory/agent/statusline_context.py`, run from the user-level status line, and `factory/audit/trim_catches.py`, run by hand; 4 helper copies 8.0; 2 path edits 9.0). The card measures 9.134 (A-).
- R64: "A rubric change (a new or changed measure, area or weight) never takes a card below the floor it has earned (A+ today). If the new rubric measures a card lower, the card is recorded at its floor and its past points are rescaled by the same factor, so the curve keeps its shape." The card is recorded at 9.6 with `[options.lift] project = 0.466`, added to the card on every later run (the gate adds it on both sides), and each earlier point is scaled by 0.994509 (9.6 over the series high 9.653). The areas keep their real values. `report_cards_v2.py rescale` refuses any lift other than the exact gap to the floor and names the one to set.

2026-12-13, rubric `47562c2450dc` (Lane RC-A of [repo-trim](../../../wiki/projects/repo-trim.md), decided by the owner through the desk): two new areas, no other area change; the eight retired areas stay retired (D1213-2469).
- Reusable seams: domains meet only at declared boundaries. `boundary_baseline_rows` (the rows of `factory/audit/boundaries_baseline.csv`, 10 at the trim target of 40) and `foreign_test_lines` (lines of test files that import only other domains' code, Core not counted; 10 at 0). Both are `factory/audit/trim_score.py`'s own figures (criteria 5 and 4), read by `report_cards_v2_measures.trim`. The owner named the count of such test files; the scoreboard computes their lines, so the card scores lines.
- Lean factory: tooling grows slower than the project and checks still catch things. `factory_f0_scope_over_bar` (Factory's F0-scope lines over their 45,000 bar, trim_score criterion 12; 10 at the bar). `checks_earning_share` (criterion 14, check steps with a catch in 60 days) is out of the cards from rubric `a58e3ee5b04b` (owner, audit Q10; R64: the project lift is 0.55, so the kept measures `d3026bcb53ac-c0abe53daed4` still score 9.601, A+): the cards measure only the current state; `trim_catches.py` and `trim_factory.py` are kept in `archive/code/` for a recount, and no past score was redone.
- Weights: the three earlier areas weigh 1, the two new ones 0.2 each (`[options.weights.project]`), so the card stays A+. At `432d3805f`: Workflow 9.52, Subagents 9.93, Privacy and security 10, Reusable seams 7.46 (159 rows 8.0, 5,453 lines 6.9), Lean factory 9.40 (ratio 1.06 8.8, 54 of 54 steps 10). The card is 9.653 (A+), from 9.815 under rubric `d31a2b6616e8`; at weight 1 it would be 9.28 (A).
- Rescale, as one labelled change. The owner: "Our score can go wherever it needs to in order to meet an A+, however if we lower the baseline, lower the history to scale so the current score is the top score, that will give us room to improve and the floor doesn't go below A+." Every earlier point of the card is scaled by 0.992801 (9.653 over the series high 9.723) and keeps its first value in `scaled.from` with the rubric that caused it in `scaled.rubric` (D1213-d0cd A); the 2026-12-14 point at 9.653 is the high. `report_cards_v2.py rescale --card <id> --label ...` does it; `verify` checks each scaled point. The ratchet sees no drop (the last point is the new score) and the R59 gate scores both sides with the head's rubric, so no `drops.csv` row is needed; the floor is A+ (9.6).
- Deferred: Rework after landing (Agent experience) needs a new measure, and freeze D1213-c873 blocks new measuring scripts until the clean baseline is tagged.
- The live rubric is `653b0ef05938`: `47562c2450dc` with one comment corrected (the AX value 9.734), the same tables and weights. `rescale` refuses a card whose last point is already under the run's rubric, so a lower run under the same rubric stays a drop (review of #2579).

2026-12-13: Project overall and Agent experience were merged into one Process card that morning (D1213-4854) and split again the same day (owner D1213-7668). Project overall scores Workflow, Subagents, and Privacy and security; Shipping and merging, and Housekeeping are back on Agent experience. The areas the merge retired stay retired, with the reason:
- Knowledge and decisions, Session start: saturated (10 on each of the last three v2 days).
- AI instructions, Instructions: word counts of the same `AGENTS.md` files, so duplicates of each other.
- Verification (`tested_share`, test functions per thousand lines) and Organization (files over 1,000 lines, C and D share): the Code card grades untested modules, size and C and D files.
- Skills and agents, Memory: word counts.

Their measures still run and are kept with each point; no area scores them. The merged card's one point (9.695, rubric `cfb2a3817d5e`, now superseded by `c741c6c60c9e`) was dropped, so each card's series goes on from its last point before the merge. The UX content rubrics stay at ux-6: no new rubric version (D1213-4854).

2026-12-09 (v2 at `08f5693832e5`): A, 9.399, up from 9.305, with the new Privacy and security area at 9.70 (2 open Dependabot alerts).

2026-12-11 (F23, process-followups): Privacy and security also scores open CodeQL alerts (`codeql_high_alerts`, `codeql_other_alerts`) and the passkey sign-in (`passkey_checks_failed`: five single GETs of the public login; `passkey_repo_checks_failed`: greps for secrets in tracked files). A check with no answer leaves the measure out and the card incomplete. The 12-11 point was rebaselined to carry them (9.665 to 9.589, two open high CodeQL alerts).

The scores are a reviewer's judgment, and each one rests on the measurements in the table. Overall: C, 7.5 (2026-10-31, first pass), B-, 8 (2026-10-31, after the gates), B, 8.5 (2026-11-22), A-, 9 (2026-11-27, after the six code-quality waves), A-, 9.2 (2026-12-07 at `05b351e0`, after the process reset, P-L0 to P-L51; the mean of the six areas, 9.17), A-, 9.2 (2026-12-08 at `0956d3fd9`, after the code sweep, S1 to S4; the mean of the six areas, 55.3 / 6 = 9.22).

| Area | 10-31 | 11-22 | 11-27 | 12-07 | 12-08 | Measured on 2026-12-08 at `0956d3fd9` |
|---|---|---|---|---|---|---|
| Knowledge and decisions | 9 | 9 | 9.5 | 9.4 | 9.4 | 39 ADRs (same as 12-07, 40 on 11-27). The computed proposal is kept. |
| AI instructions | 9 | 9 | 9.5 | 9.7 | 9.7 | Root `AGENTS.md` 43 lines and 500 words. The computed proposal is kept. |
| Workflow | 8 | 9 | 9 | 9.2 | 9 | Judged. 2,616 commits and 1,130 merges since 11-27 (513 and 236 since 12-07); 1 real revert (list below). The last 100 runs: 48 passed, 2 failed, 1 cancelled, 49 skipped (0 failed on 12-07). Median green CI run about 4.6 minutes (3.9 on 12-07, 6 on 11-27). Down from 9.2 for the 2 failures and the slower median. 27 lane PRs, all merged, 2 re-landed. |
| Verification | 7 | 8.5 | 9 | 9.3 | 9.5 | 9,722 test functions by the rubric; `git grep -c "def test_"` outside `archive/`, `external/` and `reference/` gives 9,754 in 631 files (8,897 in 529 on 12-07). Code card 9.5 (A, grade point 3.8). 2 failed CI runs in the last 100. The computed proposal is kept. |
| Organization | 8 | 8 | 8.5 | 8.4 | 8.6 | 0 Python files over 1,000 lines (4 on 12-07; the vendored `qrcode.js` is now left out). The computed proposal is kept. |
| Subagents | 6.5 | 7.5 | 8.5 | 9 | 9.1 | Judged. `general-purpose` was 181 of 1,184 chosen launches for 11-27 to 12-08 (15.3%, 16.6% on 12-07, target under 50%), and 469 of 1,472 with skill forks (31.9%). Leaders: `finding-verifier` 624, `general-purpose` 181, `tool-fixer` 132. 17 turn-limit stops in the last 7 days (18 before). Up 0.1 for the lower share and one fewer stop. |

Held back on 2026-12-08:
- Knowledge and decisions, AI instructions, Verification and Organization are scored from the computed proposal (`make report-cards COMMIT=0956d3fd9…`, v1 command, removed); Workflow and Subagents are judged fresh from that day's counts. The proposal's value with the last judgment was 9.23.
- The CI median rests on the 48 green runs of the last 100 (49 were skipped) and runs from createdAt to updatedAt, so it is approximate.
- Why the 2 CI runs failed, why 2 lane PRs were re-landed and the 17 turn-limit stops: looked into after the rescore, in [code-sweep](../../../wiki/projects/code-sweep.md), "Loose ends". Both failures were caught on their PRs; both re-lands are a lane's second PR; no stops since 12-06.
- Workflow: 3 commit subjects match "revert" since 11-27: 1 real revert (`cc7887fd2`), 1 "revert the cancel probe" review commit and 1 TEMPORARY probe commit. The count is a grep of commit subjects. The lane PR counts come from the agent experience proposal.
- The test count of 9,754 is a `git grep` sum and differs from the rubric's 9,722; the score uses the rubric's figure. The 0 files over 1,000 lines was not re-checked by hand, nor were the Python file count and the 11-27 baselines.
- `agent_launch_count.py` (removed on 2026-12-25) read 4,119 transcripts in 5 project folders.
- The "Pages that describe the repo" check from `www/README.md` was not run.
- Slippage: no SLIP line (9.2 against 9.2 on 12-07).

Measured on 2026-12-07 at `05b351e0`:

| Area | 10-31 | 11-22 | 11-27 | 12-07 | Measured on 2026-12-07 at `05b351e0` |
|---|---|---|---|---|---|
| Knowledge and decisions | 9 | 9 | 9.5 | 9.4 | 39 ADRs (40 on 11-27, so one fewer). The computed proposal is kept. |
| AI instructions | 9 | 9 | 9.5 | 9.7 | Root `AGENTS.md` 43 lines and 500 words (65 and 980 on 11-27); 13 skills (8,479 words, the largest 1,329) and 13 named agents. The computed proposal is kept. |
| Workflow | 8 | 9 | 9 | 9.2 | Judged. 2,274 commits, 1,046 merges and 1 revert since 11-27. Median green CI run about 3.9 minutes (6 on 11-27). The last 100 runs: 46 passed, 0 failed, 3 cancelled, 49 skipped, 2 blank. The merge queue is unchanged. 4 of 21 lane PRs were re-landed. Up for faster CI and no failures. |
| Verification | 7 | 8.5 | 9 | 9.3 | 8,897 test functions in 529 test files (about 7,000 in 416 on 11-27); code card 3.479 (B+); 0 failed CI runs in the last 100. The computed proposal is kept. |
| Organization | 8 | 8 | 8.5 | 8.4 | 4 Python files over 1,000 lines (3 on 11-27): `railroad_facts.py` 1,508, `devices.py` 1,305 and a vendored `qrcode.js` at 2,297. 32 C and D files of 656 graded in the code card. The computed proposal is kept. |
| Subagents | 6.5 | 7.5 | 8.5 | 9 | Judged. `general-purpose` was 180 of 1,087 chosen launches for 11-27 to 12-07 (16.6%, 27% before, target under 50%), and 433 of 1,340 with skill forks (32.3%). Leaders: `finding-verifier` 573, `general-purpose` 180, `tool-fixer` 126. 18 turn-limit stops last week held it at 9. |

Held back on 2026-12-07:
- Knowledge and decisions, AI instructions, Verification and Organization are scored from the computed proposal (`make report-cards`, v1 command, removed); Workflow and Subagents are judged from git, `gh` and `agent_launch_count.py` (removed on 2026-12-25).
- The CI median rests on the 46 green runs of the last 100; 49 were skipped.
- Session logs were read only for the launch count. Why 4 PRs were re-landed and the 18 turn-limit stops were not looked into.
- The Python file count, the two largest-file claims and the 11-27 baselines were not re-checked against the old tables.

Held back on 2026-11-27:
- **Verification:** the local `./factory/check.sh` failure in a fresh worktree on the Mac (unit-cats `No module named 'PIL'` under Homebrew Python, and `test_check_stamps`, whose nested audit run runs unit-cats) was one cause: the stamp-audit hook hid Homebrew's sitecustomize. LE-L12 (#1351, [wave-loose-ends](projects/wave-loose-ends.md)) fixed it; both jobs pass in a fresh subagent worktree under Homebrew Python 3.13. The group D split of `signal_coordinator.py` was accepted without a live test.
- **Organization:** the repo keeps growing faster than it gets simpler.
- **Subagents:** the 2026-11-27 rescore is the re-measure: `general-purpose` was 27% of chosen launches (target under 50%), so the 2026-12-05 count is dropped (owner, 2026-11-27).

How to measure again:
- Count commits since the last rescore with `git rev-list --count --since=…` and `--merges`.
- Count test functions with `git grep -c "def test_"`, outside `archive/`, `external/` and `reference/`.
- Get CI outcomes from `gh run list --limit 100`.
- Count the Agent calls sessions chose in the session logs; `agent_launch_count.py` did this until it was removed on 2026-12-25.

## Code quality

2026-12-12 (v2 at `104d139f97fa`, after code-quality-a-plus Q1–Q6): A+, 9.702 (grade point 3.881), 0.159 over 12-11's 9.543. Every penalty row rose, most of all Too many arguments (9.03 to 9.57) and Complexity (9.35 to 9.63). C and D files fell from 24 to 12, and A-range files rose from 688 to 751 of 817. Lowest now: `factory/status/work.py`, `factory/ci/changed_kind.py`, `speedmatch/pom_guard.py` (Q7, on repo-trim's page, covers the speedmatch files and `work.py`).

2026-12-09 (v2 at `08f5693832e5`): A, 9.495 (grade point 3.798), 0.005 under 12-08's 9.5.

Line-weighted average over the graded source files, parked code left out. Owner, 2026-11-27: "leave parked code out of the report card. It shouldn't count against the grade: not in the line-weighted average, not in the C/D counts, not in 'files read'. Show parked files apart (listed, not graded) so they don't vanish from view." Parked means everything under `jmri/layouts/hart/parked/` plus scripts that serve only the parked features (`hartlib.layout.parked.PARKED`: nx, dispatcher, uss), such as `gen_ctc_track_plan.py`, `uss_switch_only_columns.py`, `nx_contract.py`, `reconcile_dispatcher_stations.py` and `ctc_logic_smoke.py`, each confirmed from its callers. A mixed file (`check_bean_comments.py`: live `main()` plus parked USS rules) is graded. Every card brief excludes parked files from the stats and adds a "Parked, not graded" list. Detail per wave, the owner's rulings and the files still at C+ are on [code-quality-wave](projects/code-quality-wave.md); the card with every file is https://claude.ai/artifact/2feCxg41LpAFfoP3e6Z8nE ("After wave 6 (final)").

| | Start (11-26) | Wave 1 | Wave 2 | Wave 3 | Wave 4 | Wave 5 | Wave 6 (11-27) |
|---|---|---|---|---|---|---|---|
| Average, by hand | 2.868 (B-) | 3.039 | 3.130 | 3.197 | 3.224 | 3.260 | 3.301 (B+) |
| Average, automatic grader (the scored series) | 2.815 (B-) | 3.023 | 3.120 | 3.182 | 3.218 | 3.280 | 3.337 (B+) |
| C and D files | 63 | 32 | 15 | 1 | 1 | 2 | 2 |
| A-range files | 8 | 18 | 133 | 157 | 167 | 189 | 200 |
| Files read | 70 | 110 | 469 | 488 | 493 | 515 | 526 |

The final card covers 534 source files and 123,997 lines; the margin over B+ is 117 grade-point-lines. A cleanup must not lower the card: check fix PRs against the grade habits in `AGENTS.md` before merge (copied helpers, dates in comments, `from None`, `sys.exit` in library code), or have the files graded before merge. On 2026-11-27 the loose-ends round took the average from 3.301 to 3.298, and the fixes after it (#1361 pipefail, #1362 deploy gate) ended at 3.297, because each added copied shell blocks, dated text and long history comments and the regrade ran only after the merge. The owner stopped it: "we're backtracking now." The leftovers round regraded at 3.298, a B, 0.002 under B+ (the automatic grader gives 3.349, B+, at both commits). Do not open a fix-the-fix round just to recover grade points without asking the owner first.

No adjustment, by the owner on 2026-12-08: the code score is the automatic grader's number as measured; the +0.051 bias correction used on 12-07 and 12-08 is removed, and nothing is added to or taken off a code score again. The same day the card moved to the 10-point scale: the score is the grade point times 2.5 (3.765 is 9.41, A), and the earlier points were converted the same way, so the climb reads C- (7.04) at the start, B (8.37) at the end of 11-27, B+ (8.73) on 12-07 and A (9.41) on 12-08. The grade points below stay as measured. The series in `scores.json` was moved onto the grader's scale the same day: each point from 11-26 to 11-27 is the grader at the commit graded by hand (`make report-cards CALIBRATE=1`, v1 command, removed; the hand grade stays in the label and in the row above), 12-07 is 3.493 (B+, was 3.44) and 12-08 is 3.765 (A-, was 3.714). On the grader the 11-27 card ends at B+, 3.349, not B.

Rescored again on 2026-12-08: A, 9.5 (grade point 3.798, 9.495), after the code sweep (S1 to S4: files over 1,000 and 800 lines split, C and D files raised, test files split): the grader on the 534 files graded by hand on 11-27, at `0956d3fd9`, over 135,706 lines. Nothing added or taken off. No file was graded by hand.

| Area | 12-08 (`d57132b29`) | 12-08 (`0956d3fd9`) | Measured on 2026-12-08 at `0956d3fd9` |
|---|---|---|---|
| Line-weighted grade over the 534 hand-graded files | 3.765 (9.41) | 3.798 (9.5) | Automatic grader on the same 534 files, 135,706 lines, as measured. Not a hand grade. |
| All graded files, automatic grader (not comparable) | 3.771 (9.43) | 3.8 (9.5) | 731 graded files and 176,175 lines; 632 in the A range; 26 C and D files; 8 parked files listed, not graded. Lowest: `factory/status/work.py` 2.18 (794 lines), `factory/ci/changed_kind.py` 2.75 (547), `speedmatch/pom_guard.py` 2.76 (549), `hart_pub_helpers.py` 2.78 (516), `crop_span.py` 2.79 (437). |

Held back on 2026-12-08 (`0956d3fd9`):
- The score is the grader's number, and no file was graded by hand. All 1,419 measured files came from the grader's cache (none measured fresh). The proposal's code value is the all-files figure; the series value is the 534-file figure below.
- `make report-cards` does not print the 534-file figure. It was computed with a scratch script importing `report_cards.py` (v1, removed on 2026-12-12) over the files graded at `75d10992a`, the last hand-graded commit (551 files, 3.349, matching the series), that still exist at `0956d3fd9`: 534, with 17 deleted or renamed (such as the waybill card files and the stamp audit scripts). No list of the hand-graded files exists in the repo to check the set against.
- Parked, not graded: `ctc_logic_smoke.py`, `ctc_plan_edit.py`, `ctc_plan_icons.py`, `ctc_plan_xml.py`, `gen_ctc_track_plan.py`, `nx_contract.py`, `reconcile_dispatcher_stations.py` and `uss_switch_only_columns.py`, all under `jmri/layouts/hart/scripts/`; 5 were listed earlier the same day, so 3 more are parked now.
- Calibration (`CALIBRATE=1`), for reference only: grader against hand grade 2.815/2.868, 3.023/3.039, 3.120/3.130, 3.182/3.197, 3.218/3.224, 3.280/3.260, 3.337/3.301, 3.349/3.297 and 3.349/3.298. The grader runs 0.05 above the hand grades at the end; nothing is corrected for that.
- The "Pages that describe the repo" check from `www/README.md` was not run.
- Slippage: no SLIP line (9.5 against 9.41 earlier the same day).

Rescored on 2026-12-08: A, 9.41 (grade point 3.765), after the [code-quality-a](projects/code-quality-a.md) project (CQ-L0 to CQ-L9, #1886 to #1922): the grader on the 534 files graded by hand on 11-27, at `d57132b29`. No file was graded by hand. (First published as 3.714, with the bias taken off.)

One scope change, by the owner on 2026-12-08: "Ignore the vendor code." Vendored folders (`vendor/`, `node_modules/`) are not graded, by the size check or the grader (#1886); `www/remote/vendor/qrcode.js` and `nacl-fast.min.js` were the only ones. None of the 534 files is vendored, so the estimate is the same with or without the change; on all graded files it moved the start of the project (`1eb17a777`) from 3.486 to 3.499.

| Area | 12-07 | 12-08 | Measured on 2026-12-08 at `d57132b29` |
|---|---|---|---|
| Line-weighted grade over the 534 hand-graded files | 3.493 (8.73) | 3.765 (9.41) | Automatic grader on the same 534 files, as measured; the 10-point score in brackets. Not a hand grade. |
| All graded files, automatic grader (not comparable) | 3.479 | 3.771 (9.43) | 694 graded files and 172,763 lines; on the new cutoffs 596 files at A- or better and 31 under B- (on the old ones 571 A-range and 7 C and D, 32 on 12-07); 5 parked files listed, not graded; vendored folders left out. Lowest: `infer_block_lengths.py` 2.30, `sts_push.py` 2.58, `speedmatch/analyze.py` 2.58, `sml_events.py` 2.58, `build_device_map.py` 2.60. |

How the fixes were kept real (the project page has the rules): no `noqa`, rubric or ruff rule change; arguments grouped into named domain types and long functions split into named steps; every output byte-identical (panels, approval fingerprints, inventory workbook, JSON checks); every review finding checked by a verifier before any fix. Files run from a copied tree kept their path setup.

Held back on 2026-12-08:
- The grader's number, not a hand grade.
- The margin over A (9.3, grade point 3.72) is 0.11, a grade point of 0.045 or about 6,100 grade-point-lines: a cleanup that lowers the grade can take the card back to A-, so check fix PRs with `python3 factory/agent/report_cards_gate.py` (a `make ready` step) before merge.

Rescored on 2026-12-07: B+, 3.493, on the 534 files graded by hand on 11-27 (the owner chose this series on 2026-12-07 over a new series or a regrade). No file was graded by hand. `make report-cards` (v1 command, removed) graded with `factory/agent/report_cards_rubric.toml`. (First published as 3.44, with the +0.051 bias at `75d10992a` taken off.)

| Area | 11-27 (hand) | 12-07 | Measured on 2026-12-07 |
|---|---|---|---|
| Line-weighted grade over the 534 hand-graded files | 3.298 (grader 3.349) | 3.493 | Automatic grader on the same 534 files, as measured. Not a hand grade. |
| All graded files, automatic grader (not comparable) | | 3.479 | 656 graded files and 167,218 lines at `05b351e0` (657 files, still 3.479, at `793dd77b5`); 460 A-range files, 32 C and D files; 5 parked files listed, not graded. Lowest: `speedmatch/analyze.py` 1.27, `factory/agent/worktrees.py` 1.34, `factory/status/work.py` 1.46, `speedmatch/pom_guard.py` 1.48, `tools/schematic/panel_stamps.py` 1.70. |

Why 3.479 and its 32 C and D files are not set beside 3.298:
- A different set: 656 files against the 534 graded by hand.
- A wider scale: the automatic grader uses more of the low end than the hand grades did, so its 32 C and D files do not compare with the hand count.
- Calibration: against the hand grades its mean absolute error is 0.029, with a +0.051 bias at the last hand-graded commit.

Held back on 2026-12-07:
- The grader's number, not a hand grade; no file was read by hand.

How to measure again:
- `python3 factory/agent/report_cards_v2.py measure` in a checkout of `origin/main`: the automatic grader (`factory/agent/report_cards_code.py`, rubric `factory/agent/report_cards_rubric.toml`) over every graded file, parked files left out. Record the line-weighted average (`code_grade_point`), the graded files, the A-range and the C and D counts. `report_cards_v2.py handcheck` lists sampled files with their grades and penalties.
- The score: the grader's line-weighted average over the 534 files graded by hand on 11-27, taken at the commit measured, times 2.5 for the 10-point scale. Nothing is added or taken off (owner, 2026-12-08; R57).
- The rows under "Line-weighted grade" on the card are not scored. Each penalty row (size, habits, untested modules, long functions, missing type hints, complexity, too many arguments, swallowed exceptions) scores 10 minus 8 times the line-weighted points that penalty costs on the 10-point scale, with the points beside it, so the eight rows average to the score unless a file's grade is held at 0; the count rows are the C and D files, the A-range files and the files graded. A point recorded before a row's measure existed leaves that cell blank.

## Data

2026-12-22 (v2 at `e2a86705e8c7`, label "after the 12-22 timings and panels work (owner rescore 12:38)", measures `0f602923d8ee`, rubric `70de4b6678cd`): no point. Record measured A+, 9.728 with every measure complete, not higher than the last point 9.728 (12-09), so the score stays as it is. Areas: Catalogue 10.00, Sidecars and schemas 9.64, Stable keys 10.00, Drift 10.00, No spreadsheet as an input 9.00. Slippage: no SLIP line.

2026-12-09 (v2 at `08f5693832e5`): A+, 9.728, up from 9.528: live drift is clean on every kind (the STS seed retired, #1986).

The data review of 2026-11-25 set seven priorities for a long-term data plan; [ADR-039](../../../wiki/decisions/ADR-039-data-masters-in-git.md) took them on, and the [data-masters](projects/data-masters.md) lanes did phase 1. Rescored on 2026-11-27 at `c948929a`: about 8 of 10 (B-), against roughly 4 (F) before ADR-039 (the first review gave no number). Rescored on 2026-12-07 at `05b351e0`, after the process reset (P-L0 to P-L51): B, 8.5, a judgment above the 7.4 mean of the seven areas. Rescored on 2026-12-08 at `600adf58`, after data phase 2 ([data-phase2](../../../wiki/projects/data-phase2.md), lanes G1 to G10): B+, 8.7. The mean of the seven areas is 8.7 (61.0 / 7); the card stays on it because the two areas left undone on purpose (6, dropped by the owner on 12-08, and 7) already carry their as-intended 9 in that mean, and drift (4) is part done and still open. Rescored on 2026-12-08 at `afa746da`, after data phase 3 (drift for every kind and the live mode, owner decisions applied, H0 to H7): A-, 9.1, the mean of the seven areas (64.0 / 7 = 9.14). Area 4 (drift) rose from 6 to 9; the other six are unchanged. A first pass scored area 4 at 8 on the belief that `make drift` read only repo snapshots; [`ops/hart-ops/docs/drift.md`](../../../ops/hart-ops/docs/drift.md) documents `make drift LIVE=1`, so area 4 was measured again against the live Pi and STS.

`report_cards_page.py slippage` prints no SLIP line for this card: A- 9.1 against B+ 8.7 (+0.4). No area went down.

| # | Area | 12-08 (`600adf58`) | 12-08 (`afa746da`) | Measured on 2026-12-08 at `afa746da` |
|---|---|---|---|---|
| 1 | A catalogue by kind of record: key, master, copies, outside tools | 9.5 | 9.5 | `factory/data/entities.csv` has 50 kinds (49 at `600adf58`): a new row `STS car code`, and the `STS reference data` row trimmed. Still no `refs` column. |
| 2 | Column sidecars for every master, validated in `check.sh` | 9.5 | 9.5 | 49 tracked `*.columns.csv`, 4 under `archive/` (45 outside). `check_data.py`: 45 of 45 sidecars pass, retired keys 0 problems, 0 changed masters (checked against `afa746da7145`). `check_json.py`: 9 of 9 pass. Every CSV master has a sidecar, including the new `sts_car_codes.csv` and the `sts_locations`, `sts_shipments`, `sts_stations` and `sts_jobs` ones. Only gap: `sts_jmri_ops_settings.json` (a hand restore copy) has no check; `check_json.py` does not name it. |
| 3 | Stable keys, assigned once, not tied to row order or public names | 9.5 | 9.5 | Every kind has a key; the `retired_keys.csv` check passes with 0 problems. Key assignment not audited in depth. |
| 4 | Drift reports: repo masters against STS, Operations Pro and JMRI | 6 | 9 | `make drift LIVE=1 ALL=1`, operating flag clear: the Pi's DecoderPro and Operations Pro rosters and the live STS (locations, shipments, stations, jobs) each show 0 missing, 0 not in master and 0 field differences; counts in the held-back list below. The live STS car side was not compared. Without `LIVE=1` the same 10 kinds read the repo copies, also 0 drift. The JSON snapshots (commodities, car codes, settings) are not checked. |
| 5 | No spreadsheet as an input | 8.5 | 8.5 | `git grep` for `load_workbook\|read_excel` outside archive and tests: `docs/wiring/scripts/node_grid_svg.py` (counts, a drawing input) and `docs/wiring/scripts/write_inventory.py:752` (reads back its own output, does not count); this page also matches as text. One counting reader, unchanged. |
| 6 | A read-only SQLite built from the masters | 9 | 9 | No builder. The owner dropped it on 2026-12-08 ([data-phase2](../../../wiki/projects/data-phase2.md)), so it is scored as intended, as at `600adf58`. The project page was not read again. |
| 7 | A database as master only when several people edit at once | 9 | 9 | No database, as intended. `check_json.py` has schemas for the JSON files the portal edits. The `serve_portal.py` save check was not read. |

Beyond the seven: the DecoderPro roster became a repo master (N8, #1220), and the places and devices follow-ups merged (N1, #1216).

Held back on 2026-12-08 at `afa746da`:
- The proposal file `proposed-afa746da7145.json` has measurements only (50 kinds, 49 sidecars) and no proposed data scores, so every area score is a judgment. Area 4 moved from 6 to 9 on the wider drift coverage and the live run; the live STS car side was not compared (the seed did not load in the worktree).
- The live run copied, read-only into a temporary folder, the Pi's DecoderPro roster (17 locos) and Operations Pro rosters (engines 17, cars 109, trains 6, industries 6, spots 18), and the live STS snapshot (locations 116, shipments 72, stations 10, jobs 5). The STS car side did not load because the `external/sts-helpers` submodule is not checked out in the worktree; the STS holds no locos. `git status` stayed clean.
- Sidecar and schema coverage per master was checked by reading the `master` column of `entities.csv` against `git ls-files` and `check_json.py` by hand; no tool reports it.
- Key stability (3), the `serve_portal.py` save check (7) and the JSON masters' contents were not audited in depth. Live state was compared for area 4 only.
- Area 6 rests on the owner's 12-08 ruling as recorded on this page.
- The measurements were taken on a checkout at `origin/main` `afa746da7`; `git status` stayed clean. The reviewer's progress file was not written (a read-only run). The "Pages that describe the repo" check from `www/README.md` was not run.

The table at `600adf58`, 12-07 against 12-08:

| # | Area | 12-07 | 12-08 | Measured on 2026-12-08 at `600adf58` |
|---|---|---|---|---|
| 1 | A catalogue by kind of record: key, master, copies, outside tools | 9.5 | 9.5 | `factory/data/entities.csv` has 49 kinds (47 on 12-07). Columns: `kind`, `key`, `master`, `copies`, `outside_tools`, `wins_in_session`. There is no `refs` column, so rows with a refs value could not be counted. |
| 2 | Column sidecars for every master, validated in `check.sh` | 9 | 9.5 | 48 tracked `*.columns.csv` (44), 4 of them under `archive/`; `check_data.py` passes 44 of 44, retired keys 0 problems. Every CSV master in `entities.csv` has a sidecar: `masts.csv` and `HART_CC_Waybill_Inventory.csv` now do; `devices_field.csv` and `devices_generated.csv` share `devices.columns.csv`. JSON masters: `crew.json` by `crew_schema.py`, `check_json.py` 9 of 9. Only gap: `sts_jmri_ops_settings.json`, a restore-backup copy, has no check. |
| 3 | Stable keys, assigned once, not tied to row order or public names | 9.5 | 9.5 | A key for every kind in `entities.csv`. New since 12-07: `factory/data/retired_keys.csv` with a check in `check_data.py` (history checked against `600adf582d8b`, 0 changed masters) and `node_id` keys for `lcos_nodes`. Key assignment not re-audited in depth. |
| 4 | Drift reports: repo masters against STS, Operations Pro and JMRI | 4 | 6 | `make drift` (`ops/hart-ops/card_pipeline/drift.py`, `ops/hart-ops/docs/drift.md`, `tests/test_drift.py`): locos against the DecoderPro roster and Operations Pro engines, cars against the merged and Operations Pro car rosters, read-only. It reads repo snapshots, not live STS, Operations Pro or JMRI. Nothing for STS, trains, industries or waybills. |
| 5 | No spreadsheet as an input | 8.5 | 8.5 | One counting reader outside archive and tests, as on 12-07: `docs/wiring/scripts/node_grid_svg.py` reads the owner's grid workbook (a drawing input). `write_inventory.py` reads back only its own output (line 752), which does not count. |
| 6 | A read-only SQLite built from the masters | 3 | 9 | No builder in the tree (`sqlite3` in `tools` is only `crew_call_backup.sh`). The owner dropped the SQLite on 2026-12-08 ([data-phase2](../../../wiki/projects/data-phase2.md)), so it is no longer a gap to close. Scored 9, as area 7 is, because it is not done by decision. |
| 7 | A database as master only when several people edit at once | 9 | 9 | No database, as intended. `check_json.py` now has schemas for `gallery.json`, `invites.json` and others behind the portal edit API (G5, #1898). The portal's save check itself was not read. |

Held back on 2026-12-08 at `600adf58`:
- The proposal file for `600adf582d8b` had measurements only (49 kinds, 48 sidecars) and no proposed data scores, so every area score is a judgment from the measurements above.
- `entities.csv` has no `refs` column, so the refs count was not made.
- Each master was checked for a sidecar or schema by hand, reading the `master` column against `git ls-files` and the names in `check_json.py`.
- Key stability (3), the `serve_portal.py` save check (7) and the JSON masters' contents were not audited in depth. No drift or outside-tool state was checked against the live hosts.
- The 48 sidecars include the four under `archive/`; without them the count is 44, which matches `check_data.py`.

Held back on 2026-12-07:
- `check_data.py` ran in a checkout 3 commits behind `05b351e0`; `git diff` showed no change to the checker, `docs/data` or the sidecars.
- Key stability (3) and the `serve_portal.py` edit API (7) were not re-audited; the JSON masters were not re-verified. Drift or SQLite work outside the tree was not looked for.
- The 8.5 is a judgment above the 7.4 mean of the areas.

Held back on 2026-11-27 (the four sidecars are done since):
- Masters with no sidecar, so a bad row fails no check: the car master `ops/hart-ops/data/image_metadata.csv`, `wiring.csv`, `schematic/lcos_nodes.csv` and `schematic/sheets.csv`.
- Phase 2 has not started. The checks prove the masters agree with each other, not with what STS, Operations Pro and JMRI hold, which is where a session's data goes wrong.

If the data card is revisited, in this order:
1. Drift for the JSON snapshots (commodities, car codes, settings), and a live run that compares the STS car side (from a checkout with `external/sts-helpers`).
2. A check for `sts_jmri_ops_settings.json`.
3. An in-depth audit of key assignment and of the portal's save check.

How to measure again:
- Rows in `factory/data/entities.csv`; sidecars with `git ls-files '*.columns.csv'` (count those under `archive/` apart).
- `python3 factory/repo/check_data.py` and `python3 factory/repo/check_json.py`.
- Spreadsheet readers with `git grep -l -E 'load_workbook|read_excel' -- ':!archive' ':!*test*'`; a reader that only compares its own output (`write_inventory.py --check`) does not count.
- Each `entities.csv` master checked for a sidecar or a schema check.
- `make drift` for what the drift reports cover.

## Website UX

2026-12-22 (v2 at `a0b8559bfb61`, ux-6, label "after the /ai/ contrast, one-wording facts and speed page deploys (owner order 12:52)", measures `43966da54995`, rubric `70de4b6678cd`; `make ux-measure` of `a0b8559bfb61`, 94 pages): A+, 9.714, down from 9.85.

| Area | 11 Dec | 12 Dec | 22 Dec | Measured at a0b8559bf |
|------|--------|--------|--------|-----------------------|
| Navigation and wayfinding | 10.0 | 10.0 | 10.0 | ux_navigation 10 (10.0) |
| Layout and readability | 10.0 | 9.5 | 9.5 | ux_layout 9.5 (9.5) |
| Mobile | 9.5 | 10.0 | 10.0 | ux_mobile 10 (10.0) |
| Accessibility | 9.0 | 9.5 | 10.0 | ux_accessibility 10 (10.0) |
| Clarity for a first-time reader | 9.5 | 10.0 | 10.0 | ux_clarity 10 (10.0) |
| Consistency across pages | 10.0 | 10.0 | 10.0 | ux_consistency 10 (10.0) |
| Weight and speed | 9.5 | 9.5 | 9.5 | ux_weight 9.5 (9.5) |
| Links and errors | 9.5 | 10.0 | 10.0 | ux_links 10 (10.0) |
| Facts sourced | 9.12 | 10.0 | 8.76 | content_answered_share 86.5% (8.8) |
| Value to readers | 8.83 | 10.0 | 9.38 | audience_answered_share 93.8% (9.4) |

From the measure file: Layout 9.5 (2 of 94 pages overflow at 375 px: /library/neville-island-coke-cement-chemical-history.html at 627 px, /library/pohc-line-industries.html at 518 px); Mobile 10 (0 of 2401 tap targets fail); Accessibility 10 (0 of 94 pages fail; the /ai/ contrast fault of 12-12 is gone); Weight and speed 9.5 (7 pages load more after scroll: /behind/, /behind/layout-docs.html, /briefing/, /build/, /library/schematic-maps-article.html, /operators/cards/, /photos/); Facts sourced 8.76 (126 of 127 facts on every page, 109.8 by source tier; visitor-ho-scale: text not on /); Value to readers 9.38 (15 of 16 questions; visitor-what lacks visitor-ho-scale). Held back: axe could not decide some contrast checks (bgGradient 10736, bgOverlap 1006, elmPartiallyObscured 69, elmPartiallyObscuring 8, imgNode 486, nonBmp 15, pseudoContent 335, shortTextContent 398); median reading ease 65.6; parked and external_refused both empty; no page was viewed by eye, so anything no rule measures went unchecked. Slippage: `SLIP Website UX: A+ (9.714) on 2026-12-22, A+ (9.85) on 2026-12-12 (-0.136; rubric 36df57e3d194 to 70de4b6678cd; the 10 areas both score: -0.136)`. Reason: Facts sourced fell 10 to 8.76 and Value to readers 10 to 9.38, both from the one missing visitor-ho-scale text on / and the source-tier weighting; Accessibility rose 9.5 to 10.

2026-12-12 (v2 at `3491b32c0d4c`, ux-5, label "UF-R ux-5 rescore"; `make ux-measure` of `e22e5eaad452`, 94 pages): A+, 9.85, up from 9.645. Areas: Navigation 10, Layout 9.5 (2 of 94 pages overflow at 375 px: /library/neville-island-coke-cement-chemical-history.html at 627 px, /library/pohc-line-industries.html at 518 px), Mobile 10 (0 of 2400 tap targets fail), Accessibility 9.5 (1 of 94 pages: /ai/, contrast 3.87:1 under 4.5:1 at 375 px on text[x="90"]), Clarity 10, Consistency 10, Weight and speed 9.5 (7 pages load more after scroll: /behind/, /behind/layout-docs.html, /briefing/, /build/, /library/schematic-maps-article.html, /operators/cards/, /photos/), Links 10, Facts sourced 10 (125 of 125 facts sourced and on every page) and Value to readers 10 (16 of 16 questions with every fact present). `ux_content_answers.csv` is unchanged: no question was judged, the script scored both content areas. Held back: axe could not decide some contrast checks (bgGradient 10715, bgOverlap 1008, elmPartiallyObscured 69, elmPartiallyObscuring 8, imgNode 486, nonBmp 15, pseudoContent 332, shortTextContent 396; of 12962 decided, 3 failed; undecided: colour not rgb 16, covered 15, logotype 36); no page was viewed by eye, so anything no rule measures went unchecked. The run was on this Mac with LOCAL=1. Slippage: no SLIP line.

2026-12-12 (v2 at `d43b04a62063`, ux-2, label "rescore"; `make ux-measure` of `84351646b46c`): A+, 9.645, up from 9.595. Areas: Navigation 10, Layout 10, Mobile 10 (0 of 2483 tap targets fail), Accessibility 9.5 (1 of 98 pages fail: /ai/, dark theme contrast 2.9:1 under 4.5:1 at 375 px on text[x="90"]), Clarity 10, Consistency 10, Weight and speed 9.5 (7 pages load more after scroll: /behind/, /behind/layout-docs.html, /briefing/, /build/, /library/schematic-maps-article.html, /operators/cards/, /photos/), Links 9.5 (1 page: 2 redirects on /library/neville-island-coke-cement-chemical-history.html), Facts sourced 8.49 (17 ids all answered, share 14/17 = 0.824; fixed 6, confirmed 5, partly 6: pohc-2000, csx-ple-date, masts-98, shenango-dates, pov-island, ap-hosted) and Value to readers 8.83 (16 questions, 12 yes and 4 partly: visitor-era, visitor-size, crew-jobs, historian-sources). The recorded point reads `ux_content_answers.csv`, whose rows are unchanged, so the script's Facts sourced is 9.12 where the reviewer's hand count is 8.49 (it answered masts-98 and ap-hosted partly and the CSV says confirmed). Held back: axe could not decide some contrast checks (bgGradient 10859, bgOverlap 1011, elmPartiallyObscured 66, elmPartiallyObscuring 8, imgNode 488, nonBmp 17, pseudoContent 333, shortTextContent 398); external links that answered 403 (sec.gov and tiktok.com among them) were not counted as unreached; no page was viewed by eye; pages were read as static HTML (22 live pages, GET only). Sources not opened: the RailAmerica 2000 annual report, STB FD 33994, STB/ICC FD 32055, the 1923 Pittsburgh Plan note, any source for Shenango's 1962 purchase, ICC Reports vol. 130 p. 657. Not on the checklist: /railroads/ states 6 Dec 1996 as the PIR sale date where the STB notice gives only the intended closing; both pages say Ohio Central renamed PIR where the RRB shows a merger into a new Ohio corporation on 9 Feb 2001; NYCSHS gives 1993 for CSX's purchase of the P&LE; 6.07 miles of P&OV track in 1919 against 2.04 miles in 1923 are different measures the page does not separate; the home, about and briefing pages list Aristech as a customer through 2016 where the island history says Sunoco bought it on 1 Jan 2001; tables-file.html was not checked against the hartops split. Slippage: no SLIP line.

2026-12-12 (v2 at `1266af00f298`, ux-2, label "rescore"; `make ux-measure` of `926510a80b35`): A, 9.595, up from 9.495. Areas: Navigation 10, Layout 10, Mobile 10 (0 of 2467 tap targets fail), Accessibility 9 (14 of 98 pages fail contrast, mostly SVG drawings: /build/files/main-level-plywood-cut-plan.html 7, /library/pipeline-map.html 5, /library/lcos-sheets.html 2, and the .brand logotype on /about/ and /behind/tables-file.html at 375 px), Clarity 10, Consistency 10, Weight and speed 9.5 (7 pages load more after scroll: /behind/, /behind/layout-docs.html, /briefing/, /build/, /library/schematic-maps-article.html, /operators/cards/, /photos/), Links 9.5 (1 page: 2 redirects on /library/neville-island-coke-cement-chemical-history.html), Facts sourced 9.12 (17 ids all answered; partly: pohc-2000, csx-ple-date, pov-island) and Value to readers 8.83 by the script (16 questions, 12 yes and 4 partly: visitor-era, visitor-size, crew-jobs, historian-sources; the reviewer's hand count was 14/16 = 0.875, 8.75). Held back: axe could not decide some contrast checks (bgGradient 10686, bgOverlap 1194, elmPartiallyObscured 89, imgNode 506, pseudoContent 333, shortTextContent 406, and others); ten external links refused with 403 were not judged (nepis.epa.gov x2, loc.gov, sec.gov x6, tiktok.com); no page was viewed by eye; pages were read as static HTML. Sources not opened: the RailAmerica 2000 annual report, STB FD 33994, STB/ICC FD 32055, the 1923 Pittsburgh Plan note. Slippage: no SLIP line.

2026-12-11 (v2 at `d47e8aa2ce8a`, ux-2, label "rescore"): A, 9.495, up from 9.195. Areas: Navigation 10, Layout 10, Mobile 9.5 (2 of 2467 tap targets fail, `a#back` on /library/pipeline-map.html), Accessibility 9 (18 of 98 pages fail contrast at 375 px, mostly in SVG drawings and the crew chips on /crew/ck1/ and /crew/d749/), Clarity 9.5 (/library/pipeline-map.html has no prose before its first h2), Consistency 10, Weight and speed 9.5 (8 pages load more after scroll, /crew/d749/ LCP 2620 ms), Links 9.5 (7 pages: external 404s on github.com ctc files, a 400 on railroad.net, redirects), Facts sourced 9.12 and Value to readers 8.83 (16 questions, 12 yes and 4 partly: visitor-era, visitor-size, crew-jobs, historian-sources). Held back: axe could not decide some contrast checks (bgGradient 10717, bgOverlap 1061, elmPartiallyObscured 89, pseudoContent 333, shortTextContent 407, and others); ten external links refused with 403 were not judged (nepis.epa.gov x2, loc.gov, sec.gov x6, tiktok.com); no page was viewed by eye; the run went to the Windows box. The reviewer read the facts by hand and judged Facts sourced at 14.0 of 17 (8.2), partly on pcy-purchase, pir-1996, pohc-2000, csx-ple-date, shenango-dates and pov-island; the script's 9.12 reads `ux_content_answers.csv`, where pcy-purchase is fixed and pir-1996 and shenango-dates are confirmed, so the two differ until those rows are changed. Slippage: no SLIP line.

2026-12-11 (v2 at `d3f676a7d004`, ux-2): A-, 9.195, up from 9.125. Content and value is now two areas from `factory/agent/ux_content_answers.csv` (UC-L4): Facts sourced 9.12 (17 ids, 0.912) and Value to readers 8.83 (16 reader questions, 12 yes and 4 partly: visitor-era, visitor-size, crew-jobs, historian-sources). Layout fell 10 to 9.5 (/library/pittsburgh-ohio-valley-railway.html is 386 px wide at 375 px) and Accessibility rose 8.5 to 9. Held back: no page looked at by eye or on a real phone; ten external links refused with 403 and were not scored; the question answers were judged from the static HTML.

Earlier, 2026-12-09 (v2 at `08f5693832e5`, ux-2): A-, 9.125, up from the scaled 9.07: Links 9.5 after the alt text (#1995).

From 2026-12-09 the card is scored with the stricter rubric ux-2 (`factory/agent/ux_rubric_2.toml`), and every earlier point in `scores.json` is scaled by 0.9478, the ux-2 card (9.070) over the ux-1 card (9.570) of one full run, so the chart reads on one scale. The scores below are as first scored, before scaling.

Scores: D+, 6.813 (2026-11-28, first formal pass at `8515ccc7`), C-, 7.25 (2026-11-28, after the [UX round](projects/ux-round.md), live at `5c392d9f`), C, 7.611 (2026-11-28, after part 2, live at `2f3c6cce`, nine areas), C+, 7.833 (2026-11-28, after the [follow-ups](projects/followups-handoff.md), live at `50a8b5ea`, colour contrast measured for the first time; each higher same-day score adds a point on the chart), C+, 7.7 measured (2026-12-07 on the live site, after the process reset, P-L0 to P-L53: three slices and a content pass; not published, the card stays 7.8), B-, 8.0 (2026-12-07, after the scores uplift, S-L1 to S-L17, live at `be7cb45a`: three slices of 15, 33 and 62 pages and a content pass; published), A, 9.444 (2026-12-07, after [UX eight](../../../wiki/projects/ux-eight.md), U-L0 to U-L13, at `9df3a8b9`: `make ux-measure` on the 98 pages and the content checklist; published), A, 9.556 (2026-12-07, after the UX follow-ups, F-L2 #1872 and F-L3 #1873, at `2c0171a8`: `make ux-measure` on the 98 pages, page measurements from its cache and links checked again, and the content checklist; published). Up to the uplift, three `site-reviewer` agents with the UX lens split the site into navigation and hubs, the railroad content pages, and the crew and behind-the-scenes pages; each slice scored eight areas. Since UX eight, `make ux-measure` scores those eight areas by fixed rules. Content and value was a ninth area, scored once for the whole site per audience (owner, 2026-11-28). Since lane UC-L4 of [UX content](../../../wiki/projects/ux-content.md) it is two areas, Facts sourced and Value to readers, both from one content pass. The card is the mean of the ten, each area rounded to a half.

| Area | 12-07 after the uplift | 12-07 after UX eight | 12-07 after the UX follow-ups | Measured on 2026-12-07 at `2c0171a8`, after the UX follow-ups (F-L2 #1872, F-L3 #1873) |
|---|---|---|---|---|
| Navigation and wayfinding | 8 | 10 | 10 | 0 of 98 pages fail. |
| Layout and readability | 8.5 | 10 | 10 | 0 of 98 pages fail. |
| Mobile | 7 | 10 | 10 | 0 of 2465 tap targets fail on 0 of 98 pages. |
| Accessibility | 8.5 | 10 | 10 | 0 of 98 pages fail. |
| Clarity for a first-time reader | 7.5 | 9 | 10 | 0 of 98 pages fail; behind/wiring and library/pipeline-map, which failed with JS off at UX eight, now pass. |
| Consistency across pages | 9 | 10 | 10 | 0 of 98 pages fail. |
| Weight and speed | 7 | 8 | 8 | 7 of 98 pages over 500 KB after scroll: /behind/ 863 KB (284 KB on arrival), /behind/layout-docs.html 1538 KB (126), /briefing/ 584 KB (320), /build/ 916 KB (236), /library/schematic-maps-article.html 895 KB (224), /operators/cards/ 535 KB (324), /photos/ 1043 KB (400). |
| Links and errors | 9 | 10 | 10 | 0 of 98 pages fail. |
| Content and value | 7.5 | 8 | 8 | Checklist `factory/agent/ux_content.toml`: 4 of 4 conflicts fixed, so 0 between pages. Claims: 5 of 9 confirmed, 2 partly (pohc-2000, csx-ple-date), 2 not found (shenango-dates, pov-island). Visitor 8.5, crew 8.5, model railroader 8, historian 7.5; mean 8.1, rounded to a half. [Detail](#website-ux-content-checklist-at-2c0171a8). |

The mean of the nine is 9.556 (86 / 9), A, up from 9.444 (A). `report_cards_page.py slippage` prints no SLIP line for this card. Clarity rose 9 to 10 because F-L2 gave behind/wiring and library/pipeline-map a JS-off copy; every other area is unchanged.

Held back on 2026-12-07 after the UX follow-ups:
- `make ux-measure` ran locally (capacity had 6 light slots free) and printed "pages from the cache; links checked again": the page measurements were reused from its cache and only links were rechecked. No page was looked at by hand, so nothing outside the script's rules was checked. Nothing on a real phone or with a screen reader.
- axe could not decide these contrast checks (contrast_incomplete): bgGradient 10645, bgOverlap 1079, elmPartiallyObscured 92, elmPartiallyObscuring 7, imgNode 589, nonBmp 17, pseudoContent 333, shortTextContent 742.
- Content and value: external sources opened were the Wikipedia raw text for P&LE, PIR and POHC only; the Shenango Coke Works and Neville Island Wikipedia pages returned an error or nothing. govinfo, STB, ICC, nycshs.org, the RailAmerica report, the DTE 8-K, the Beaver County Times, EPA and the Tumblr blog were not fetched. Live checks were GET only; /, /briefing/ and the ap pages are filled partly by script, so their claims were read from www/ source and the live HTML; no page was rendered. Pages read: /, /briefing/ (data/briefing.json), /railroads/, the two library articles, pittsburgh-ohio-valley-railway, behind/signals, behind/jmri-additions, ai/control, ap/index, ap/log and ap/opsig; the rest of the site was not swept. The 'Pages that describe the repo' check, `share_cards.py check`, `check_ai_speak.py` and the full site-reviewer finding report were not run.
- Not on the checklist: (1) behind/signals.html line 112 says 69 source masts with 177 routes between them; tables.xml holds 69 signalmastlogic entries with 168 destinations, and ai/control.html says 168 pairs (a candidate checklist claim, 'sml-pairs'). behind/jmri-additions says 68 sources and 167 destinations for the planned set, a different measure that invites the same confusion. (2) The /railroads/ P&LE card is headed 1879-1992 while Wikipedia gives 1992 in the lead and 1993 for the CSX purchase; the library row '1991-92' is the same open point as csx-ple-date. (3) chartiers-valley-railroads.html line 148 shows '1892-93' for the PC&Y half purchase beside the 26 May 1892 row; the page explains the 1893 as local history, but a reader may count it as a second date. (4) The ap/log hosted total 18 is attendees, not hours; an earlier card note read it as 18 hours.

The 12-07 table after UX eight (`make ux-measure` at `9df3a8b9`):

| Area | 12-07 after the uplift | 12-07 after UX eight | Measured on 2026-12-07 at `9df3a8b9`, after UX eight (U-L0 to U-L13) |
|---|---|---|---|
| Navigation and wayfinding | 8 | 10 | 0 of 98 pages fail. |
| Layout and readability | 8.5 | 10 | 0 of 98 pages fail. |
| Mobile | 7 | 10 | 0 of 2465 tap targets fail on 0 of 98 pages. |
| Accessibility | 8.5 | 10 | 0 of 98 pages fail. |
| Clarity for a first-time reader | 7.5 | 9 | 2 of 98 pages fail: /behind/wiring.html (595 characters with JS off beside 'Needs JavaScript'); /library/pipeline-map.html (332 characters with JS off). |
| Consistency across pages | 9 | 10 | 0 of 98 pages fail. |
| Weight and speed | 7 | 8 | 7 of 98 pages over 500 KB after scroll: /behind/ 863 KB (284 KB on arrival), /behind/layout-docs.html 1538 KB (126), /briefing/ 584 KB (320), /build/ 916 KB (236), /library/schematic-maps-article.html 895 KB (224), /operators/cards/ 535 KB (324), /photos/ 1047 KB (404). |
| Links and errors | 9 | 10 | 0 of 98 pages fail. |
| Content and value | 7.5 | 8 | Checklist `factory/agent/ux_content.toml`: 4 of 4 conflicts fixed, so 0 between pages. Claims: 5 of 9 confirmed, 2 partly (pohc-2000, csx-ple-date), 2 not found (shenango-dates, pov-island). Visitor 8.5, crew 8.5, model railroader 8, historian 7.5. [Detail](#website-ux-content-checklist-2026-12-07). |

The mean of the nine is 9.4 (85 / 9), A, up from 8.0 (B-). `report_cards_page.py slippage` prints no SLIP line for this card. Part of the rise is a change of measure: the eight areas were judged by three reviewer slices at the uplift and by the fixed rules of `make ux-measure` (`factory/agent/ux_rubric.toml`) now. Content and value rose 7.5 to 8 because all four date conflicts are fixed on the live pages.

Held back on 2026-12-07 after UX eight:
- `make capacity CAN=light` said go, so `make ux-measure` ran locally; it exited 0. No page was looked at by hand, so nothing outside the script's rules was checked. Nothing on a real phone or with a screen reader.
- axe could not decide these contrast checks (contrast_incomplete): bgGradient 10650, bgOverlap 1058, elmPartiallyObscured 87, elmPartiallyObscuring 7, imgNode 590, nonBmp 17, pseudoContent 333, shortTextContent 739.
- Content and value: nycshs.org (403), the RailAmerica 2000 report, the DTE 8-K, the Beaver County Times and EPA were not opened; claim answers rest on Wikipedia, the Federal Register and the ICC valuation page. The pages read for the checklist were /, /briefing/, /railroads/, the two library articles, behind/signals, behind/jmri-additions, ai/control, ap/index, ap/log and ap/opsig; pages off the checklist were not swept. The 'Pages that describe the repo' check and `share_cards.py check` were not run. `check_ai_speak.py`: 50 files clean, 3 warnings, on www/exam/index.html.
- Not on the checklist: the /railroads/ P&LE row is headed 'by 1879-1992' and the CSX step '1992-', while the same page says CSX took over in 1991 and Sept 1992 (minor; the CSX year is not settled by a primary source).

The 12-07 table after the uplift (three site-reviewer slices):

| Area | 11-28 | 12-07 morning | 12-07 after the uplift | Measured on 2026-12-07 on the live site at `be7cb45a`, after the scores uplift (S-L1 to S-L17) |
|---|---|---|---|---|
| Navigation and wayfinding | 8 | 7.5 | 8 | Slices 8, 8, 7.5. 0 broken internal links in slice 1. Pages with 4 or more h2s and no jump list: about and sitemap (slice 1); coke-making-in-beehive-ovens, /docs/ and the publication standards (slice 2); exam/run, the ap/ pages, ai/clinic and 2 lumber cut lists (slice 3). [Detail](#website-ux-measured-on-2026-12-07-after-the-uplift). |
| Layout and readability | 8 | 8 | 8.5 | Slices 8.5, 8.5, 8.5. 0 pages overflow at 375 px in any slice (device emulation); lcos-sheets and /crew/ck1/, which overflowed that morning, now fit. [Detail](#website-ux-measured-on-2026-12-07-after-the-uplift). |
| Mobile | 7 | 6.5 | 7 | Slices 7.5, 6.5, 7. Tap targets under 40 px at 375 px: 91 on 6 of 15 pages (76 on /sitemap/); 381 of 2,111 on 22 of 33 pages (pipeline-map 169); 233 of 2,787 on 57 of 62 pages, mostly the Home logo link, footer links, Back links and crew-sheet print boxes. [Detail](#website-ux-measured-on-2026-12-07-after-the-uplift). |
| Accessibility | 8 | 8 | 8.5 | Slices 9, 7.5, 9. axe-core: 0 violations on all pages of all three slices. Slice 2 could not decide contrast (body gradient). Tablists answer the arrow keys; every scroller is reachable except the 3 on library/pipeline-map (tabindex -1). [Detail](#website-ux-measured-on-2026-12-07-after-the-uplift). |
| Clarity for a first-time reader | 7 | 7 | 7.5 | Slices 8, 7, 7.5. With JS off, /photos/ galleries are empty; lcos-differences, lcos-sheets and opspro-showcase-guide show only a loading line; layout shows no map; pipeline-map only toolbar labels. briefing/ now has a noscript copy of the primer; the crew/maps sheets are thinnest. [Detail](#website-ux-measured-on-2026-12-07-after-the-uplift). |
| Consistency across pages | 8 | 8.5 | 9 | Slices 9, 9, 8.5. Description, viewport, lang and one h1 on every slice page; the 9 files with no description are stubs and noindex pages outside the slices. Page chrome is the same on every page. [Detail](#website-ux-measured-on-2026-12-07-after-the-uplift). |
| Weight and speed | 7.5 | 7 | 7 | Slices 7, 6.5, 7.5. Over 1 MB: /photos/ 10.8 to 11.07 MB, /build/ 3.57 MB, schematic-maps-article 1.79 MB, behind/panel-evolution 3.56 MB (0.57 MB of images). Median 160 KB in slice 3. Each slice summed bytes its own way. [Detail](#website-ux-measured-on-2026-12-07-after-the-uplift). |
| Links and errors | 9 | 9 | 9 | Slices 9.5, 9, 9. 352 and 470 internal targets with HEAD, 0 real non-200; all 62 slice 3 pages and their sub-resources load with no status of 400 or more. /build/ links to a #top with no id. External links not checked. [Detail](#website-ux-measured-on-2026-12-07-after-the-uplift). |
| Content and value | 8 | 8 | 7.5 | Visitor 7, crew 8.5, model railroader 8, historian 6.5. 4 conflicts between pages (5 that morning), led by POHC 'assembled in 1996' against December 2000. 9 claims checked: 4 confirmed, 2 partly, 1 contradicted, 2 not found. [Detail](#website-ux-measured-on-2026-12-07-after-the-uplift). |

The mean of the nine is 8.0 (72 / 9), B-, up from the published 7.8 (C+) and the morning's unpublished 7.7. `report_cards_page.py slippage` prints no SLIP line for this card. Layout, Accessibility, Consistency, Navigation, Mobile and Clarity each rose half a point or more on the morning; Content and value fell 8 to 7.5 on four date conflicts between pages (POHC assembled in 1996 against December 2000, the layout's 1996 setting interchanging with POHC, the CSX purchase of the P&LE, the PC&Y step's end year). Slice 1 covers 15 pages, slice 2 33 and slice 3 62; the slice scores are in each cell.

Held back on 2026-12-07 after the uplift:
- Nothing was checked on a real phone or with a screen reader. Dark mode, hover and focus states were not measured. External links were not checked.
- Slice 1 ran axe at 1280 px only; slice 2 also ran it at 1280 px and could not decide colour contrast (axe returns it incomplete on all 33 pages because of the body gradient; a run with the gradient flattened gave false failures and was discarded); slice 3 ran it at 375 px and sampled the contrast incompletes on three pages only.
- Tap targets: each slice used its own rule for 'outside running text' (a link inside a p, li, td, dd, blockquote or figcaption with more than 25 or 30 other characters is skipped). Slices 1 and 2 count height under 40 px; slice 3 counts height or width under 40 px. A stricter or looser rule changes the count, mostly on /sitemap/ (76 of slice 1's 91).
- Weight: slice 1 summed Content-Length of the images loaded after a scroll-through at 375 px (CSS, JS, fonts and HTML left out); slice 2 summed HTML plus img tags only; slice 3 summed CDP transfer sizes in one run per page with no throttling. panel-evolution's other 3 MB were not identified. Timing was not measured.
- Keyboard: slice 1 ran tablists only and checked scrollers for tabindex or a focusable child; slice 2 used 250 Tab presses per page on pages with a tablist or scroller and no arrow keys; slice 3 stopped its Tab sweep at 250 presses and tested tablists with ArrowRight and End only. The hidden second tablist on /photos/ was skipped.
- Jump lists were read from class and aria-label patterns (slice 3 a class-name regex), so the counts may be off. Slice 1 checked links with HEAD on the pages' own internal anchors only; slice 3 did not crawl internal anchors.
- JS-off was read from the static HTML text with scripts and styles stripped, not rendered with JS disabled; slice 3 read noscript content by hand on briefing, wiring and crew/maps/barn.
- Slice 2 is 33 pages (the 32 named plus /docs/html/ standards). Slice 3 is 62 pages: the build/files list names four cut sheets but git tracks one, so three came from the live sitemap.xml; operators/room was left out. Chrome headless waited 4.5 s per page in slice 2, so slow JS content may be missed. All runs were from one Mac on a home connection.
- Content and value is sampled: about 9 claims on about 20 content pages, read from the JSON behind most pages rather than the rendered DOM. The P&OV facts rest on a Tumblr blog that was not fetched; the Shenango dates were not confirmed (the one Wikipedia page tried is silent); PIR and POHC dates were checked against one Wikipedia page, not the STB notices the site cites. The 'Pages that describe the repo' check was not run. `share_cards.py check` reported all 81 page cards present, without listing which pages still show the site card. Prose for the crew, model-railroader and first-time audiences was read only on the home, briefing, history and library pages.
- Slice 1's own mean was 8.31 (66.5 / 8); the card's areas are each slice set's judgment, rounded to a half.

### Website UX content checklist at 2c0171a8

Each id of `factory/agent/ux_content.toml` answered against the live pages and www/ source at `2c0171a8`.

- Conflicts, 4 of 4 fixed. pohc-1996: library/chartiers-valley-railroads.html says PIR was bought Dec 1996, sold Dec 2000 and renamed POHC; the Neville Island page says PIR 1996-2000, POHC from December 2000; the Wikipedia PIR page gives 1996-2000 and POHC as successor. era: / says 'between December 2000 and 2016'; the Neville Island page 'December 2000-2016'; /briefing/ and data/briefing.json state no start year. csx-ple: /railroads/ and the library article both say part in 1991, the rest Sept 1992. pcy-years: the /railroads/ card shows 1881-1892; the article gives 26 May 1892 for the P&LE half purchase.
- Confirmed: bo-1934 (Wikipedia P&LE: B&O trackage rights over the P&LE from McKeesport to New Castle in 1934). bo-route (the site says McKeesport-New Castle on the P&LE; the McKees Rocks Ohio River main the page also names is a different CSX line). pir-1996 (the page cites the Federal Register of 27 Dec 1996, STB FD 33308/33309; Wikipedia PIR gives 1996; the govinfo notice was not opened this time). masts-98 (tables.xml: 69 SignalHead masts and 29 Virtual; behind/signals, ai/control and the behind/jmri-additions planned-masts marker state 98). sessions (ap/log: 34 sessions and 108 hours on other layouts, 4 hosted sessions with 18 attendees; ap/index says 108 hours; ap/opsig gives no count).
- Partly: pohc-2000 (Wikipedia says POHC took over from RailAmerica in 2000; the month rests on the cited RailAmerica 2000 annual report, not retrieved). csx-ple-date (Wikipedia P&LE gives 1992 in the lead and 1993 for the purchase; the site's 1991 and Sept 1992 rest on a Wikipedia CSX-predecessors list that was not opened; no STB or ICC record found).
- Not found: shenango-dates (the page cites EPA, a DTE 8-K and the Beaver County Times, none retrieved; the 1962 purchase and the 6 Jan 2016 closure stay unverified). pov-island (2.04 miles in 1923 and 'one of only two island railroads' rest on a Tumblr blog and a linked article; no ICC valuation report or published history found that says either).
- Per audience: first-time visitor 8.5 (home and briefing agree on the era); crew member 8.5 (briefing, signals, control and AP counts agree with tables.xml); model railroader 8 (mast and SML counts agree except the signals route count, held back above); local historian 7.5 (no date conflicts left, 2 claims partly and 2 not found). Mean 8.1, area score 8.

### Website UX content checklist, 2026-12-07

Each id of `factory/agent/ux_content.toml` answered against the live pages and www/ source.

- Conflicts, 4 of 4 fixed. pohc-1996: library/chartiers-valley-railroads.html now says PIR began Dec 1996 and Ohio Central bought it Dec 2000, renamed POHC. era: / says 'between December 2000 and 2016'; the Neville Island library page says 'December 2000-2016' and PIR 1996-2000; /briefing/ states no start year. csx-ple: the library article and /railroads/ both say part in 1991, the rest Sept 1992. pcy-years: /railroads/ shows PC&Y 1881-1892, ending 26 May 1892 with the P&LE half-purchase.
- Confirmed: bo-1934 (Wikipedia P&LE, 1934 trackage rights McKeesport to New Castle; the NYCSHS page returned 403). bo-route (the site says McKeesport-New Castle; that P&LE line runs through McKees Rocks). pir-1996 (Federal Register 27 Dec 1996, STB FD 33308, transaction 6 Dec 1996). masts-98 (tables.xml: 69 SignalHead masts and 29 Virtual; behind/signals, behind/jmri-additions and ai/control state 98). sessions (ap/log and ap/opsig: 4 hosted sessions, 34 sessions and 108 hours on other layouts; ap/index agrees on 34 and 108 and gives no hosted count).
- Partly: pohc-2000 (the STB notice covers 1996; Dec 2000 rests on the cited RailAmerica 2000 annual report, not retrieved). csx-ple-date (Wikipedia P&LE gives 1992 in the lead and a 1993 lease of Three Rivers; the site's 1991 and Sept 1992 come from a Wikipedia CSX-predecessors list that was not opened; no ICC or STB record found).
- Not found: shenango-dates (the page cites EPA, a DTE 8-K and the Beaver County Times, none retrieved; Wikipedia has no Shenango page). pov-island (the div11-mcr-nmra.info P&OV ICC valuation gives 11.2 miles built 1900-02, 6.07 miles after 1916, commandeered 20 Sep 1918, returned 1 Jul 1919; it does not give 2.04 miles in 1923 or 'one of only two island railroads').
- Per audience: first-time visitor 8.5 (home and briefing clear, era consistent); crew member 8.5 (briefing, primer and counts agree); model railroader 8; local historian 7.5 (the four conflicts fixed, 2 claims partly and 2 not found).

### Website UX measured on 2026-12-07 after the uplift

- Navigation and wayfinding: Slice 1 (8): JS off (live HTML): all 15 pages carry the six-link menu in a noscript block and a skip link plus main#main. Breadcrumbs are drawn by script, so none show with JS off. 352 unique internal link targets on the 15 pages, 0 broken. Of the 5 pages with 4 or more h2s (about, behind, articles, sitemap, crew), 3 have a jump list; /about/ (5 h2s in main) and /sitemap/ (7) have none. Slice 2 (8): 33 live pages. 3 pages with 4 or more h2s have no in-page jump list: library/coke-making-in-beehive-ovens (5 h2s), /docs/ (6) and the publication standards page (9). /build/ links to #top, which has no id (browsers still scroll to the top). The other 30 pages have jump lists or fewer than 4 h2s. Slice 3 (7.5): 62 live pages (59 listed plus 3 build/files sheets found in sitemap.xml). 62 of 62 have one h1, a skip link and the primary nav. 7 pages with 4 or more h2s show no jump-list class by a crude class-name match: exam/run, ap/ hub, ap/log, ap/opsig, ai/clinic (13 h2s), and 2 lumber cut lists. Back links are present, but this was not clicked through.
- Layout and readability: Slice 1 (8.5): Overflow at 375 px, headless Chrome with device emulation (isMobile, DPR 2) after scrolling the page to load lazy images: 0 of 15 pages have a document wider than 375 px, and 0 elements poke out unclipped. Four scrollers (layout map, roster table, helix table, photos album bar) sit inside their own clipped container; the two table scrollers carry tabindex=0, role=region and an aria-label. Slice 2 (8.5): Device emulation at 375 px (Emulation.setDeviceMetricsOverride, mobile true, headless Chrome 158, not an iframe): 0 of 33 pages overflow horizontally. lcos-sheets overflowed at 478 px on 12-07 and now fits. Wide tables and code blocks scroll inside their own scrollers. The contrast half of readability could not be decided (see held_back). Slice 3 (8.5): 0 of 62 pages overflow at 375 px (Chrome 'new' headless, device emulation with isMobile and DPR 2; not an iframe). scrollWidth equalled clientWidth on every page. /crew/ck1/ no longer overflows. Largest static page text is fine, but this measure says nothing about line length or type size.
- Mobile: Slice 1 (7.5): Tap targets under 40 px high at 375 px (links, buttons, tabs and summaries outside running text): 91 on 6 of 15 pages. /sitemap/ 76 (list links 24 px high), /behind/ 7 (Back to top 64x19, YouTube 49x19), /operators/ 3 (Back to top 19 px), /about/ 2 (Industries and Articles, 22 px), /build/ 2 (YouTube, Back to top 19 px), /history/ 1 (All articles, 24 px). The other 9 pages have none. No horizontal overflow on any page. Slice 2 (6.5): At 375 px, 381 of 2,111 visible links, buttons and tabs outside running text are under 40 px high (274 under 32 px), on 22 of 33 pages. The worst are library/pipeline-map 169 of 224, lcos-differences 31 of 40, lcos-sheets 22 of 40, opspro-showcase-guide 20 of 203, voices-of-the-pov 18 of 126, how-it-was-built-article 17 of 44, repository-guide 16 of 43 and neville-island 15 of 53. Counting width as well, helix has 48 of 68 under 40 px wide. Slice 3 (7): At 375 px, 233 of 2,787 links, buttons and tabs outside running text are under 40 px in either dimension (8%), on 57 of 62 pages (mean 3.8 per page). Worst pages: briefing 16, exam/answers 15, play/answers 14, behind/layout-docs 12, ai/speed-runs 12. The repeated offenders are the 24x40 Home logo link on 52 pages, 34 px footer and related links, 19 px Back links, and 24 px print checkboxes on the crew sheets. Nothing was tested on a real phone.
- Accessibility: Slice 1 (9): axe-core 4.x (WCAG 2 A and AA tags, colour contrast included) at 1280 px on the 15 live pages: 0 violations, 0 nodes, in every rule. Keyboard (Playwright keyboard, which sends CDP Input key events) on the 3 visible tablists (/build/ one, /photos/ one visible plus one hidden that was skipped): ArrowRight moves to the next tab, End goes to the last, Home to the first, on all 3. Table scrollers: 0 without keyboard access. Slice 2 (7.5): axe-core 4.10.2 (wcag2a, wcag2aa) on 33 live pages at 1280 px: 0 violations, 0 nodes. Colour-contrast came back incomplete on every page because of the body gradient (bgGradient and bgOverlap), so contrast is not counted. Incomplete results also include th-has-data-cells on helix and aria-prohibited-attr on layout. Keyboard, with CDP Tab key events: every table scroller and tablist on a visible page was reached, except the 3 scrollers on library/pipeline-map (tabindex -1, no focusable child, 0 of 3 reached). The second tablist on /railroads/ and one on /photos/ has no layout box and was not reached. Slice 3 (9): axe-core 4.14.1, wcag2a and wcag2aa rules including color-contrast, run on all 62 live pages at 375 px: 0 violations on 0 pages. 12 pages have 61 horizontal scrollers; every one is focusable and has a label or role. All 3 tablists (exam, behind/wiring, behind/tables-file) respond to ArrowRight and End. tables-file hides its tablist at 375 px and shows a labelled select instead, so I tested the arrow keys at 1200 px. Sample incompletes: color-contrast needs review on 88 nodes (tables-file), 16 (exam) and 14 (wiring).
- Clarity for a first-time reader: Slice 1 (8): JS off, live HTML read: the page text and menu are present on all 15 pages (180 to 5,090 words; the home hero and welcome line show). The home page has one h2 and four section links. /layout/ shows its prose and a noscript note pointing to the system schematic PDF, and its map is inlined. /photos/ and /build/ show 3 and 1 static images (the rest load by script) and /photos/ shows only three tab headings, so with JS off its galleries are empty. /layout/ opens with Digicon, CP and CATS, which the page glosses in its own intro. Slice 2 (7): With JS off (live HTML read), 4 pages show no content. lcos-differences (704 characters) and lcos-sheets (641) say 'This page needs JavaScript. Loading…'. opspro-showcase-guide (571) says 'Loading the walkthrough…'. layout (815) shows no map. library/pipeline-map shows only its toolbar labels. The other 28 pages read in full, with article text from 1,307 to 39,609 characters. Slice 3 (7.5): JS-off read of the live HTML of 62 pages. briefing/ now carries a noscript copy of the whole primer; the page without noscript shows 209 characters. behind/wiring shows 374 characters plus a 'Needs JavaScript' notice with four links to pages carrying the same data. The thinnest pages are the crew/maps sheets (barn 706, west-yard 749, shenango 799 characters), which show a table and a drawing link but little prose. All 62 pages ship a noscript block.
- Consistency across pages: Slice 1 (9): Pages without a description (git grep -L on www/*.html, leaving out scripts/ and docs/html/): 9 files in the repo, none of the 15 slice pages (they are stubs and noindex pages: docs/view, fleet, gallery, google verification, industries, library, operators/room, remote, remote/admin). On the live slice pages: description, viewport, lang=en, exactly one h1, skip link and main#main on 15 of 15. Jump lists are the one gap (about and sitemap). Slice 2 (9): The live HTML of all 33 pages has a description, title, viewport, lang, canonical, og:image and exactly one h1, and every img has an alt attribute. `git grep -L 'name="description"'` on www/*.html (scripts/ and docs/html/ left out) lists no page in this slice. It lists docs/view.html and library/index.html, which are outside it, and other stubs. Slice 3 (8.5): git grep -L 'name="description"' over www/*.html (leaving out scripts/ and docs/html/) finds 9 files, all outside this slice (docs/view, fleet, gallery, google verification, industries, library hub, operators/room, remote and remote/admin). Of the 59 listed slice pages plus 3 sheets, 0 lack a description, a viewport, html lang or exactly one h1. Page chrome (skip link, nav, footer) is the same on every page. Title and heading style was not compared.
- Weight and speed: Slice 1 (7): Live GET and HEAD, image bytes summed per page from the images the page loaded at 375 px after scrolling (344 unique images, all 200): /photos/ 261 images, 10.8 MB; /build/ 64, 3.57 MB; /behind/ 37, 0.96 MB; all other pages 0 to 0.33 MB. 2 of 15 pages are over 1 MB (photos, build). HTML gzipped 2 to 24 KB; first byte about 70 ms on every page. Slice 2 (6.5): HTML plus image bytes per page, from GET and HEAD (HTML source img tags only, no CSS or JS). Over 1 MB: photos 11.07 MB (258 images, 7.3 MB on 12-07) and schematic-maps-article 1.79 MB (74 images). Between 0.65 and 0.83 MB: coraopolis-record-opinion 0.82, pipeline-map 0.74 (743 KB of HTML), railroads 0.72, sts-operations-article 0.68 and roadbed 0.66. Every page returned 200. Slice 3 (7.5): Live transfer per page from Chrome CDP (GET, cache off, summed encodedDataLength; images summed separately). 1 page over 1 MB: behind/panel-evolution 3.56 MB (0.57 MB images; the other 3 MB I did not break down). 2 pages over 500 KB: crew/maps/archive 0.54 MB and panel-evolution. Median 160 KB; the next heaviest are ai/clinic 0.43 MB, briefing 0.36 MB and the crew/maps/archive sheets 0.36 MB. Timing was not measured.
- Links and errors: Slice 1 (9.5): HEAD (redirects followed) on 352 unique internal targets taken from the 15 live pages' anchors (fragments dropped): 352 returned 200, 0 non-200. All 15 slice pages return 200. 344 image URLs also returned 200. External links were not checked. Slice 2 (9): 470 unique internal targets from the 33 pages, checked with HEAD: 0 real non-200. The 10 hits that returned 404 are JS string-template fragments inside inline scripts that my regex picked up. The /build/ #top anchor has no matching id. A thumbnail with a narrow no-break space in its name returns 200 once percent-encoded. Slice 3 (9): All 62 pages return 200 and every sub-resource (script, style, image) loads: 0 requests with a status of 400 or more. Internal anchor links were not crawled, and external links were not checked.
- Content and value: One site-wide read of the live site and www/ source, scored per audience. First-time visitor 7: the home page is clear, but its era claim conflicts with the POHC history. Crew member 8.5: the briefing and primer are consistent, and the signals and sessions counts agree across pages (98 masts on behind/signals, behind/jmri-additions and ai/control; 4 hosted sessions and 18 hours on ap/log, ap/opsig and ap/index). Model railroader 8. Local historian 6.5: the date conflicts below. Conflicts between pages: 4, down from 5. (1) POHC start: library/chartiers-valley-railroads.html says POHC was 'assembled in 1996', but the same page's Dec 1996 row is PIR, and neville-island-coke-cement-chemical-history.html says POHC from December 2000. Wikipedia gives PIR 1996-2000 and POHC 2000, so the 1996 POHC wording is wrong. (2) The home page and data/briefing.json set the layout 1996-2016 with the P&CV interchanging with POHC, but POHC did not exist until Dec 2000. (3) CSX bought the P&LE in '1991-92' on chartiers-lineage.json and the Chartiers article; the Wikipedia P&LE page says 1992 in the lead and 1993 in the body, and does not mention 1991. (4) chartiers-lineage.json labels the PC&Y step '1881-1892' but its 'to' field is 1891. Claims checked against sources: 9. Confirmed 4: B&O 1934 trackage rights, PIR 1996, the 98-mast count, the session counts. Partly 2: B&O 'ran over it' (Wikipedia says McKeesport-New Castle, not the McKees Rocks Ohio River main) and the CSX date. Contradicted 1: POHC 1996. Not found 2: Shenango 1962 purchase and Jan 2016 coke closure (Wikipedia Neville Island is silent), and the P&OV '2.04 mi in 1923' and 'one of only two island railroads' (sourced to the Tumblr blog, which I did not check). check_ai_speak.py: 50 files clean, 3 warnings, all on exam/index.html lines 76, 188 and 217. The 'Pages that describe the repo' check and the share card check were not run for this area.

The morning's 12-07 table (before the uplift):

| Area | 11-28 | 12-07 | Measured on 2026-12-07 on the live site (98 pages, GET and HEAD only) |
|---|---|---|---|
| Navigation and wayfinding | 8 | 7.5 | Slices 8, 8 and 7. Slice 3, measured for the first time (held at 7.5 on 11-28), has 11 pages with 4 or more h2s and no jump list: behind/bridge, layout-docs, panel-evolution and signals; crew/, maps/east-end and maps/south-yard; the three guides; operators/cards. |
| Layout and readability | 8 | 8 | 2 of 98 pages overflow at 375 px (headless Chrome, device emulation): `/crew/ck1/` 741 px and `library/lcos-sheets.html` 478 px. The two pages that overflowed on 11-28 are fixed. |
| Mobile | 7 | 6.5 | Tap targets under 32 px: plants 149 of 167 and the layout map 149 of 166. Counted more strictly than on 11-28 (every link, button and tab outside running text). |
| Accessibility | 8 | 8 | axe-core 4.14.1 on all 98 pages: 17 pages, 124 nodes, 7 rules, none critical. Unfocusable scrollers on 0 pages (17 on 11-28); colour contrast on 4 pages, 67 nodes, mostly `library/lcos-differences` and `lcos-sheets` (12 pages). |
| Clarity for a first-time reader | 7 | 7 | With JS off, photos and roster now show text. Still thin: briefing 55 characters, sitemap 115, behind/wiring 228, layout 696. crew/ now glosses its codes in the lede. |
| Consistency across pages | 8 | 8.5 | Description, viewport, lang and one h1 on every page; the 9 files with no description are redirect or noindex stubs. |
| Weight and speed | 7.5 | 7 | 4 pages over 1 MB (6 on 11-28): photos 7.3 MB, layout-docs 2.6 MB, clinic 1.1 MB, schematic-maps-article 1.1 MB. |
| Links and errors | 9 | 9 | About 2,786 internal targets on the 98 pages, 0 non-200. External links not checked. |
| Content and value | 8 | 8 | Per audience: first-time visitor 7.5, crew 8.5, model railroader 8, local historian 8. 5 conflicts between pages (7 on 11-28); of 9 claims checked against sources, 6 confirmed, 1 partly, 2 not found. |

The mean of the nine is 7.72, so 7.7. SLIP: 7.8 to 7.7. Not published on the card: on 2026-12-07 the owner chose to publish only scores that improved, so the portal keeps 7.8 until the drops are fixed. Mobile fell on a stricter tap-target count and Navigation on slice 3's first real measurement, so most of the drop is a stricter look; Weight fell because 4 pages are still over 1 MB under a full per-page sum.

Held back on 2026-12-07 (morning):
- Nothing was checked on a real phone or with a screen reader.
- Contrast in dark mode and on hover or focus was not measured.
- External links were not checked.
- 35 of the 98 pages are in no slice (the ai/ pages, ap, exam, play, briefing, docs, build/files and ten library articles); only the site-wide measures (axe-core, 375 px, weight, links, descriptions) covered them.

The 11-28 table (after part 2 and after the follow-ups, live at `50a8b5ea`) is in git history before this rescore.

The 7.3 pass summed live image weight per page and the first did not, so Weight and speed fell without a page getting heavier. Over the eight areas alone, part 2 scores 7.56.

Earlier passes of the same day (6.8 first, 7.3 after the round, 7.6 after part 2) are in the history above; part 2's full table is in git history at `2f3c6cce`. Consistency (6.5 to 8) and Clarity (6.5 to 7) were the owner's asks; Mobile and Weight fell half a point because tap targets and image bytes were counted on every page for the first time.

Held back on 2026-11-28 (after the follow-ups):
- Nothing was checked on a real phone or with a screen reader; contrast in dark mode, over images and on hover or focus was not measured; slice 3's Navigation was held at 7.5 without a new measurement.
- Seven small content conflicts stand: the island-end phrase, the Kosmos start year, Route 23 resting on one editorial, 1900 in the lede against 1899 a paragraph later, two miles of rail against about 11 miles built, letter against number revisions, and the 1994 close (agrees). The content pass called the LCOS expansion unsourced; it is in `external/lcos-bridge/lcos-bridge.ino` line 3.

If the UX card is revisited, in this order:
1. Tap targets: the layout map's 146 dots (12 px), footer link widths (34 to 37 px), the 24 px crew-sheet print boxes.
2. Contrast: white on `#f00` chips (4.0:1 on 10 pages), plants years and lane links, railroads years, the pipeline map (3.27:1).
3. Scrollers: tabindex and a label on the 17 pages axe flags.
4. JS-off content for photos/ and roster/; jump lists on layout, photos, articles and roster; glosses on crew/index and railroads.
5. Weight: layout-docs (3.5 MB), clinic (2.2 MB), schematic-maps (1.7 MB) and the photos and build hubs.
6. Overflow at 375 px on two library pages (a long URL and a code path).

How to measure again:
- `make ux-measure` (`www/scripts/ux_measure.py`, lane U-L0 of [UX eight](../../../wiki/projects/ux-eight.md)) scores the eight measurable areas on the pages of the three slices below, against the live site, by the fixed rules and thresholds in `factory/agent/ux_rubric.toml`; the rescore workflow copies its scores, and an agent adds only what the numbers miss. The slices of 2026-12-07 (98 distinct pages with the additions below; slice 1 shares seven hubs with slice 2 and the crew, behind, guides and operators hubs with slice 3):
  - Slice 1, navigation and hubs (14 pages): `/`, about, history, operators, behind, ai, build, crew, layout, photos, articles, roster, helix, sitemap.
  - Slice 2, railroad content (21 pages): plants, railroads, helix, history, layout, photos, roster, articles, build, build/roadbed, build/track-plan, and the library pages chartiers-valley-railroads, kirwan-heights-industrial-district, neville-island-coke-cement-chemical-history, pittsburgh-ohio-valley-railway, pohc-line-industries, coke-making-in-beehive-ovens, pcc-pig-iron-1951, coraopolis-record-opinion, voices-of-the-pov, repository-guide.
  - Slice 3, crew and behind the scenes (34 pages): every page under /crew/ (the hub, ck1, colors, d749, dispatcher, industries, nvl, scale, tt23, yardmaster, maps/ and its barn, east-end, shenango, south-yard and west-yard pages, maps/archive/ and the same five under it), /behind/ (the hub, agents, bridge, jmri-additions, layout-docs, panel-evolution, signals, tables-file, wiring) and /operators/ (the hub, cards, glossary).
  - Added on 2026-12-07 so every sitemap page is in a slice (the 35 the first pass left out). Slice 2 also takes the other library pages (car-cards-article, how-it-was-built-article, lcos-differences, lcos-sheets, operations-pro-article, opspro-showcase-guide, pipeline-map, schematic-maps-article, stl-studio-article, sts-operations-article) and /docs/ with the publication standards. Slice 3 also takes the ten /ai/ pages (clinic, construction, control, electronics, locomotives, mmr, operations, research, speed-runs, workshop), /ap/ (hub, log, opsig), /briefing/, the four build/files cut sheets, /exam/ (hub, run, answers) and /play/ (hub, answers).
- Facts sourced and Value to readers: scored by `make ux-measure` under rubric ux-6 (`factory/agent/ux_rubric_6.toml`, owner D1213-d44c) from the facts register, with no agent pass. A fact counts when its text is on every page it names and it cites a source the register holds (`factory/data/site_facts.csv`, `factory/data/site_sources.csv`); it earns the weight of its best source's tier, read from the source's kind: primary 1 (ICC, STB, SEC, Federal Register, court, RRB, EPA, government, layout), secondary 0.85 (published, press, society), weak 0.5 (wikipedia, blog, company, ad) (owner ruling D1212-7d53). Facts sourced is the weighted share over the register's facts; Value to readers is the share of reader questions whose facts are all present.

## Agent experience

2026-12-21 (v2 at `c45ce2555cc3`, label "rescore", measures `437bb3e69024`, rubric `838782005c6a`): no point. Record measured A+, 9.668, not higher than the last point 9.879, so the score stays as it is. Areas: Shipping and merging 9.89, Housekeeping 9.13 (worktree_leftovers 5.7), CI feedback 9.38. Record flagged a drop against `6ebda58c010f/6d033b4f1520/838782005c6a` (measures fell: lane_first_time_share, refused_per_100_lands, worktree_leftovers; row verdict fix), to be triaged into a lane or a `drops.csv` row (R64). Slippage: no SLIP line.

2026-12-14, rubric `838782005c6a` (U-2579b, R64): CI feedback weighs 1 (D1214-1ee5). Built at `d3026bcb53ac`: Shipping and merging 9.90, Housekeeping 9.80 (1 worktree leftover), CI feedback 8.50 (median green run 6.65 minutes). The card measures 9.400 (A) and is recorded at its A+ floor, 9.6, with `[options.lift] ax = 0.2`; each earlier point is scaled by 0.986234 (9.6 over the series high 9.734).

Scored by Shipping and merging, and Housekeeping since 2026-12-13 (owner D1213-7668); the areas it lost are under Project overall.

2026-12-13, rubric `47562c2450dc` (Lane RC-A, owner): a third area, CI feedback, weight 0.2 (`[options.weights.ax]`). By the owner's direction it scores the time one CI run takes, `ci_median_green_minutes` with Workflow's table (the median of the green runs of the last 100, the computation the card already has). A check that fails because it caught a real problem is the checks at work and costs nothing here, so `ci_fail_share` is not in the area; broken merges that notify GitHub (main red) are Shipping and merging's `main_red_open` and `main_red_recurrences`, not counted twice. At `432d3805f`: Shipping and merging 9.90, Housekeeping 9.80, CI feedback 8.56 (median 6.5 minutes); the card is 9.734 (A+), above its series high of 9.716, so no point is scaled (9.85 under rubric `d31a2b6616e8`; 9.42 with CI feedback at weight 1). Deferred until the clean baseline is tagged (freeze D1213-c873 blocks new measuring scripts): how many times a PR repeated CI or `make ready` before it merged (no existing data counts it), and Rework after landing.

2026-12-09 (v2 at `08f5693832e5`): A-, 9.254, down from 9.381: a second skill over 1,000 words, orient slower (9.97 to 9.65), more worktrees open.

From rubric `e15a67d3cd9d` (lane HK-L3 of [housekeeping-rest](../../../wiki/projects/housekeeping-rest.md), decision 2), Housekeeping scores leftovers only: `worktree_leftovers` (sweep entries kept, strays among them, or waiting over 24 h; not measured when the sweep skipped or left a submodule out), `stale_rows` and `passed_etas` (the reconciler's dry run) and `questions_unprompted` (owner questions waiting over 1 h never shown to a session). The live worktree count, `worktrees_live`, is recorded unscored and shown by `make capacity`. Points before it keep their rubric; `report_cards_page.py slippage` compares two points under different rubrics on the areas both measure in full under the newer one. Label v4 (lane W3b of [rerail](../../../wiki/projects/rerail.md)) drops `progress_leftovers`, since agents no longer write progress files; the other four parts stay.

How sessions and subagents work in the repo. A-, 9 on 2026-12-08 at `380f9857`, after the AX uplift (AX-L1 to AX-L5); see the first table below. Before it, B+, 8.9 on 2026-12-07 at `be7cb45a`, after the scores uplift (S-L1 to S-L17). Before that, measured B, 8.65 on 2026-12-07 (not published; the card stays B+, 8.8) at `793dd77b5`, after the process reset (P-L0 to P-L53) and its sweep, down from B+, 8.8; see the 12-07 table below. It replaces 8.25, measured that morning at `05b351e0` before the sweep and never published. Earlier: B, 8.5 on 2026-11-27 (a review before the [cleanup](projects/ax-cleanup.md)); 8.5 on 2026-11-28 at `27e6f052` after #1388, refreshed in place to 8.3 at 04:20 on `06ddaddc` after #1392, #1396, #1397 and #1399, and again at 11:45 on `50a8b5ea` after the [follow-ups](projects/followups-handoff.md) (#1404, #1405, #1407, #1413, #1414), still 8.3 (B), then 8.5 (B) at 13:00 on `27f1d76c` after the AX round (#1419 to #1421, #1423, #1424), then 8.8 (B+) at 14:35 on `64f76a2d` after the process-budget round (#1428, #1432, #1435), from a `repo-auditor` (owner, 2026-11-28: the chart keeps one 11-28 point, 8.8; the 00:49 to 13:00 scores are on this page only) (the 7.5 point of the same day was removed in #1390; the owner took the 11:45 8.3 off the chart as an exception for this card, 2026-11-28, so 11-28 shows one point, 8.5).

Inferred on 2026-11-28 by a `repo-auditor` reading the commits just before and just after the round of 2026-11-25 (#1104 to #1107, #1109), on the same six areas: D-, 6.1 before at `21ed847c0`, and C-, 7.0 after at `a7273fd81`. Both are on the chart for 11-25: the 7.0 is higher, so it adds a point. Memory words and session-start times could not be measured for the past.

| Area | Before (`21ed847c0`) | After (`a7273fd81`) | Measured |
|---|---|---|---|
| Instructions | 6.5 | 7 | Root AGENTS.md 2,013 then 2,075 words; folder AGENTS.md in cats/ and ops/hart-ops/ only; no size cap. |
| Skills and agents | 6.5 | 6.5 | 9 skills, deploy 2,012 words, none capped; 8 agents; allow list about 16 to 25 lines (#1104). |
| Memory | 5.5 | 7 | 53 then 32 files, four facts into the wiki, a Now section on STATUS. |
| Session start | 5.5 | 7.5 | Only the worktree sweep, then the sweep plus `orient.py --short` (10 s limit) with claims and worktrees. |
| Shipping and merging | 6.5 | 7 | main_guard blocks main, force and --admin; no land, queue or ready; 101 then 146 guard, worktree and orient tests. |
| Housekeeping | 6 | 6.5 | The sweep removes merged worktrees (60, 61 tests); Claimed lines added; no progress-file pruning. |

| Area | 12-07 `793dd77b5` | 12-07 `be7cb45a` | 12-08 `380f9857` | Measured on 2026-12-08 at `380f9857`, after the AX uplift (AX-L1 to AX-L5) |
|---|---|---|---|---|
| Instructions | 9.3 | 9.3 | 9.3 | Proposal kept (9.3). Root AGENTS.md 500 words, 43 lines; five folder AGENTS.md total 1,581 words (2,081 with the root); same as 12-07. Rules are one-line pointers to enforcers (hooks, rulings.toml). |
| Skills and agents | 8.6 | 8.8 | 9.5 | Proposal 9.6, moved down 0.1 after the reads. 13 SKILL.md (8,464 words); largest coordinate 998, dashboard 985, deploy 980, all under 1,300. 13 named agents, every one with maxTurns 150 or 300. The three read whole help; coordinate names notify_when_idle, found nowhere else in the repo, and dashboard step 2 has very long lines. [Detail](#agent-experience-detail-2026-12-08). |
| Memory | 9 | 9 | 9 | 24 files (MEMORY.md plus 23), 4,549 words, same as 12-07. MEMORY.md is a one-line pointer per file. Read all 24: 23 helps, 0 misleads, 0 stale, 1 noise (stl-python-dev). Small stale details inside helpful files (a router trial date that has passed, a subagent count in claude-primary-tool) and a few private-host files that duplicate each other keep it from 9.5. |
| Session start | 8.5 | 8.7 | 9 | orient --short took 1.12, 0.89 and 0.93 s on three runs (0.37 to 0.46 s on 12-07, so slower, still under the 10 s limit). Output is 8 lines now (3 in-progress worktrees, an 'and 6 more' line, an overlap line naming 6 shared files), because many lanes run. worktrees.py sweep --dry-run took 1.63 s (6.33 s on 12-07), a clear gain. |
| Shipping and merging | 8.5 | 8.6 | 8.9 | 898 tests in 47 modules pass (831 on 12-07). friction.py 12-02 to 12-08: 15 refused lands, 0 main red, 17 turn-limit stops; the 11 of 12-04 are left out by owner decision, 6 still count (one on 12-05 at 300 turns). 664 guard blocks, all sorted. 26 of 26 lane PRs merged. Held below 9 by the refused lands, the 12-05 stop, 8 false blocks a day and 2 re-lands. [Detail](#agent-experience-detail-2026-12-08). |
| Housekeeping | 8 | 9 | 8.3 | 19 worktrees, 11 of them agent-a (0 on 12-07), most locked by running lanes; several locked ones are already merged. Sweep dry run: five wait on a lock, u-l5 is held by a stale python http.server, u-l10 is merged with uncommitted changes. .claude/progress holds 8 files, none over a day old. The worktree count holds it down. [Detail](#agent-experience-detail-2026-12-08). |

The mean of the six is 9.0 (54.0 / 6), A-, up from 8.9 and over the 8.9 bar. `report_cards_page.py slippage` prints no SLIP line for this card. Skills and agents rose 8.8 to 9.5 (largest skill 998 words, every agent with a maxTurns of 150 or 300); Session start 8.7 to 9 (sweep 1.63 s, against 6.33 s); Shipping and merging 8.6 to 8.9 (every guard block sorted, 26 of 26 lane PRs merged). Housekeeping fell 9 to 8.3 on 19 worktrees, 11 of them agent-a, while many lanes run.

Reads on 2026-12-08:
- Memory, 24 files read: 23 helps (MEMORY.md, advisor-decides-lcos-main-upper.md, branch-cleanup-remotes.md, claude-primary-tool.md, ephemeral-host-tweaks.md, loco-photo-style.md, main-level-north-lookouts.md, minimal-copy-edits.md, model-railroad-skills.md, mt300-router.md, names-public-private.md, nmra-opsig-membership.md, operations-log.md, opsig-ce-study.md, opsig-yardmaster-application.md, phone-preview-vpn.md, pi-host.md, pi-ssh-allowed.md, rpi-jmri-hostname-public.md, rule-edits-mean-source.md, web-server-details-private.md, windows-box-host.md, windows-wsl-compute.md); 0 misleads; 0 stale; 1 noise (stl-python-dev.md).
- Skill coordinate (998 words), helps: the Merging section gives an exact order: finish reviews, send ready #N, wait for go #N, run make land, then report what ships. Weak spot: notify_when_idle is named but found nowhere else in the repo.
- Skill dashboard (985 words), helps: step 1 says to name each lane once with make wt TOPIC PROJECT LANE and explains what stops it. Step 2's ETA lines run long and carry many rules in one paragraph.
- Skill deploy (980 words), helps: the first table picks the deploy by what changed, and the stop list (G0b, G0c, G2, cannot reach host) says what each stop means and what to run next.
- Guard blocks, 664 in 7 days: 570 real, 56 false, 0 unsorted, 38 from tests.

Held back on 2026-12-08 at `380f9857`:
- The 11 turn-limit stops of 2026-12-04 are left out of Shipping and merging by owner decision: all 11 hit limits of 30 to 80 turns, the limits went to 150 and 300 (checked in `.claude/agents/*.md`), and 12-06 to 12-08 had 0 stops (checked in `friction.py`). The 6 other stops of the week still count, one of them on 12-05 at 300 turns.
- The proposal (`make report-cards`, v1 command, removed; value_with_last_judgment 9.03) was read; the last scores were not copied, and the run left `git status` clean.
- The worktree, progress, memory and friction counts come from this machine, not `origin/main`; the main checkout HEAD equals `380f9857`. The 19 worktrees include live lanes of other sessions, so the count can change within minutes, and the `orient` output depends on the live lanes.
- `friction.py` reads turn-limit stops from three transcript folders only; hand-resolved merge conflicts are not logged.
- Outcomes: 2 Reviewed lines had no count, and PRs 1716 and 1755 were not parsed.
- The 47 test modules were chosen by file-name match, so the counts differ from earlier cards.
- notify_when_idle in the coordinate skill could not be found in the repo; it may be a harness feature.
- Whether memory facts still match the hosts was not checked (no host access).
- Not checked: the www/README.md check "Pages that describe the repo"; no new findings list was produced.

### Agent experience detail, 2026-12-08

- Skills and agents: Proposal 9.6, moved down 0.1 after the reads. 13 project SKILL.md (8,464 words incl. docs/wiring/scripts lcos-signals; 7,811 in .claude/skills); largest coordinate 998, dashboard 985, deploy 980, all under 1,300 and shrinking from 1,329. 13 named agents, every one with maxTurns 150 or 300. Read whole: deploy's gate table (G0b, G0c, G2) says exactly what to do at each stop; coordinate's Merging steps (ready #N, wait for go #N, make land) are clear. Minus: coordinate leans on the notify_when_idle name found nowhere else in the repo, and dashboard step 2 packs ETA rules into very long lines.
- Housekeeping: 19 worktrees in git worktree list, 11 of them agent-a (0 on the 12-07 card), most locked by running lanes; several locked ones are already merged (cq-l5a is 0 ahead, ax-l1 and others). Sweep dry run: five wait on a lock, u-l5 is held by a stale python http.server (pid 37242), u-l10 is merged but has uncommitted changes. .claude/progress holds 8 files, 0 older than -mtime +1, 0 older than +0. Progress is clean; the worktree count is what holds it down.
- Shipping and merging: 898 tests in the 47 matching modules of factory/audit/tests pass (301 s; 831 on 12-07). friction.py 12-02 to 12-08: lands 23, 25, 45, 64, 68, 69, 20; refused 1, 8, 4, 1, 0, 0, 1 (15); main red 0 every day; unwatched 0 to 1. Turn-limit stops 1, 4, 11, 1, 0, 0, 0 (17). Owner decision applied: the 11 stops of 12-04 are left out of this area. Checked: all 11 had limits of 30 to 80 turns; .claude/agents/*.md now carry maxTurns 150 (archive-researcher, advisor, panel-tracer, finding-verifier, repo-auditor, site-reviewer, voice-reviewer) and 300 (data-lane, docs-keeper, process-engineer, site-builder, tool-fixer, schematic-builder); friction.py shows 0 stops on 12-06, 12-07 and 12-08. Not fully clean: 12-05 had one stop at 300 turns (P-L5a), and 12-02 and 12-03 had 5 more at 30 to 80 turns; these still count (6 stops left). Outcomes row (unscored, weighs here): 26 of 26 lane PRs merged (2 re-landed, 1761 and 1804), 0 closed unmerged, first-time share 0.92; 664 guard blocks, all sorted: 570 real, 56 false (8.0 a day), 0 unsorted, 38 from tests (362 were unsorted on 12-07); 61 of 75 review findings confirmed by finding-verifier (0.81). Held below 9 by 15 refused lands, the 12-05 stop at 300 turns, 8 false blocks a day and 2 re-lands.

Earlier, on 2026-12-07 at `be7cb45a`:

| Area | 11-28 14:35 | 12-07 `793dd77b5` | 12-07 `be7cb45a` | Measured on 2026-12-07 at `be7cb45a`, after the scores uplift (S-L1 to S-L17) |
|---|---|---|---|---|
| Instructions | 8.5 | 9.3 | 9.3 | Proposal kept. Root AGENTS.md 500 words, 43 lines. Five folder AGENTS.md (tools, cats, jmri, tools/schematic, ops/hart-ops) total 1,581 words, so 2,081 with the root. Both match 12-07. |
| Skills and agents | 9 | 8.6 | 8.8 | Proposal kept. 13 SKILL.md files, 8,398 words (8,479 on 12-07). Largest is coordinate at 1,248 words, now under the 1,300 the last card held. Then dashboard 1,177 and deploy 1,125. 13 named agents. |
| Memory | 9.5 | 9 | 9 | 24 memory files, 4,549 words, identical to 12-07. Each MEMORY.md entry is a one-line pointer. Not re-judged for how it reads to a fresh session. |
| Session start | 8.5 | 8.5 | 8.7 | orient --short took 0.46, 0.37 and 0.37 s on three runs (0.61 to 0.70 s on 12-07). Output is 3 lines: queue, claims (0), worktrees in progress (none). No warnings (12-07 had 10 lines and a warning). worktrees.py sweep --dry-run took 6.33 s (6.6 s on 12-07), with one removal pending in the 30-minute grace window. I moved down from a cleaner-than-last-time 9 because the sweep time is not better. |
| Shipping and merging | 8.3 | 8.5 | 8.6 | 831 tests in the 42 matching modules pass (807 that morning). friction.py 12-01 to 12-07: 15 refused lands, 0 main red, 18 turn-limit stops (11 on 12-04); 12-06 and 12-07 clean. Held below 9 by the refused lands, the stops and 362 unsorted guard blocks. [Detail](#agent-experience-measured-on-2026-12-07-after-the-uplift). |
| Housekeeping | 9 | 8 | 9 | 4 worktrees in git worktree list: the main checkout and 3 wf_ worktrees of the running workflows. 0 agent-a worktrees (9 on 12-07). One of the three, s-l17, is merged and waits in the sweep's 30-minute grace. .claude/progress holds 25 files (67 on 12-07). 0 are older than the card's find -mtime +1, and 0 by -mtime +0 (15 and 18 on 12-07). |
| Outcomes (7 days to 12-07) |  |  |  | 20 lane PRs closed: 20 merged (2 re-landed, 1761 and 1804), 0 closed unmerged; first-time share 0.9; 541 guard blocks: 91 real, 63 false, 362 unsorted, 25 from tests; 51 of 59 review findings confirmed by finding-verifier (0.86); 18 turn-limit stops, mostly 12-04. PRs 1716 and 1755 not parsed; 2 Reviewed lines had no count. |

The mean of the six is 8.9 (53.4 / 6), B+, up from the published 8.8 and the 8.65 measured earlier that day. `report_cards_page.py slippage` prints no SLIP line for this card. Housekeeping rose 8 to 9 (0 agent-a worktrees, 0 progress files over a day old); Session start 8.5 to 8.7 (orient 0.37 to 0.46 s, 3 lines, no warning; the sweep is not faster); Skills and agents 8.6 to 8.8 (coordinate 1,248 words, under 1,300); Shipping and merging 8.5 to 8.6, held below 9 by the week's 15 refused lands, 18 turn-limit stops and 362 unsorted guard blocks.

Held back on 2026-12-07 at `be7cb45a`:
- The rescoring session ran the measures itself instead of briefing a separate `repo-auditor`.
- The worktree, progress, memory and friction counts come from this machine (main checkout, `~/.cache/hart`, session transcripts); `origin/main` does not hold them. HEAD of the main checkout equals `origin/main`, so file counts match the measured commit.
- Memory was not read for whether it helps a fresh session; skill and `AGENTS.md` quality was judged from word counts and the proposal only.
- The 3 wf_ worktrees belong to running workflows, so the worktree count of 4 may differ at another time.
- Guard blocks: 362 of 541 are not sorted into real or false because the block log records no override, so the false share is understated.
- Hand-resolved merge conflicts are not logged and not counted.
- Outcomes: PRs 1716 and 1755 were not parsed; 2 Reviewed lines had no count.
- The 831 tests are the 42 matching modules, as on 12-07 that morning (807); the run used zsh word-splitting after a first attempt errored because the module list was not split.
- `friction.py` reads turn-limit stops from three project transcript folders only.

### Agent experience measured on 2026-12-07 after the uplift

- Shipping and merging: 831 tests in the 42 land, queue, triage, guard, housekeeping, worktree, sync-main, ready, friction and orient modules of factory/audit/tests pass (318 s; 807 on 12-07). friction.py per day, 12-01 to 12-07: lands 19, 23, 25, 45, 64, 68, 31. Refused 1, 1, 8, 4, 1, 0, 0. Main red 0 on every day. Unwatched 0 to 1. Turn-limit stops 1, 1, 4, 11, 1, 0, 0. 12-06 and 12-07 are clean. Outcomes row, 7 days: 20 of 20 lane PRs merged (2 re-landed, 1761 and 1804), 0 closed unmerged, first-time share 0.9. 541 guard blocks: 91 real, 63 false, 362 unsorted, 25 from tests. 51 of 59 review findings confirmed by finding-verifier (0.86). 18 turn-limit stops, mostly 12-04. The row goes in the table unscored. Held below 9 by the week's 15 refused lands and 18 stops, and by 362 unsorted guard blocks.

Earlier on 2026-12-07:

| Area | 11-28 14:35 | 12-07 `05b351e0` | 12-07 `793dd77b5` | Measured on 2026-12-07 at `793dd77b5`, after the sweep |
|---|---|---|---|---|
| Instructions | 8.5 | 9.3 | 9.3 | Root `AGENTS.md` 500 words and 43 lines (916 and 64 on 11-28); the five folder `AGENTS.md` 1,581 words (1,361); `check_agent_docs` OK. The computed proposal is kept. |
| Skills and agents | 9 | 8.6 | 8.6 | 13 skills and 8,479 words; the largest, coordinate, 1,329 words, over the 1,300 the last card held; then dashboard 1,177 and deploy 1,125. 13 named agents (10). The computed proposal is kept. |
| Memory | 9.5 | 9 | 9 | 24 files and 4,549 words (21 and 4,044); each index entry a one-line pointer. Unchanged since the morning. |
| Session start | 8.5 | 7.8 | 8.5 | `orient --short` 0.70, 0.61 and 0.63 s on three runs (3.3 to 5.2 s that morning, 0.68 s on 11-28), 10 lines, one warning (a Coordinator line out of place in the main checkout) and one overlap line. Sweep dry run 6.6 s with no removal due (5.2 s on 11-28). |
| Shipping and merging | 8.3 | 8.3 | 8.5 | 807 tests in the 42 land, queue, triage, guard, housekeeping, worktree, sync-main, ready, friction and orient modules of `factory/audit/tests` pass under `python3 -m unittest` (no pytest needed). `friction.py`: 12-06 68 lands and 12-07 8 lands, 0 refused, 0 main red, 0 turn-limit stops. Over the 7 days, 18 stops and 4 re-lands. |
| Housekeeping | 9 | 6.5 | 8 | 10 worktrees (51 that morning, 13 on 11-28), 9 agent-a: 4 in use or locked, 2 merged or closed with uncommitted work, two lcos lanes 2 and 31 commits ahead from 12-02 and 12-03. `.claude/progress` 67 files (49); 15 are older than the card's `find -mtime +1`, the same 15 as that morning: 14 lcos mockup JSON files from 12-02 and 12-03 and one hand-off note. |
| Outcomes (7 days to 12-07) | | | | 22 lane PRs closed: 22 merged (4 re-landed: 1761, 1790, 1797, 1802), 0 closed unmerged; first-time share 0.82; 469 guard blocks (interpreter-code 79, git-write 67, unresolved expansion 45), real or false not measured; 51 of 59 review findings confirmed by `finding-verifier` (0.86); 18 turn-limit stops; PRs 1716 and 1755 not parsed. |

The mean of the six is 8.65. SLIP: 8.8 to 8.65. Not published on the card: on 2026-12-07 the owner chose to publish only scores that improved, so the portal keeps 8.8 until the drops are fixed. Housekeeping fell 9 to 8: worktrees are back near the 11-28 count, but the progress folder went from one note to 67 files, and its 15 oldest files are lcos mockup JSON that the sweep does not prune. Skills and agents fell 9 to 8.6 for the 1,329-word skill. Session start is back to 8.5 and Instructions rose 8.5 to 9.3. The morning's 8.25 was mostly the 51 worktrees and the slow `orient`, both gone after the sweep.

Held back on 2026-12-07 at `793dd77b5`:
- The coordinator's count of 1 progress file over a day old (15 before) counts notes only; by the card's command the count is still 15. Files over 24 hours (`-mtime +0`): 18, 4 of them notes.
- Whether the 1,329-word skill reads well to a fresh session was judged from its word count only.
- The worktree, progress and memory counts come from this machine; `origin/main` does not hold them.
- The 807 tests are a different selection from the 455 of 11-28 (all 42 modules whose names match), so the counts do not compare.

Next, in this order: 1. clear the 14 lcos mockup JSON files and the old hand-off note from `.claude/progress`, or have the housekeeping prune take files other than notes; 2. bring the 1,329-word skill under 1,300.

| Area | 11-28 02:25 | 11-28 04:20 | 11-28 11:45 | 11-28 13:00 | 11-28 14:35 | Measured on 2026-11-28 at 14:35 |
|---|---|---|---|---|---|---|
| Instructions | 8.5 | 8.5 | 8.5 | 8.5 | 8.5 | Root AGENTS.md 916 words, 64 lines; five folder AGENTS.md 1,361 words (summed now; the 1,315 before may have counted differently); check_agent_docs OK. |
| Skills and agents | 8 | 7.5 | 8.5 | 9 | 9 | 10 skills (12): coordinate 1,105 and dashboard 1,198 after the merges (#1435), all under 1,300; 11,703 skill words; 10 agents; the process budget (#1428) holds at its start counts, one in, one out 10/5/10/51/39. |
| Memory | 9 | 9 | 9.5 | 9.5 | 9.5 | 21 files, 4,044 words; unchanged. |
| Session start | 8.5 | 8.5 | 8 | 8 | 8.5 | orient --short 0.68 s on three runs, 8 lines, 1 warning (an old copy of a page in a merged lane's worktree); sweep dry run 5.2 s with one removal due. |
| Shipping and merging | 8.5 | 8.5 | 8 | 8.5 | 8.3 | 455 land, queue, guard, triage, housekeeping, worktree, sync-main, ready, friction and process-budget tests pass (361). friction.py for 11-28: 54 lands, 6 refused, 1 main red, 1 unwatched, 12 turn-limit stops; the brief run budget is a day old, so no credit yet. |
| Housekeeping | 7.5 | 8 | 7.5 | 7.5 | 9 | 13 worktrees (21), 4 agent-a: 3 live or locked lanes and 1 in the 30-minute grace; .claude/progress holds the archive folder and one hand-off note, none over a day old. |

The drop from 8.5 is a stricter look, not a regression: skill headroom and the guard bypass were measured this time.

8.5 at 13:00 after the AX round, the day's one point on the chart (owner exception). Skills and agents rose to 9 and Shipping and merging to 8.5; Housekeeping stays 7.5 with four of hart-04's lanes live.

8.8 (B+) at 14:35 on `64f76a2d`, a higher same-day score, so it adds a point. Housekeeping rose 7.5 to 9 (worktrees 21 to 13, the progress folder archived, the stale claim and monitor-lcos worktree gone); Session start 8 to 8.5 (orient 0.68 s, 8 lines); Skills and agents held at 9 with two fewer skills; Shipping and merging fell 8.5 to 8.3 on today's 12 turn-limit stops, 6 refused lands and 1 main red.

Held back on 2026-11-28 14:35:
- Whether the merged coordinate and dashboard skills read better to a fresh session was judged from headings and word counts, not a full read-through.
- The run budget in `coordinate/brief-reference.md` gets credit only once lanes briefed with it stop hitting the turn limit.
- `worktrees.py` was not re-measured (792 of 800 lines on the last card).

Next, in this order: 1. turn-limit stops with the run budget in use; 2. keep the main checkout current and let the sweep clear merged worktrees; 3. split `worktrees.py` at net zero under the process budget, and keep the 1,100 to 1,200-word skills from growing; 4. after a night of lanes, count the subagent guard's "unresolved expansion" blocks in `~/.cache/hart/hooks/blocks.jsonl` against 44 on the night of 2026-11-28 (before #1496's literal loops and #1499's brief shell line); if they did not fall, fix its three over-strict cases: a loop name as a plain word in the body (`echo p:`), loops past 256 combinations, `\n` in a `tr` argument.

Held back on 2026-11-28 13:00:
- The main checkout was 24 commits behind main, so new sessions ran the old session-start hooks; it was fast-forwarded at 13:05 and the sweep timed again there (5.6 to 6.0 s with one removal due). `make sync-main` was checked by its tests, not seen in a live lane.

If the card is revisited, in this order:
1. Keep the main checkout current after each merge, so the hooks new sessions run are the merged ones.
2. Split `factory/agent/worktrees.py` (792 of 800 lines) before its next feature.
3. Clear the stale Coordinator line in the `monitor-lcos` worktree and the `ux-round` claim copies.
4. The owner's call on `agent-a5c0d1466fd80d878` and `agent-aac4222f7d3f8004b`: merged, each holding only an untracked PR-body draft.

How to measure again:
- Brief one `repo-auditor` with the six areas above, the last measurements and this list, reading `origin/main`. The session that did the work or runs the rescore does not measure it; `.claude/workflows/rescore.js` briefs the auditor and refuses the card when a read below is missing.
- Read the project's auto-memory folder (`~/.claude/projects/<main checkout path, each / as ->/memory/`) as a fresh session would: `MEMORY.md`, then every file it points to. Give each file a verdict (helps, misleads, stale or noise) and say why in your own words: memory holds private facts, so quote none and name files by name only. Score Memory from those reads. A separate read step lists the files and the three largest skills, and the auditor's reads must match that list.
- Read the three largest `SKILL.md` files by `wc -w` whole, as a fresh session would. Give each a verdict with an example: a step it makes clear, or where it misleads or spends words on nothing. Score Skills and agents from those reads as well as the counts.
- `git worktree list | wc -l` and `| grep -c agent-a`; `ls .claude/progress | wc -l` and `find .claude/progress -maxdepth 1 -type f -mtime +1 | wc -l`.
- `wc -w` on each `SKILL.md`, `AGENTS.md` and memory file; `python3 factory/repo/orient.py --short` timed; the land, queue, triage, guard, housekeeping, worktree, sync-main, ready, friction and orient tests in `factory/audit/tests`, run from that folder with `PYTHONPATH=. python3 -m unittest -b -q` on the modules whose names match (the repo runs its tests with unittest; pytest is not needed); `python3 factory/agent/worktrees.py sweep --dry-run` timed.
- Friction per day: `python3 factory/agent/friction.py --since <date> --json` counts hook blocks by rule, land jobs that ended refused, main red or unwatched, and agents stopped at their turn limit; hand-resolved merge conflicts are not logged, so it does not count them.
- Its sources: the hooks' block log (`~/.cache/hart/hooks/blocks.jsonl`, written since 2026-11-28), the land results in `~/.cache/hart/land/` and the task notifications in the session transcripts; a day before a source existed reads 0.
- Outcomes over the last 7 days, weekly: `python3 factory/agent/agent_outcomes.py --json` gives them, with the row for this table. Land success is lane PRs (a `Lane:` line) merged, closed unmerged and re-landed (a later PR on a lane whose earlier PR closed unmerged or was reverted; a planned series of PRs on one lane is not a re-land, PMR-L1), leaving out a PR that changes only `wiki/projects/` pages (the coordinator's record of a lane); guard blocks are counted per rule and split into real, false, unsorted and from tests by `factory/agent/block_split.py` (`blocks` in its JSON: real, false, unknown, test); the four counts go in the Outcomes row and weigh on Shipping and merging; review findings and the share finding-verifier confirmed come from the merged PRs' `Reviewed:` lines; turn-limit stops come from the transcripts. The row goes into the table unscored and weighs on Shipping and merging.
