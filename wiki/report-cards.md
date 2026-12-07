# Report cards

Five report cards in one place: the project as a whole, the code, the data, the website's UX and the agent experience. Each is a reviewer's judgment resting on the measurements beside it. Recommendations on these cards are kept for the next review; they are not owed work and are not in the Open work list.

The owner monitors the project through these cards and asks for updates when things change or at intervals, to catch slippage (owner, 2026-11-28). A category is rescored at most monthly, or when the owner asks; not after every run or at the end of a wave (owner, 2026-11-29). Every score is also kept in [`docs/report-cards/scores.json`](../docs/report-cards/scores.json), and the status portal's Work page (www.hartrailroad.com/status/work/, ADR-040 amendment of 2026-11-30) shows each category's latest score, its change and its history within a minute of a merge. The [`dashboard`](../.claude/skills/dashboard/SKILL.md) skill ([`report-cards.md`](../.claude/skills/dashboard/report-cards.md)) says how to rescore and check for slippage; `tools/agent/report_cards_page.py check` validates the file.

Every card shows its score as a letter with + or -, the number beside it (owner, 2026-11-28). A 4-point score (code quality) takes the grade-point cutoffs: A 4.0, A- 3.7, B+ 3.3, B 3.0, B- 2.7, C+ 2.3, C 2.0, C- 1.7, D+ 1.3, D 1.0, D- 0.7. A 10-point score takes the school percent cutoffs: A 9.3, A- 9.0, B+ 8.7, B 8.3, B- 8.0, C+ 7.7, C 7.3, C- 7.0, D+ 6.7, D 6.3, D- 6.0. A score under the lowest cutoff is F. `tools/agent/report_cards_page.py` holds the cutoffs; the page and the slippage lines take the letter from it.

## Project overall

The scores are a reviewer's judgment, and each one rests on the measurements in the table. Overall: C, 7.5 (2026-10-31, first pass), B-, 8 (2026-10-31, after the gates), B, 8.5 (2026-11-22), A-, 9 (2026-11-27, after the six code-quality waves), A-, 9.2 (2026-12-07 at `05b351e0`, after the process reset, P-L0 to P-L51; the mean of the six areas, 9.17).

| Area | 10-31 | 11-22 | 11-27 | 12-07 | Measured on 2026-12-07 at `05b351e0` |
|---|---|---|---|---|---|
| Knowledge and decisions | 9 | 9 | 9.5 | 9.4 | 39 ADRs (40 on 11-27, so one fewer). The computed proposal is kept. |
| AI instructions | 9 | 9 | 9.5 | 9.7 | Root `AGENTS.md` 43 lines and 500 words (65 and 980 on 11-27); 13 skills (8,479 words, the largest 1,329) and 13 named agents. The computed proposal is kept. |
| Workflow | 8 | 9 | 9 | 9.2 | Judged. 2,274 commits, 1,046 merges and 1 revert since 11-27. Median green CI run about 3.9 minutes (6 on 11-27). The last 100 runs: 46 passed, 0 failed, 3 cancelled, 49 skipped, 2 blank. The merge queue is unchanged. 4 of 21 lane PRs were re-landed. Up for faster CI and no failures. |
| Verification | 7 | 8.5 | 9 | 9.3 | 8,897 test functions in 529 test files (about 7,000 in 416 on 11-27); code card 3.479 (B+); 0 failed CI runs in the last 100. The computed proposal is kept. |
| Organization | 8 | 8 | 8.5 | 8.4 | 4 Python files over 1,000 lines (3 on 11-27): `railroad_facts.py` 1,508, `devices.py` 1,305 and a vendored `qrcode.js` at 2,297. 32 C and D files of 656 graded in the code card. The computed proposal is kept. |
| Subagents | 6.5 | 7.5 | 8.5 | 9 | Judged. `general-purpose` was 180 of 1,087 chosen launches for 11-27 to 12-07 (16.6%, 27% before, target under 50%), and 433 of 1,340 with skill forks (32.3%). Leaders: `finding-verifier` 573, `general-purpose` 180, `tool-fixer` 126. 18 turn-limit stops last week held it at 9. |

