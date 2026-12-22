# Timings (2026-12-22)

Status: active

Owner order, 2026-12-22: "fill all the timings". Every gap in the build times on the admin build-times page gets a series, a table or a named timer to add. The feed is `www/scripts/build_times_feed.py` (`www/admin/data/build-times.json`); raw data is the step-timings log (`.cache/hart/step-timings.tsv` in the main checkout, written by `factory/agent/`), `~/.cache/hart/build-times/` (GitHub runs and jobs), `~/.cache/hart/land/*.log` and the deploy logs.

## Lanes

| Id | What | Owner agent | State |
|----|------|-------------|-------|
| T1 | A `host=` word in the log's detail column; test isolation so tests never write the real log | process-engineer | open |
| T2 | This inventory; every gap whose raw data exists filled in the feed; plain labels for series 16-21; a per-point host from the detail column's `host=` word | site-builder | done, PR below |
| T3 | Platform filter on the page (`hostOf()` in `www/admin/build-times.js`) | site-builder | #3040 |
| T4 | Timing trees and new instrumentation: the items under "Needs a timer" | open, after T2 | open |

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
| make static, cold | MISSING | 0 | none: no cold run is logged |
| make panels, warm | `panels-warm`, `panel_steps` table | 35 | yes |
| make panels, cold | `panels-cold` | 1 | none beyond the one run |
| unit test suites and each test | `test-timings.json` (tests page) | 10,465 tests | yes |
| GitHub PR checks | `ci-pr`, `ci-pr-runs`, `ci-pr-wall`, `ci-pr-slowest-shard`, `ci-pr-queue-wait` | 5039 to 5370, 2105, 1646 | yes |
| GitHub main pushes | `ci-main` | 2319 | yes |
| GitHub jobs | `ci-shard-1..3`, `ci-guards`, `ci-plan` (new), `ci-report-cards` (new), `ci-habits` (new), `ci-docs-light` (new), `ci-schematic-warm` (new), `ci-trim` (new) | 22 to 3259 (jobs are read for 14 days) | yes |
| GitHub steps | `ci_steps` table | per run | yes |
| CI time per landed PR | `ci-time` | 134 | yes |
| Website deploy (deploy-site) | `deploy-site` | 3 | writer exists; few real deploys since 12-22 |
| Pi deploy, Windows deploy, both | `deploy-pi`, `deploy-windows`, `deploy-pi-win` | 0 | none: the writers are in `flow_rows.py` but no deploy has run since |
| site check parts (photo early, photo late, `_build_pages`, search) | MISSING | 0 | none |

## Filled in lane T2

- `land-total`: every merged make land, start to merge, from `~/.cache/hart/land/` (1560 lands since 2026-11-28; older ones than the step rows).
- `docs-checks`: one point per docs-only make ready (wall time, cold or warm), from the `docs` rows.
- Six GitHub jobs as series: plan, report-cards, habits, docs-light, schematic-warm, trim.
- Plain labels for `ci-pr-runs`, `ci-pr-wall`, `ci-pr-slowest-shard`, `ci-pr-queue-wait`, `ready-attempts` and `ready-golden-build`.
- The per-point host (above).

## Needs a timer (lane T4)

| Gap | Where the timer goes |
|-----|----------------------|
| make static, cold | `make static` already writes a `static run` row through `factory/agent/timed_run.py`; a cold run needs the schematic cache off (`SCHEMATIC_CACHE=`), so a scheduled or one-off cold run is the work, not new code |
| make panels, cold (n=1) | the same: runs with the cache off, on a schedule; the rows exist |
| site check: photo early, photo late, `_build_pages`, search | stage timers in `www/scripts/prepare_site.py` (its numbered stages; `_build_pages` is stage 1b) writing `site-check` group rows through `run_progress.record`, one per stage, with the check's whole run as a `run` row |
| Pi deploy, Windows deploy | `flow_rows.py` rows exist for `deploy pi` and `deploy win`; confirm the deploy scripts call them (no row yet) and add `via` |
| deploy-site count | rows exist; thin only because few deploys ran |
| sub-steps of the golden gate (per project build) | done in lane T6a: the driver is `factory/pipeline/snapshot_outputs.py` `snapshot()`/`run_step()`, called for base and head by `snapshot_golden.py` `cached()` (make ready runs it through `ready_tools.GOLDEN_GATE`; `golden_warm.py` after a landing). `snapshot_golden.record_steps` writes a `golden <step>` row per step built (mode `built`, `commit=`, `host=`, `run=` inside make ready), stamped when the snapshot ends; a step reused from the base writes none. Series `golden-step-<step>` (feed, `www/scripts/build_times_golden.py`), rows under MP 3 on the eng page |
| make ready, the `merge-main` and `start` parts | done in lane T6b: `merge-main` is a `ready-step` sub-step row (`factory/agent/ready.py`) and the series `ready-merge-main` (the 3 older `ready merge-main` rows count too); `start` and `merge` rows exist |
| make land parts (queue, CI wait, merge, post-merge) | done in lane T6b: `factory/agent/land.py` writes `land gates`, `land merge` and `land post-merge` rows, and its `wait land-queue` and `wait land-ci` rows now carry `pr=`; series `land-gates`, `land-queue`, `land-merge`, `land-ci`, `land-post-merge`, which follow each other and split `land-total` |
| unit suites per run | done in lane T6b: each suite row of one `make test` carries `unit-run=<id> suites=<n>` (`factory/agent/run_tests.py`); series `unit-run`, a whole run with every suite passed |
