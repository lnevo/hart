# Report cards

Five report cards in one place: the project as a whole, the code, the data, the website's UX and the agent experience. Each is a reviewer's judgment resting on the measurements beside it. Recommendations on these cards are kept for the next review; they are not owed work and are not in the Open work list.

The owner monitors the project through these cards and asks for updates when things change or at intervals, to catch slippage (owner, 2026-11-28). A category is rescored at most monthly, or when the owner asks; not after every run or at the end of a wave (owner, 2026-11-29). Every score is also kept in [`docs/report-cards/scores.json`](../docs/report-cards/scores.json), and the status portal's Work page (www.hartrailroad.com/status/work/, ADR-040 amendment of 2026-11-30) shows each category's latest score, its change and its history within a minute of a merge. The [`dashboard`](../.claude/skills/dashboard/SKILL.md) skill ([`report-cards.md`](../.claude/skills/dashboard/report-cards.md)) says how to rescore and check for slippage; `tools/agent/report_cards_page.py check` validates the file.

Every card shows its score as a letter with + or -, the number beside it (owner, 2026-11-28). A 4-point score (code quality) takes the grade-point cutoffs: A 4.0, A- 3.7, B+ 3.3, B 3.0, B- 2.7, C+ 2.3, C 2.0, C- 1.7, D+ 1.3, D 1.0, D- 0.7. A 10-point score takes the school percent cutoffs: A 9.3, A- 9.0, B+ 8.7, B 8.3, B- 8.0, C+ 7.7, C 7.3, C- 7.0, D+ 6.7, D 6.3, D- 6.0. A score under the lowest cutoff is F. `tools/agent/report_cards_page.py` holds the cutoffs; the page and the slippage lines take the letter from it.

## Project overall

The scores are a reviewer's judgment, and each one rests on the measurements in the table. Overall: C, 7.5 (2026-10-31, first pass), B-, 8 (2026-10-31, after the gates), B, 8.5 (2026-11-22), A-, 9 (2026-11-27, after the six code-quality waves).

| Area | 10-31 | 11-22 | 11-27 | Measured on 2026-11-27 |
|---|---|---|---|---|
| Knowledge and decisions | 9 | 9 | 9.5 | 40 ADRs (31 on 11-22) and 20 pipeline pages. Status is one file per entry (ADR-038). Wiki cells are capped at 80 words. The 11-27 audit found 2 broken links. |
| AI instructions | 9 | 9 | 9.5 | `AGENTS.md` is 65 lines and 980 words (109 lines on 11-22), held by the 70-line, 1,000-word check. There are 11 skills and 10 named agents. |
| Workflow | 8 | 9 | 9 | 1,815 commits, 856 merges and 1 revert since 11-22. There is one cross-session merge queue (`coordinate` skill). The median green CI run is about 6 minutes (about 2.5 on 11-22). |
| Verification | 7 | 8.5 | 9 | About 7,000 test functions in 416 test files (about 3,950 on 11-22). The habits and mypy counts are ratcheted. The last 100 CI runs were 84 passed, 1 failed and 14 cancelled (81, 7 and 11 on 11-22). |
| Organization | 8 | 8 | 8.5 | Scripts over 1,000 lines fell from 11 to 3, and one of them is parked. `signal_coordinator.py` is 648 lines and `build_device_map.py` 520. The code report card is B+ (3.30), up from B- (2.86). `railroad_facts.py` (1,286) and `devices.py` (1,154) are still large, across 841 Python files. |
| Subagents | 6.5 | 7.5 | 8.5 | `general-purpose` was 140 of 527 chosen launches (27%) for 2026-11-22 to 11-27, down from 68%. It was 54% of every launch. The leaders were `finding-verifier` (185), `tool-fixer` (58) and `schematic-builder` (39). |

