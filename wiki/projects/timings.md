# Timings (2026-12-22)

Status: active

Owner order, 2026-12-22: "fill all the timings". Every gap in the build times on the admin build-times page gets a series, a table or a named timer to add. The feed is `www/scripts/build_times_feed.py` (`www/admin/data/build-times.json`); raw data is the step-timings log (`.cache/hart/step-timings.tsv` in the main checkout, written by `factory/agent/`), `~/.cache/hart/build-times/` (GitHub runs and jobs), `~/.cache/hart/land/*.log` and the deploy logs.

## Lanes

| Id | What | Owner agent | State |
|----|------|-------------|-------|
| T1 | A `host=` word in the log's detail column; test isolation so tests never write the real log | process-engineer | open |
| T2 | This inventory; every gap whose raw data exists filled in the feed; plain labels for series 16-21; a per-point host from the detail column's `host=` word | site-builder | done, #3041 |
| T3 | Platform filter on the page (`hostOf()` in `www/admin/build-times.js`) | site-builder | #3040 |
| T7 | Cut list: every figure on the Engineering page and the admin build-times card counts only the runs since the latest change that moved it (`CUTS` in `www/admin/build-times.js`); `www/scripts/tests/test_timing_cuts.py` fails when a PR named in this table has no row | site-builder | #3047 |
| T8 | Cold split: the cold series cut at the first true cold run (#3060), so the cold medians count only cache-on runs; Windows cache-on series (not in the feed, see below) | site-builder | #3060 |
| T4 | Timing trees and new instrumentation: the items under "Needs a timer" | open, after T2 | open |
| T5 | Cache-off runs (not a baseline) of make static and make panels (3 each, host=mac); the site-check series in the feed; this page | site-builder | done, PR below |

Host in the feed: a point carries `"mac"`, `"windows"` or `"cloud"` as a trailing string after its time, seconds and extras, added only when the row's detail column (index 10) has a `host=mac`, `host=windows` or `host=cloud` word. The `via` column keeps `ready`, `static` and `check.sh`. Rows without the word have no host. CI series are GitHub runs and carry none.

## Inventory (feed of 2026-12-22)

| What runs | Series or table | Points | Raw data |
|-----------|-----------------|--------|----------|
| make ready, whole run | `ready-total`, `ready-attempts` (every try) | 764, 1494 | yes |
| make ready waits (heavy and golden slots, load, Windows slot) | `ready-wait`, `waits` | 763, 2243 | yes |
| make ready checks step | `ready-checks` | 743 | yes |
| make ready tests step | `ready-tests` | 763 | yes |
| make ready golden gate, build | `ready-golden`, `ready-golden-build` | 763, 210 | yes |
| make ready sub-steps (changed-tests, repeat-red, golden, ruff, mypy, habits, py-sizes, manifest, and the rest) | station tables `checks` and `unit` (`station_steps`) | log: about 1,100 rows | yes |
| the individual checks | station tables `static` and `checks` | log: about 140,000 rows | yes |
| make ready, docs-only path | `docs-checks` (new) | 27 | yes |
| make land | `land-total` (new, from the land logs), `land-merged-tree`, wait rows in `waits` | 1560, 54 | yes |
| golden warm after a landing | `golden-warm` | 68 | yes |
| make wt | `wt-created` | 27 | yes, growing |
| review rounds | `review-time` | 60 | yes, growing |
| make static, warm | `static-warm` | 12 | yes, growing |
| make static, cold | `static-cold` | 3 | the 3 lane T5 runs are cache off (`SCHEMATIC_CACHE=`), NOT a baseline; a real cold run is an empty `HART_CACHE_DIR` with the cache on |
| make panels, warm | `panels-warm`, `panel_steps` table | 35 | yes |
| make panels, cold | `panels-cold` | 4 | the 3 lane T5 runs are cache off (`SCHEMATIC_CACHE=`), NOT a baseline; a real cold run is an empty `HART_CACHE_DIR` with the cache on |
| unit test suites and each test | `test-timings.json` (tests page) | 10,465 tests | yes |
| GitHub PR checks | `ci-pr`, `ci-pr-runs`, `ci-pr-wall`, `ci-pr-slowest-shard`, `ci-pr-queue-wait` | 5039 to 5370, 2105, 1646 | yes |
| GitHub main pushes | `ci-main` | 2319 | yes |
| GitHub jobs | `ci-shard-1..3`, `ci-guards`, `ci-plan` (new), `ci-report-cards` (new), `ci-habits` (new), `ci-docs-light` (new), `ci-schematic-warm` (new), `ci-trim` (new) | 22 to 3259 (jobs are read for 14 days) | yes |
| GitHub steps | `ci_steps` table | per run | yes |
| CI time per landed PR | `ci-time` | 134 | yes |
| Website deploy (deploy-site) | `deploy-site` | 3 | writer exists; few real deploys since 12-22 |
| Pi deploy, Windows deploy, both | `deploy-pi`, `deploy-windows`, `deploy-pi-win` | 0 | none: the writers are in `flow_rows.py` but no deploy has run since |
| site check parts | `site-photo-early`, `site-photo-late`, `site-build-pages`, `site-search` (lane T5) | 0 until a check runs after #3043 | yes, from the `site-check` rows |

## Filled in lane T2

- `land-total`: every merged make land, start to merge, from `~/.cache/hart/land/` (1560 lands since 2026-11-28; older ones than the step rows).
- `docs-checks`: one point per docs-only make ready (wall time, cold or warm), from the `docs` rows.
- Six GitHub jobs as series: plan, report-cards, habits, docs-light, schematic-warm, trim.
- Plain labels for `ci-pr-runs`, `ci-pr-wall`, `ci-pr-slowest-shard`, `ci-pr-queue-wait`, `ready-attempts` and `ready-golden-build`.
- The per-point host (above).

## Filled in lane T5

- `static-cold`, `panels-cold`: three timed runs each on the Mac (host=mac) with the schematic cache off (`SCHEMATIC_CACHE=`, NOT a baseline), through `make static` and `make panels`. They are logged as `cold` and sit in the cold series; the page marks the panels history rows from 22 Dec "cache off" (lane label-cold; the 20 Dec point is a true cold). Lane T8 (#3060) cut the cold series at 2026-12-22 16:11 UTC, the first true cold run, so the cold medians no longer count them; the history rows still read "cold, cache off". Cache off repeats the sheet solve in every step. Medians, cache off: static 11 s (17, 11, 11), panels 653 s (629, 658, 653). A cold baseline is an empty `HART_CACHE_DIR` with the cache on (what the 12-20 and 12-21 profiles used); `SCHEMATIC_CACHE=` with an empty value is not that.
- The four site-check parts as series, with plain labels; a series with no rows is left out of the feed.

## Needs a timer (lane T4)

| Gap | Where the timer goes |
|-----|----------------------|
| Pi and Windows deploy rows | the deploy scripts write phase rows through `tools/hosts/deploy/timing.sh` (#3044, #3045); no deploy has run since, so `deploy-pi`, `deploy-windows` stay empty until one does |
| deploy-site count | rows exist; thin only because few deploys ran |
| sub-steps of the golden gate (per project build) | done in lane T6a: the driver is `factory/pipeline/snapshot_outputs.py` `snapshot()`/`run_step()`, called for base and head by `snapshot_golden.py` `cached()` (make ready runs it through `ready_tools.GOLDEN_GATE`; `golden_warm.py` after a landing). `snapshot_golden.record_steps` writes a `golden <step>` row per step built (mode `built`, `commit=`, `host=`, `run=` inside make ready), stamped when the snapshot ends; a step reused from the base writes none. Series `golden-step-<step>` (feed, `www/scripts/build_times_golden.py`), rows under MP 3 on the eng page |
| make ready, the `merge-main` and `start` parts | done in lane T6b: `merge-main` is a `ready-step` sub-step row (`factory/agent/ready.py`) and the series `ready-merge-main` (the 3 older `ready merge-main` rows count too); `start` and `merge` rows exist |
| make land parts (queue, CI wait, merge, post-merge) | done in lane T6b: `factory/agent/land.py` writes `land gates`, `land merge` and `land post-merge` rows, and its `wait land-queue` and `wait land-ci` rows now carry `pr=`; series `land-gates`, `land-queue`, `land-merge`, `land-ci`, `land-post-merge`, which follow each other and split `land-total` |
| unit suites per run | done in lane T6b: each suite row of one `make test` carries `unit-run=<id> suites=<n>` (`factory/agent/run_tests.py`); series `unit-run`, a whole run with every suite passed |

## Cold split and Windows (lane T8, 2026-12-22)

- True cold points (empty `HART_CACHE_DIR`, cache on, host=mac, worktree `timing-window`, 16:11 to 16:17 UTC): make panels cold 55, 54, 53 s, warm 13, 14, 14 s; make static cold 28, 27, 28, 26 s, warm 9, 9, 9 s. The three static warm rows were relabelled cold to warm by hand in the log. `CUTS` has a row for `static-cold` and `panels-cold` at that time; the cache-off runs stay in the history, labelled "cold, cache off" (`COLD_CACHE_OFF_FROM` and `_TO` in `www/admin/eng/index.html`).
- Windows cache-on series (host=windows, 2026-12-22 11:59 EST, 16-core WSL box): make static cold 54.0 s, warm 15.4 s (medians of 3); make panels cold 107.1 s, warm 26.8 s. The 372 log rows are only in the comment on PR #2780 (comment 7959842332). The feed reads the Mac's log in the main checkout and no Windows rows are in it, so none of these points are on the page. Needed: the Windows log file (or its rows) copied into a place the feed reads, a rule for merging two logs, and run rows for make static (the comment's rows are step rows). No such path exists; none was made.
- Windows warm `make static` rows are logged `cold`: make static does not write the schematic cache folder the label reads, so the folder is still empty on the second run. Read those rows by their time, not their label.
