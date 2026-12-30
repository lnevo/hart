# Timings (2026-12-22)

Status: done (2026-12-22): every gap in the feed with raw data is filled; the Windows points and the Windows log are left open (see Left).

Goal: Fill every gap in the build times on the admin build-times page and cut the slow steps behind them. Make panels cold went from 192 s to 54 s and the ready tests step from about 96 s to 18 s.

Owner order, 2026-12-22: "fill all the timings". Every gap in the build times on the admin build-times page gets a series, a table or a named timer to add. The feed is `www/scripts/build_times_feed.py` (`www/admin/data/build-times.json`); raw data is the step-timings log (`.cache/hart/step-timings.tsv` in the main checkout, written by `factory/agent/`), `~/.cache/hart/build-times/` (GitHub runs and jobs), `~/.cache/hart/land/*.log` and the deploy logs.

## Lanes

| Id | What | Owner agent | State |
|----|------|-------------|-------|
| T1 | A `host=` word in the log's detail column; test isolation so tests never write the real log | process-engineer | done, #3044 |
| T2 | This inventory; every gap whose raw data exists filled in the feed; plain labels for series 16-21; a per-point host from the detail column's `host=` word | site-builder | done, #3041 |
| T3 | Platform filter on the page (`hostOf()` in `www/admin/build-times.js`) | site-builder | done, #3040 |
| T6a | A step-timings row and feed series per golden gate build step | site-builder | done, #3046 |
| T6b | Land phases, whole test runs and merge-main as series | site-builder | done, #3052 |
| T6 | Golden gate builds use the main checkout's cache folder: the ready tests step about 96 s to 18 s | unowned | done, #3027 |
| T7 | Cut list per series (`CUTS` in `www/admin/build-times.js`); removed by rerail W7b (2026-12-26): every figure counts from `CLEAN_START`, the end of ci-trim (#3120, 2026-12-23 01:11 UTC). History, the stringline and the fixed comparisons keep the older runs | site-builder | done, #3047; list removed |
| T8 | Cold split: cold medians count only cache-on runs (#3060); `CLEAN_START` is later than the first true cold run; Windows cache-on series (not in the feed, see below) | site-builder | done, #3060 |
| T4 | Timing trees and new instrumentation: the items under "Needs a timer" | site-builder | done, #3043, #3045, #3046, #3052; deploy rows stay empty until a deploy runs |
| T5 | Cache-off runs (not a baseline) of make static and make panels (3 each, host=mac); the site-check series in the feed; this page | site-builder | done, #3048 |
| label-cold | The page marks the cache-off cold series "cold, cache off" | site-builder | done, #3055 |
| golden-fix | Golden check follows the fingerprint's inputs and compares Office files by zip members | unowned | done, #3053 |
| drawn-twice | Make panels draws the three-level panel once, at pinned gaps: cold 192 s to 54 s | unowned | done, #3054 |
| job-timings | The job-timings check counts `deploy_phase`; deploy jobs off unprofiled | unowned | done, #3050 |
| timing-log-fix | The timings log stays in the main checkout when `HART_CACHE_DIR` moves; cold or warm read from the real schematic cache | unowned | done, #3057 |
| static-mode | make static logs cold or warm from its own scan caches | unowned | done, #3061 |
| byte-identity | R82: the plugin is not held to byte-for-byte output | owner ruling | done, #3058 |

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
| unit test suites and each test | per suite: `unit-run` and the step log. Per test: a local file, removed by rerail W7b | 10,465 tests on 2026-12-22 | per suite |
| GitHub PR checks | `ci-pr`, `ci-pr-runs`, `ci-pr-wall`, `ci-pr-slowest-shard`, `ci-pr-queue-wait` | 5039 to 5370, 2105, 1646 | yes; `ci-pr-slowest-shard` is the one `checks` job since 2026-12-30 |
| GitHub main pushes | `ci-main` | 2319 | yes |
| GitHub jobs | `ci-shard-1..3` (to 2026-12-30), `ci-guards`, `ci-plan` (new), `ci-report-cards` (new), `ci-habits` (new), `ci-docs-light` (new), `ci-schematic-warm` (new), `ci-trim` (new) | 22 to 3259 (jobs are read for 14 days) | yes |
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

- `static-cold`, `panels-cold`: three timed runs each on the Mac (host=mac) with the schematic cache off (`SCHEMATIC_CACHE=`, NOT a baseline), through `make static` and `make panels`. They are logged as `cold` and sit in the cold series; the page marks the panels history rows from 22 Dec "cache off" (lane label-cold; the 20 Dec point is a true cold). The cold medians start at `CLEAN_START` (2026-12-23), so they do not count them; the history rows still read "cold, cache off". Cache off repeats the sheet solve in every step. Medians, cache off: static 11 s (17, 11, 11), panels 653 s (629, 658, 653). A cold baseline is an empty `HART_CACHE_DIR` with the cache on (what the 12-20 and 12-21 profiles used); `SCHEMATIC_CACHE=` with an empty value is not that.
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

- True cold points (empty `HART_CACHE_DIR`, cache on, host=mac, worktree `timing-window`, 16:11 to 16:17 UTC): make panels cold 55, 54, 53 s, warm 13, 14, 14 s; make static cold 28, 27, 28, 26 s, warm 9, 9, 9 s. The three static warm rows were relabelled cold to warm by hand in the log. The medians start at `CLEAN_START`, after these runs; the cache-off runs stay in the history, labelled "cold, cache off" (`COLD_CACHE_OFF_FROM` and `_TO` in `www/admin/eng/index.html`).
- Windows cache-on series (host=windows, 2026-12-22 11:59 EST, 16-core WSL box): make static cold 54.0 s, warm 15.4 s (medians of 3); make panels cold 107.1 s, warm 26.8 s. The 372 log rows are only in the comment on PR #2780 (comment 7959842332). The feed reads the Mac's log in the main checkout and no Windows rows are in it, so none of these points are on the page. Needed: the Windows log file (or its rows) copied into a place the feed reads, a rule for merging two logs, and run rows for make static (the comment's rows are step rows). No such path exists; none was made.
- Windows warm `make static` rows are logged `cold`: make static does not write the schematic cache folder the label reads, so the folder is still empty on the second run. Read those rows by their time, not their label.

## Results

| What | Before | After | Source |
|------|--------|-------|--------|
| make panels, cold (Mac) | 192 s | 54 s (55, 54, 53; warm 13, 14, 14) | 2026-12-20 profile; 2026-12-22 window, empty `HART_CACHE_DIR`, cache on; fix #3054 |
| ready tests step (Stop 3, `ready-tests`) | 96 s median, 159 runs of 12-21 to the cut | 18 s median, 24 runs after it | feed series, split at #3027 |
| make static (Mac) | | cold 28, 27, 28, 26 s; warm 9, 9, 9 s | 2026-12-22 window |
| make static (Windows) | | cold 54.0 s, warm 15.4 s (medians of 3) | 11:59 EST window, main 1dd66099b787, host=windows, cache on; PR #2780 comment 7959842332 |
| make panels (Windows) | | cold 107.1 s, warm 26.8 s | same window |

Windows against Mac is now about 2.0x cold and 1.7 to 1.9x warm (panels 107.1/54 and 26.8/14; static 54.0/27 and 15.4/9). The 1.3x of 12-21 is out of date.

## Left

- The Windows points are not in the feed. It reads only the Mac log; it needs a copy of the Windows log, a rule for merging two logs and run rows for make static.
- The cache-off T5 points stay in history as "cold, cache off".
- The timing window ran twice. The first pass lost its rows because `HART_CACHE_DIR` moved the timings log (fixed in #3057). Three Mac static warm rows were relabelled by hand (fixed in #3061).
- `deploy-pi` and `deploy-windows` fill when a deploy runs.

## Feed files out of git (2026-12-25)

The owner asked that the main checkout stop showing the feed files as changed. `www/admin/data/build-times.json` and `test-timings.json` are gitignored (ADR-036, amendment of 2026-12-25). Each feed build keeps a copy in `~/.cache/hart/build-times/last-feed.json` and reads it when the feed file is missing (`www/scripts/build_times_last.py`). The site build, `serve_portal.py` and `make site-data` copy the newest feed in. Nothing under `www/` reads `test-timings.json`; the "tests page" this inventory named does not exist, so the file stays local.