Held back on 2026-12-07:
- Knowledge and decisions, AI instructions, Verification and Organization are scored from the computed proposal (`make report-cards`); Workflow and Subagents are judged from git, `gh` and `agent_launch_count.py`.
- The CI median rests on the 46 green runs of the last 100; 49 were skipped.
- Session logs were read only for the launch count. Why 4 PRs were re-landed and the 18 turn-limit stops were not looked into.
- The Python file count, the two largest-file claims and the 11-27 baselines were not re-checked against the old tables.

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

Rescored on 2026-12-07: B+, about 3.44, an estimate on this hand-graded series (the owner chose this on 2026-12-07 over a new series or a regrade). No file was graded by hand. `make report-cards` grades with `tools/agent/report_cards_rubric.toml`; on the 534 files graded by hand on 11-27, taken at both commits, it gives 3.493, and 0.051 is taken off for its bias at `75d10992a`, the last hand-graded commit, which leaves 3.44.

| Area | 11-27 (hand) | 12-07 | Measured on 2026-12-07 |
|---|---|---|---|
| Line-weighted grade over the 534 hand-graded files | 3.298 | 3.44 (estimate) | Automatic grader 3.493 on the same 534 files, less its +0.051 bias at `75d10992a`. Not a hand grade. |
| All graded files, automatic grader (not comparable) | | 3.479 | 656 graded files and 167,218 lines at `05b351e0` (657 files, still 3.479, at `793dd77b5`); 460 A-range files, 32 C and D files; 5 parked files listed, not graded. Lowest: `speedmatch/analyze.py` 1.27, `tools/agent/worktrees.py` 1.34, `tools/status/work.py` 1.46, `speedmatch/pom_guard.py` 1.48, `tools/schematic/panel_stamps.py` 1.70. |

Why 3.479 and its 32 C and D files are not set beside 3.298:
- A different set: 656 files against the 534 graded by hand.
- A wider scale: the automatic grader uses more of the low end than the hand grades did, so its 32 C and D files do not compare with the hand count.
- Calibration: against the hand grades its mean absolute error is 0.029, with a +0.051 bias at the last hand-graded commit.

Held back on 2026-12-07:
- The 3.44 is an estimate, not a hand grade; no file was read by hand.
- The bias was measured at one commit (`75d10992a`) and is assumed to hold at today's.

How to measure again:
- `make report-cards COMMIT=origin/main`: the automatic grader (`tools/agent/report_cards_rubric.toml`) over every graded file, parked files left out. Record the line-weighted average, the graded files and lines, the A-range and the C and D counts, the parked files listed and the five lowest files.
- `make report-cards CALIBRATE=1`: the grader against the hand grades at each `[[calibration]]` commit; the difference at `75d10992a`, the last hand-graded commit, is the grader's bias.
- The estimate on the hand series: the grader's line-weighted average over the 534 files graded by hand on 11-27, taken at the commit measured, less that bias.

## Data

The data review of 2026-11-25 set seven priorities for a long-term data plan; [ADR-039](decisions/ADR-039-data-masters-in-git.md) took them on, and the [data-masters](projects/data-masters.md) lanes did phase 1. Rescored on 2026-11-27 at `c948929a`: about 8 of 10 (B-), against roughly 4 (F) before ADR-039 (the first review gave no number). Rescored on 2026-12-07 at `05b351e0`, after the process reset (P-L0 to P-L51): B, 8.5, with each area scored for the first time. The mean of the seven areas is 7.4; the card is moved up to 8.5 because the two phase 2 areas are parked on purpose and every phase 1 gap named on 11-27 is closed.