Held back on 2026-11-27:
- **Verification:** the local `./tools/check.sh` failure in a fresh worktree on the Mac (unit-cats `No module named 'PIL'` under Homebrew Python, and `test_check_stamps`, whose nested audit run runs unit-cats) was one cause: the stamp-audit hook hid Homebrew's sitecustomize. LE-L12 (#1351, [wave-loose-ends](../archive/history/wiki/projects/wave-loose-ends.md)) fixed it; both jobs pass in a fresh subagent worktree under Homebrew Python 3.13. The group D split of `signal_coordinator.py` was accepted without a live test.
- **Organization:** the repo keeps growing faster than it gets simpler.
- **Subagents:** the 2026-11-27 rescore is the re-measure: `general-purpose` was 27% of chosen launches (target under 50%), so the 2026-12-05 count is dropped (owner, 2026-11-27).

How to measure again:
- Count commits since the last rescore with `git rev-list --count --since=…` and `--merges`.
- Count test functions with `git grep -c "def test_"`, outside `archive/`, `external/` and `reference/`.
- Get CI outcomes from `gh run list --limit 100`.
- Run `agent_launch_count.py --since … --until …` and use its first count.
- Take the report card from [code-quality-wave](../archive/history/wiki/projects/code-quality-wave.md).
- The Python file and test counts were not taken exactly as on 11-22, so treat those as approximate.

## Code quality

Line-weighted average over the graded source files, parked code left out. Owner, 2026-11-27: "leave parked code out of the report card. It shouldn't count against the grade: not in the line-weighted average, not in the C/D counts, not in 'files read'. Show parked files apart (listed, not graded) so they don't vanish from view." Parked means everything under `jmri/layouts/hart/parked/` plus scripts that serve only the parked features (`hartlib.parked.PARKED`: nx, dispatcher, uss), such as `gen_ctc_track_plan.py`, `uss_switch_only_columns.py`, `nx_contract.py`, `reconcile_dispatcher_stations.py` and `ctc_logic_smoke.py`, each confirmed from its callers. A mixed file (`check_bean_comments.py`: live `main()` plus parked USS rules) is graded. Every card brief excludes parked files from the stats and adds a "Parked, not graded" list. Detail per wave, the owner's rulings and the files still at C+ are on [code-quality-wave](../archive/history/wiki/projects/code-quality-wave.md); the card with every file is https://claude.ai/artifact/2feCxg41LpAFfoP3e6Z8nE ("After wave 6 (final)").

| | Start (11-26) | Wave 1 | Wave 2 | Wave 3 | Wave 4 | Wave 5 | Wave 6 (11-27) |
|---|---|---|---|---|---|---|---|
| Average | 2.868 (B-) | 3.039 | 3.130 | 3.197 | 3.224 | 3.260 | 3.301 (B+) |
| C and D files | 63 | 32 | 15 | 1 | 1 | 2 | 2 |
| A-range files | 8 | 18 | 133 | 157 | 167 | 189 | 200 |
| Files read | 70 | 110 | 469 | 488 | 493 | 515 | 526 |