| # | Recommendation (2026-11-25) | 12-07 | Measured on 2026-12-07 at `05b351e0` |
|---|---|---|---|
| 1 | A catalogue by kind of record: key, master, copies, outside tools | 9.5 | `docs/data/entities.csv` has 47 kinds (43 on 11-27); each row has key, master, copies, outside tools and which side wins. |
| 2 | Column sidecars for every master, validated in `check.sh` | 9 | 44 `*.columns.csv` (29); `check_data.py` passes 40 of 40. The car master, `wiring.csv`, `lcos_nodes.csv` and `sheets.csv` now have sidecars. Still none for the generated `schematic/masts.csv` and the hand-kept `HART_CC_Waybill_Inventory.csv`. `devices_field.csv` and `devices_generated.csv` share `devices.columns.csv`. Hand-kept JSON masters have schema checks. |
| 3 | Stable keys, assigned once, not tied to row order or public names | 9.5 | Unchanged from 11-27: `industry_id` and spots, train symbols, station and control point ids, block `id`, `roster_id`. Not re-audited in depth; `entities.csv` lists a key for every kind. |
| 4 | Drift reports: repo masters against STS, Operations Pro and JMRI | 4 | Not started; phase 2 is parked ([data-masters](projects/data-masters.md)). The only compare tools are `card_pipeline/car_compare.py` (cars) and the speedmatch compare scripts. |
| 5 | No spreadsheet as an input | 8.5 | Two readers outside archive and tests: `tools/wiring/node_grid_svg.py` reads the owner's grid workbook (a drawing input, not records); `write_inventory.py` reads back only its own output for `--check`, which does not count. |
| 6 | A read-only SQLite built from the masters | 3 | Not started; no builder in the tree. Phase 2. |
| 7 | A database as master only when several people edit at once | 9 | Not done, as intended. `serve_portal.py`'s edit API for `archive.json` and `gallery.json` was not re-checked. |

Beyond the seven: the DecoderPro roster became a repo master (N8, #1220), and the places and devices follow-ups merged (N1, #1216).

Held back on 2026-12-07:
- `check_data.py` ran in a checkout 3 commits behind `05b351e0`; `git diff` showed no change to the checker, `docs/data` or the sidecars.
- Key stability (3) and the `serve_portal.py` edit API (7) were not re-audited; the JSON masters were not re-verified. Drift or SQLite work outside the tree was not looked for.
- The 8.5 is a judgment above the 7.4 mean of the areas.

Held back on 2026-11-27 (the four sidecars are done since):
- Masters with no sidecar, so a bad row fails no check: the car master `ops/hart-ops/data/image_metadata.csv`, `wiring.csv`, `schematic/lcos_nodes.csv` and `schematic/sheets.csv`.
- Phase 2 has not started. The checks prove the masters agree with each other, not with what STS, Operations Pro and JMRI hold, which is where a session's data goes wrong.

If the data card is revisited, in this order:
1. Sidecars for `schematic/masts.csv` and `HART_CC_Waybill_Inventory.csv`.
2. Phase 2 drift reports per kind of record, starting with cars (`bin/cars compare` exists) and locos, then the direction each field flows.
3. The read-only SQLite from the masters, for questions across files and the site build (built, not committed: ADR-036).

How to measure again:
- Rows in `docs/data/entities.csv`; sidecars with `git ls-files '*.columns.csv'`, and the rows with a `refs` value.
- `python3 tools/ops/check_data.py`.
- Spreadsheet readers with `git grep -l -E 'load_workbook|read_excel' -- ':!archive' ':!*test*'`; a reader that only compares its own output (`write_inventory.py --check`) does not count.
- Each `entities.csv` master checked for a sidecar or a schema check.

## Website UX

Scores: D+, 6.8 (2026-11-28, first formal pass at `8515ccc7`), C, 7.3 (2026-11-28, after the [UX round](../archive/history/wiki/projects/ux-round.md), live at `5c392d9f`), C, 7.6 (2026-11-28, after part 2, live at `2f3c6cce`, nine areas), C+, 7.8 (2026-11-28, after the [follow-ups](../archive/history/wiki/projects/followups-handoff.md), live at `50a8b5ea`, colour contrast measured for the first time; each higher same-day score adds a point on the chart), C+, 7.7 measured (2026-12-07 on the live site, after the process reset, P-L0 to P-L53: three slices and a content pass; not published, the card stays 7.8). Three `site-reviewer` agents with the UX lens split the site into navigation and hubs, the railroad content pages, and the crew and behind-the-scenes pages; each slice scores eight areas. Content and value is a ninth area, scored once for the whole site per audience (owner, 2026-11-28). The card is the mean of the nine, each area rounded to a half.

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

Held back on 2026-12-07:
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
- Brief three `site-reviewer` agents with the UX lens on the same three slices against the live site, asking each for the eight areas scored with one measurement apiece. The slices of 2026-12-07 (63 distinct pages: slice 1 shares seven hubs with slice 2 and the crew, behind, guides and operators hubs with slice 3):
  - Slice 1, navigation and hubs (15 pages): `/`, about, history, operators, behind, ai, build, crew, guides, layout, photos, articles, roster, helix, sitemap.
  - Slice 2, railroad content (21 pages): plants, railroads, helix, history, layout, photos, roster, articles, build, build/roadbed, build/track-plan, and the library pages chartiers-valley-railroads, kirwan-heights-industrial-district, neville-island-coke-cement-chemical-history, pittsburgh-ohio-valley-railway, pohc-line-industries, coke-making-in-beehive-ovens, pcc-pig-iron-1951, coraopolis-record-opinion, voices-of-the-pov, repository-guide.
  - Slice 3, crew and behind the scenes (38 pages): every page under /crew/ (the hub, ck1, colors, d749, dispatcher, industries, nvl, scale, tt23, yardmaster, maps/ and its barn, east-end, shenango, south-yard and west-yard pages, maps/archive/ and the same five under it), /behind/ (the hub, agents, bridge, jmri-additions, layout-docs, panel-evolution, signals, tables-file, wiring), /guides/ (the hub, auto-dispatcher, cats-ctc, uss-ctc) and /operators/ (the hub, cards, glossary).
  - Added on 2026-12-07 so every sitemap page is in a slice (the 35 the first pass left out). Slice 2 also takes the other library pages (car-cards-article, how-it-was-built-article, lcos-differences, lcos-sheets, operations-pro-article, opspro-showcase-guide, pipeline-map, schematic-maps-article, stl-studio-article, sts-operations-article) and /docs/ with the publication standards. Slice 3 also takes the ten /ai/ pages (clinic, construction, control, electronics, locomotives, mmr, operations, research, speed-runs, workshop), /ap/ (hub, log, opsig), /briefing/, the four build/files cut sheets, /exam/ (hub, run, answers) and /play/ (hub, answers).
- Content and value: one `site-reviewer` with the first-time reader and historian lens, site-wide, scored per audience (first-time visitor, crew member, model railroader, local historian), with claims checked against sources and conflicts between pages counted (owner, 2026-11-28).
- Pages without a description: `git grep -L 'name="description"' -- 'www/*.html'`, leaving out `scripts/` and `docs/html/`.
- With JS off: fetch the live HTML and read what shows.
- Overflow at 375 px with headless Chrome (a 375 px iframe or device emulation; say which); live weight and status with GET and HEAD only, summing image bytes per page. Keyboard: CDP key events on every `role="tablist"` and table scroller.
- axe-core (WCAG 2 A and AA rules, colour contrast included) on every live page of the slice, counting violations by rule and node; tap targets under 40 px at 375 px (every link, button and tab outside running text), per page.

## Agent experience

How sessions and subagents work in the repo. B+, 8.7 on 2026-12-07 at `2b6cc539e`, after the scores uplift (S-L1 to S-L14), down from B+, 8.8 on 2026-11-28; see the first 12-07 table below. Before it the same day: B, 8.65 (not published) at `793dd77b5`, after the process reset (P-L0 to P-L53) and its sweep. It replaces 8.25, measured that morning at `05b351e0` before the sweep and never published. Earlier: B, 8.5 on 2026-11-27 (a review before the [cleanup](../archive/history/wiki/projects/ax-cleanup.md)); 8.5 on 2026-11-28 at `27e6f052` after #1388, refreshed in place to 8.3 at 04:20 on `06ddaddc` after #1392, #1396, #1397 and #1399, and again at 11:45 on `50a8b5ea` after the [follow-ups](../archive/history/wiki/projects/followups-handoff.md) (#1404, #1405, #1407, #1413, #1414), still 8.3 (B), then 8.5 (B) at 13:00 on `27f1d76c` after the AX round (#1419 to #1421, #1423, #1424), then 8.8 (B+) at 14:35 on `64f76a2d` after the process-budget round (#1428, #1432, #1435), from a `repo-auditor` (owner, 2026-11-28: the chart keeps one 11-28 point, 8.8; the 00:49 to 13:00 scores are on this page only) (the 7.5 point of the same day was removed in #1390; the owner took the 11:45 8.3 off the chart as an exception for this card, 2026-11-28, so 11-28 shows one point, 8.5).

Inferred on 2026-11-28 by a `repo-auditor` reading the commits just before and just after the round of 2026-11-25 (#1104 to #1107, #1109), on the same six areas: D-, 6.1 before at `21ed847c0`, and C-, 7.0 after at `a7273fd81`. Both are on the chart for 11-25: the 7.0 is higher, so it adds a point. Memory words and session-start times could not be measured for the past.

| Area | Before (`21ed847c0`) | After (`a7273fd81`) | Measured |
|---|---|---|---|
| Instructions | 6.5 | 7 | Root AGENTS.md 2,013 then 2,075 words; folder AGENTS.md in cats/ and ops/hart-ops/ only; no size cap. |
| Skills and agents | 6.5 | 6.5 | 9 skills, deploy 2,012 words, none capped; 8 agents; allow list about 16 to 25 lines (#1104). |
| Memory | 5.5 | 7 | 53 then 32 files, four facts into the wiki, a Now section on STATUS. |
| Session start | 5.5 | 7.5 | Only the worktree sweep, then the sweep plus `orient.py --short` (10 s limit) with claims and worktrees. |
| Shipping and merging | 6.5 | 7 | main_guard blocks main, force and --admin; no land, queue or ready; 101 then 146 guard, worktree and orient tests. |
| Housekeeping | 6 | 6.5 | The sweep removes merged worktrees (60, 61 tests); Claimed lines added; no progress-file pruning. |

| Area | 12-07 `793dd77b5` | 12-07 `2b6cc539e` | Measured on 2026-12-07 at `2b6cc539e`, after the scores uplift |
|---|---|---|---|
| Instructions | 9.3 | 9.3 | Root `AGENTS.md` 500 words, 43 lines; the five folder `AGENTS.md` total 1,581 words (2,081 with root); `check_agent_docs` part of the proposal (root_agents_words 500). The proposed score is kept. |
| Skills and agents | 8.6 | 8.8 | 13 skills, 8,398 words; the largest, coordinate, is 1,248 words, under 1,300 (1,329 at `793dd77b5`); then dashboard 1,177 and deploy 1,125. 13 agent files in `.claude/agents`. The proposed score is kept. |
| Memory | 9 | 9 | 24 files, 4,549 words, the same as the 12-07 morning measure; `MEMORY.md` entries are one-line pointers. Judged from counts only. |
| Session start | 8.5 | 8.3 | `orient --short` 1.96, 0.96 and 0.91 s on three runs (0.6 s on the last card), about 10 lines. Two warnings: the process-reset ETA passed, and a stale Coordinator hart-26 line on a done page. One overlap line covering 14 files, 3 worktrees in progress. Sweep dry run 7.3 s, 1 removal due and 2 waiting (one held by a stale `http.server` process). Down on the warnings and the slower first run. |
| Shipping and merging | 8.5 | 8.6 | 830 tests pass in the 42 land, queue, triage, guard, housekeeping, worktree, sync-main, ready, friction and orient modules of `tools/audit/tests` (unittest, 316 s). `friction.py`: 12-06 68 lands and 12-07 29 lands, 0 refused, 0 main red, 0 unwatched, 0 turn-limit stops. Up on the first-time share (0.90 against 0.82) and the clean land days; held back by 18 turn-limit stops in the week and 357 unsorted guard blocks. |
| Housekeeping | 8 | 8.3 | 10 worktrees (10 on the last card), 1 named agent-a (`a0857abc`), the rest wf_ lanes, photos-weight and a detached review-1830; one stale holder (s-l10, an `http.server` pid) and `wf_c62e5062` due for removal. `.claude/progress` holds 81 entries (79 md, 1 archive folder, 1 lcos-advisor), up from 67; 0 older than `find -mtime +1` (15 on the last card) and 0 with `-mtime +0`. `tools/agent/worktrees.py` is 833 lines. Up on the old mockup JSON being gone; held back by the growing progress count and the stale holder. |
| Outcomes (7 days to 12-07) | | | 20 lane PRs merged, 0 closed unmerged, 2 re-landed (1761, 1804), first-time share 0.90; 530 guard blocks (interpreter-code 95, git-write 75, unresolved expansion 45): 89 real, 60 false, 357 not sorted, 24 from tests; 51 of 59 review findings confirmed (0.86); 18 turn-limit stops. |

The mean of the six is 8.7. SLIP: 8.8 on 2026-11-28 to 8.7. Against the 11-28 card, Housekeeping fell 9 to 8.3 (the progress folder went from one note to 81 entries), Memory 9.5 to 9, Skills and agents 9 to 8.8 and Session start 8.5 to 8.3; Instructions rose 8.5 to 9.3 and Shipping and merging 8.3 to 8.6. Against the unpublished 8.65 measured that morning at `793dd77b5`, it rose 0.05: the skill over 1,300 words and the old mockup JSON are fixed.

Held back on 2026-12-07 at `2b6cc539e`:
- No separate `repo-auditor` was briefed; the six areas come from the `make report-cards` proposal and measures run by hand. The proposal scored only Instructions and Skills and agents; the other four were scored by the session.
- The skills, agents and memory files were counted only.
- The worktree, progress and memory counts come from this machine, not `origin/main`; the test run was against the main checkout, which sat at `origin/main`. The skills count leaves out worktree copies and `external/`.
- Hand-resolved merge conflicts are not counted by any tool. The 357 unsorted guard blocks are not split into real and false; PRs 1716 and 1755 were not parsed for review lines.

Next, in this order: 1. sort the 357 guard blocks into real and false; 2. bring turn-limit stops down; 3. clear the stale `http.server` holder and the stale Coordinator line; 4. split `tools/agent/worktrees.py` (833 lines).

| Area | 11-28 14:35 | 12-07 `05b351e0` | 12-07 `793dd77b5` | Measured on 2026-12-07 at `793dd77b5`, after the sweep |
|---|---|---|---|---|
| Instructions | 8.5 | 9.3 | 9.3 | Root `AGENTS.md` 500 words and 43 lines (916 and 64 on 11-28); the five folder `AGENTS.md` 1,581 words (1,361); `check_agent_docs` OK. The computed proposal is kept. |
| Skills and agents | 9 | 8.6 | 8.6 | 13 skills and 8,479 words; the largest, coordinate, 1,329 words, over the 1,300 the last card held; then dashboard 1,177 and deploy 1,125. 13 named agents (10). The computed proposal is kept. |
| Memory | 9.5 | 9 | 9 | 24 files and 4,549 words (21 and 4,044); each index entry a one-line pointer. Unchanged since the morning. |
| Session start | 8.5 | 7.8 | 8.5 | `orient --short` 0.70, 0.61 and 0.63 s on three runs (3.3 to 5.2 s that morning, 0.68 s on 11-28), 10 lines, one warning (a Coordinator line out of place in the main checkout) and one overlap line. Sweep dry run 6.6 s with no removal due (5.2 s on 11-28). |
| Shipping and merging | 8.3 | 8.3 | 8.5 | 807 tests in the 42 land, queue, triage, guard, housekeeping, worktree, sync-main, ready, friction and orient modules of `tools/audit/tests` pass under `python3 -m unittest` (no pytest needed). `friction.py`: 12-06 68 lands and 12-07 8 lands, 0 refused, 0 main red, 0 turn-limit stops. Over the 7 days, 18 stops and 4 re-lands. |
| Housekeeping | 9 | 6.5 | 8 | 10 worktrees (51 that morning, 13 on 11-28), 9 agent-a: 4 in use or locked, 2 merged or closed with uncommitted work, two lcos lanes 2 and 31 commits ahead from 12-02 and 12-03. `.claude/progress` 67 files (49); 15 are older than the card's `find -mtime +1`, the same 15 as that morning: 14 lcos mockup JSON files from 12-02 and 12-03 and one hand-off note. |
| Outcomes (7 days to 12-07) | | | | 22 lane PRs closed: 22 merged (4 re-landed: 1761, 1790, 1797, 1802), 0 closed unmerged; first-time share 0.82; 469 guard blocks (interpreter-code 79, git-write 67, unresolved expansion 45), real or false not measured; 51 of 59 review findings confirmed by `finding-verifier` (0.86); 18 turn-limit stops; PRs 1716 and 1755 not parsed. |

The mean of the six is 8.65. SLIP: 8.8 to 8.65. Not published on the card: on 2026-12-07 the owner chose to publish only scores that improved, so the portal keeps 8.8 until the drops are fixed. Housekeeping fell 9 to 8: worktrees are back near the 11-28 count, but the progress folder went from one note to 67 files, and its 15 oldest files are lcos mockup JSON that the sweep does not prune. Skills and agents fell 9 to 8.6 for the 1,329-word skill. Session start is back to 8.5 and Instructions rose 8.5 to 9.3. The morning's 8.25 was mostly the 51 worktrees and the slow `orient`, both gone after the sweep.

Held back on 2026-12-07:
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
2. Split `tools/agent/worktrees.py` (792 of 800 lines) before its next feature.
3. Clear the stale Coordinator line in the `monitor-lcos` worktree and the `ux-round` claim copies.
4. The owner's call on `agent-a5c0d1466fd80d878` and `agent-aac4222f7d3f8004b`: merged, each holding only an untracked PR-body draft.

How to measure again:
- Brief one `repo-auditor` with the six areas above and the last measurements, reading `origin/main`.
- `git worktree list | wc -l` and `| grep -c agent-a`; `ls .claude/progress | wc -l` and `find .claude/progress -maxdepth 1 -type f -mtime +1 | wc -l`.
- `wc -w` on each `SKILL.md`, `AGENTS.md` and memory file; `python3 tools/ops/orient.py --short` timed; the land, queue, triage, guard, housekeeping, worktree, sync-main, ready, friction and orient tests in `tools/audit/tests`, run from that folder with `PYTHONPATH=. python3 -m unittest -b -q` on the modules whose names match (the repo runs its tests with unittest; pytest is not needed); `python3 tools/agent/worktrees.py sweep --dry-run` timed.
- Friction per day: `python3 tools/agent/friction.py --since <date> --json` counts hook blocks by rule, land jobs that ended refused, main red or unwatched, and agents stopped at their turn limit; hand-resolved merge conflicts are not logged, so it does not count them.
- Its sources: the hooks' block log (`~/.cache/hart/hooks/blocks.jsonl`, written since 2026-11-28), the land results in `~/.cache/hart/land/` and the task notifications in the session transcripts; a day before a source existed reads 0.
- Outcomes over the last 7 days, weekly: `make report-cards` puts them under `cards.ax.outcomes` in its proposal, with the row for this table (`python3 tools/agent/agent_outcomes.py --json` alone). Land success is lane PRs (a `Lane:` line) merged, closed unmerged and re-landed, leaving out a PR that changes only `wiki/projects/` pages (the coordinator's record of a lane); guard blocks are counted per rule, and the split into real and false is not measured because the block log records no override or later run; review findings and the share finding-verifier confirmed come from the merged PRs' `Reviewed:` lines; turn-limit stops come from the transcripts. The row goes into the table unscored and weighs on Shipping and merging.