The final card covers 534 source files and 123,997 lines; the margin over B+ is 117 grade-point-lines. A cleanup must not lower the card: check fix PRs against the grade habits in `AGENTS.md` before merge (copied helpers, dates in comments, `from None`, `sys.exit` in library code), or have the files graded before merge. On 2026-11-27 the loose-ends round took the average from 3.301 to 3.298, and the fixes after it (#1361 pipefail, #1362 deploy gate) ended at 3.297, because each added copied shell blocks, dated text and long history comments and the regrade ran only after the merge. The owner stopped it: "we're backtracking now." The leftovers round regraded at 3.298, a B, 0.002 under B+. Do not open a fix-the-fix round just to recover grade points without asking the owner first.

## Data

The data review of 2026-11-25 set seven priorities for a long-term data plan; [ADR-039](decisions/ADR-039-data-masters-in-git.md) took them on, and the [data-masters](projects/data-masters.md) lanes did phase 1. Rescored on 2026-11-27 at `c948929a`: about 8 of 10 (B-), against roughly 4 (F) before ADR-039 (the first review gave no number).

| # | Recommendation (2026-11-25) | State on 2026-11-27 |
|---|---|---|
| 1 | A catalogue by kind of record: key, master, copies, outside tools | Done. `docs/data/entities.csv` has 43 kinds, each with which side wins during a session. |
| 2 | Column sidecars for every master, validated in `check.sh` | Mostly done. 29 sidecars; 20 check references into other files (35 in all). The `data-schemas` step in `checks.toml` runs `check_data.py`: 29 of 29 pass in 0.15 s. Hand-kept JSON masters have schema checks (L11). |
| 3 | Stable keys, assigned once, not tied to row order or public names | Done. `industry_id` and spots, train symbols, station and control point ids, block `id`; locos keyed on `roster_id`; `occupancy_bindings.csv` retired (L12); turnout control points come from `hartlib.places` (L15). |
| 4 | Drift reports: repo masters against STS, Operations Pro and JMRI | Phase 2, not started (owner, 2026-11-25). `make orient` shows what waits on a host to be ingested. |
| 5 | No spreadsheet as an input | Done. v86 is output only; the signal split, v85 and the industry routing matrix are archived. `tools/wiring/node_grid_svg.py` still draws the site's node grid from the owner's grid workbook (outside git, mapped as an unstructured input): a drawing, not records. |
| 6 | A read-only SQLite built from the masters | Phase 2, not started. |
| 7 | A database as master only when several people edit at once | Not done, as intended. `serve_portal.py`'s edit API for `archive.json` and `gallery.json` is the case to watch. |

Beyond the seven: the DecoderPro roster became a repo master (N8, #1220), and the places and devices follow-ups merged (N1, #1216).

Held back on 2026-11-27:
- Masters with no sidecar, so a bad row fails no check: the car master `ops/hart-ops/data/image_metadata.csv`, `wiring.csv`, `schematic/lcos_nodes.csv` and `schematic/sheets.csv`.
- Phase 2 has not started. The checks prove the masters agree with each other, not with what STS, Operations Pro and JMRI hold, which is where a session's data goes wrong.

If the data card is revisited, in this order:
1. Sidecars for the car master, `wiring.csv`, `lcos_nodes.csv` and `sheets.csv`.
2. Phase 2 drift reports per kind of record, starting with cars (`bin/cars compare` exists) and locos, then the direction each field flows.
3. The read-only SQLite from the masters, for questions across files and the site build (built, not committed: ADR-036).

How to measure again:
- Rows in `docs/data/entities.csv`; sidecars with `git ls-files '*.columns.csv'`, and the rows with a `refs` value.
- `python3 tools/ops/check_data.py`.
- Spreadsheet readers with `git grep -l -E 'load_workbook|read_excel' -- ':!archive' ':!*test*'`; a reader that only compares its own output (`write_inventory.py --check`) does not count.
- Each `entities.csv` master checked for a sidecar or a schema check.

## Website UX

Scores: D+, 6.8 (2026-11-28, first formal pass at `8515ccc7`), C, 7.3 (2026-11-28, after the [UX round](../archive/history/wiki/projects/ux-round.md), live at `5c392d9f`), C, 7.6 (2026-11-28, after part 2, live at `2f3c6cce`, nine areas), C+, 7.8 (2026-11-28, after the [follow-ups](../archive/history/wiki/projects/followups-handoff.md), live at `50a8b5ea`, colour contrast measured for the first time; each higher same-day score adds a point on the chart). Three `site-reviewer` agents with the UX lens split the site into navigation and hubs, the railroad content pages, and the crew and behind-the-scenes pages; each slice scores eight areas. Content and value is a ninth area, scored once for the whole site per audience (owner, 2026-11-28). The card is the mean of the nine, each area rounded to a half.

| Area | After part 2 | After the follow-ups | Measured after the follow-ups (2026-11-28, live at `50a8b5ea`) |
|---|---|---|---|
| Navigation and wayfinding | 7.5 | 8 | Slices 8.5, 7.5, 7.5 (the third provisional). Menu button at every width opens on Enter, Esc returns focus; search works; jump lists on plants, railroads, helix, history and 5 of 7 hubs; layout, photos, articles and roster have none. |
| Layout and readability | 7.5 | 8 | 2 of 92 pages scroll sideways at 375 px (library/chartiers-valley-railroads 817 px, library/repository-guide 459 px, a long URL and a code path); one h1 on every page. |
| Mobile | 7.5 | 7 | Slices 7, 6.5, 8. Footer links 42 px tall (19 before), 34 to 37 px wide; crew-sheet block targets under 32 px 22 (45); 755 non-inline targets under 40 px site-wide; the layout map's 146 dots are 12 px. |
| Accessibility | 8 | 8 | Skip link and main#main on 92 of 92; 0 images without alt; 8 visible tablists pass arrows, Home and End, wiring and tables-file with tabpanels. Contrast measured for the first time (axe-core): fails on 12 pages, 27 nodes (white on #f00 chips 4.0:1 on 10 pages, plants 4.38:1, railroads 3.99:1, pipeline map 3.27:1); 17 pages have unfocusable scrollers (a wider count than the 3 before). |
| Clarity for a first-time reader | 6.5 | 7 | Slices 7.5, 7, 7. 26 pages gloss codes on first use; crew sheets say Crew Instructions and Revision; about, articles, plants and railroads read with JS off. Still bare: crew/index (CK1, NVL, DS, YM), railroads (B&O, P&WV, PRR); photos and roster show nothing with JS off. |
| Consistency across pages | 6.5 | 8 | Header, footer, title, description, h1 and lang on 92 of 92 (89 of 94 before); cut plans, Publication Standards and the pipeline map now on the template; sentence case on h1 and title; one name, Plants. |
| Weight and speed | 8 | 7.5 | Median page with images 51 KB; 6 pages over 1 MB (layout-docs 3.5 MB, clinic 2.2 MB, schematic-maps 1.7 MB); logos 60 to 85% lighter as WebP. First full count of image bytes per page, so not a regression. |
| Links and errors | 9 | 9 | 0 dead internal links in about 4,000 targets on 92 pages; one dead external (a news.google.com newspapers link on two library pages). |
| Content and value | 8 | 8 | Visitor 7, crew member 8.5, model railroader 8, historian 8.5. 7 small conflicts, among them 1900 in the lede against 1899 a paragraph later, and two miles of rail against about 11 miles built. |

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
- Brief three `site-reviewer` agents with the UX lens on the same three slices against the live site, asking each for the eight areas scored with one measurement apiece.
- Content and value: one `site-reviewer` with the first-time reader and historian lens, site-wide, scored per audience (first-time visitor, crew member, model railroader, local historian), with claims checked against sources and conflicts between pages counted (owner, 2026-11-28).
- Pages without a description: `git grep -L 'name="description"' -- 'www/*.html'`, leaving out `scripts/` and `docs/html/`.
- With JS off: fetch the live HTML and read what shows.
- Overflow at 375 px with headless Chrome (a 375 px iframe or device emulation; say which); live weight and status with GET and HEAD only, summing image bytes per page. Keyboard: CDP key events on every `role="tablist"` and table scroller.

## Agent experience

How sessions and subagents work in the repo. B, 8.5 on 2026-11-27 (a review before the [cleanup](../archive/history/wiki/projects/ax-cleanup.md)); 8.5 on 2026-11-28 at `27e6f052` after #1388, refreshed in place to 8.3 at 04:20 on `06ddaddc` after #1392, #1396, #1397 and #1399, and again at 11:45 on `50a8b5ea` after the [follow-ups](../archive/history/wiki/projects/followups-handoff.md) (#1404, #1405, #1407, #1413, #1414), still 8.3 (B), then 8.5 (B) at 13:00 on `27f1d76c` after the AX round (#1419 to #1421, #1423, #1424), then 8.8 (B+) at 14:35 on `64f76a2d` after the process-budget round (#1428, #1432, #1435), from a `repo-auditor` (owner, 2026-11-28: the chart keeps one 11-28 point, 8.8; the 00:49 to 13:00 scores are on this page only) (the 7.5 point of the same day was removed in #1390; the owner took the 11:45 8.3 off the chart as an exception for this card, 2026-11-28, so 11-28 shows one point, 8.5).

Inferred on 2026-11-28 by a `repo-auditor` reading the commits just before and just after the round of 2026-11-25 (#1104 to #1107, #1109), on the same six areas: D-, 6.1 before at `21ed847c0`, and C-, 7.0 after at `a7273fd81`. Both are on the chart for 11-25: the 7.0 is higher, so it adds a point. Memory words and session-start times could not be measured for the past.

| Area | Before (`21ed847c0`) | After (`a7273fd81`) | Measured |
|---|---|---|---|
| Instructions | 6.5 | 7 | Root AGENTS.md 2,013 then 2,075 words; folder AGENTS.md in cats/ and ops/hart-ops/ only; no size cap. |
| Skills and agents | 6.5 | 6.5 | 9 skills, deploy 2,012 words, none capped; 8 agents; allow list about 16 to 25 lines (#1104). |
| Memory | 5.5 | 7 | 53 then 32 files, four facts into the wiki, a Now section on STATUS. |
| Session start | 5.5 | 7.5 | Only the worktree sweep, then the sweep plus `orient.py --short` (10 s limit) with claims and worktrees. |
| Shipping and merging | 6.5 | 7 | main_guard blocks main, force and --admin; no land, queue or ready; 101 then 146 guard, worktree and orient tests. |
| Housekeeping | 6 | 6.5 | The sweep removes merged worktrees (60, 61 tests); Claimed lines added; no progress-file pruning. |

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
2. Split `tools/agent/worktrees.py` (792 of 800 lines) before its next feature.
3. Clear the stale Coordinator line in the `monitor-lcos` worktree and the `ux-round` claim copies.
4. The owner's call on `agent-a5c0d1466fd80d878` and `agent-aac4222f7d3f8004b`: merged, each holding only an untracked PR-body draft.

How to measure again:
- Brief one `repo-auditor` with the six areas above and the last measurements, reading `origin/main`.
- `git worktree list | wc -l` and `| grep -c agent-a`; `ls .claude/progress | wc -l` and `find .claude/progress -maxdepth 1 -type f -mtime +1 | wc -l`.
- `wc -w` on each `SKILL.md`, `AGENTS.md` and memory file; `python3 tools/ops/orient.py --short` timed; the land, queue, triage, guard and housekeeping tests in `tools/audit/tests`.
- Friction per day: `python3 tools/agent/friction.py --since <date> --json` counts hook blocks by rule, land jobs that ended refused, main red or unwatched, and agents stopped at their turn limit; hand-resolved merge conflicts are not logged, so it does not count them.
- Its sources: the hooks' block log (`~/.cache/hart/hooks/blocks.jsonl`, written since 2026-11-28), the land results in `~/.cache/hart/land/` and the task notifications in the session transcripts; a day before a source existed reads 0.
- Outcomes over the last 7 days, weekly: `make report-cards` puts them under `cards.ax.outcomes` in its proposal, with the row for this table (`python3 tools/agent/agent_outcomes.py --json` alone). Land success is lane PRs (a `Lane:` line) merged, closed unmerged and re-landed; guard blocks are counted per rule, and the split into real and false is not measured because the block log records no override or later run; review findings and the share finding-verifier confirmed come from the merged PRs' `Reviewed:` lines; turn-limit stops come from the transcripts. The row goes into the table unscored and weighs on Shipping and merging.
