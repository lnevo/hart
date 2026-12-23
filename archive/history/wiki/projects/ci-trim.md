# CI trim

Status: done (2026-12-22, last PR landed: KEEP, #3126; the owner keeps all 32 rows of the keep list, D1222-d180)
Goal: The lowest CI time that keeps only what is needed. No nightly runs, nothing run twice on the same tree, few dependencies.

Owner: orders of 2026-12-22 at 15:24 and 15:40, through the Superintendent. Lead: Chief Engineer.

## No time target

There is no target in seconds, on this page, in a brief or on any other page (owner, 15:40: "I'm not shooting for an arbitrary time; get the best we can"). Each lane is measured before and after. A lane stops when its next cut costs more than it saves, or loses coverage that nothing else gives.

## Rulings for every lane

- No nightly run as a safety net. Selection must be sound by itself.
- `changed_kind.py` and `path_gate` decide what runs; there is no test picker (D1222-f722, pick A). A push of a tree that already passed runs nothing; main's push run is the net after a path-gated PR run.
- Cut needless import fan-out: a change to `tools/hartlib/src/hartlib/root.py` selects 816 test files today.
- D1222-00b7: delete the 3 scan test methods that repeat their guards; the Mac runs no guards before `make ready`.
- A lane that changes a guard, an ADR or a workflow gets `/code-review high`.
- A PR body starts with `Lane <id> of ci-trim`.

## Sources

The advisor's CI plan (2026-12-22 15:04) and the JOB 46 replay of test selection on 359 PRs (2026-12-22 15:09) are in the Superintendent's cache, not in the repo. The JOB 46 setup numbers are on PR #2780.

## Lanes

| Lane | Work | Agent | PR | State |
|---|---|---|---|---|
| L1 | Delete the 3 duplicate scan test methods; drop the Mac's guards run before `make ready` (D1222-00b7) | tool-fixer | #3082 | Merged |
| L2 | One `needs(tree, base)` in `factory/ci/changed_tests.py`: no 40-file limit, a list of files that make everything run, a folder rule for bash and JS; the replay of 421 merged PRs and 57 red runs misses none. Review fixes: a package `__init__.py` fans out only when its code changes (owner, 16:50); the callers chain stops at direct namers; `shard_weights.tsv` and the `.mk` files leave the run-everything list | process-engineer | #3088 | Merged; picker removed in L20 (D1222-f722) |
| L3 | A passing run records its tree, also when the PR run was path-gated; a push of a recorded tree runs nothing; ADR-042 amended. Lands trusting full-path records only; gated records never count (D1222-f722) | process-engineer | #3104 | Merged |
| L4 | No nightly: the list of what else `nightly.yml` does goes to the Superintendent first | lead | | Done: split (D1222-21b3, pick A of JOB 49) into L4a and L4b (in L5) |
| L4a | End `nightly.yml`: the workflow, `nightly_due.py`, `changed_coverage.py`, the cards copy (the PR's `report-cards` job and `report-cards-warm` on push measure the same tree measures) and the portal's red-nightly line, with their tests and map entries. `random_order.py` stays: it runs by hand, `--contexts` serves repo-trim, and it is the base for L4b | process-engineer | #3096 | Merged |
| L5 | Trim: `path_gate` runs the named tests only, unit-portal and unit-guards selected per file, the plan job folded in, a slimmer join job, no pip for docs-light; L4b: the shard weights warning (`shards.py stale`, run by `nightly.yml`'s `weights` job until L4a) moves to the push plan job, and PR runs take the tests in shuffled order with a printed seed | process-engineer | #3109 | Done |
| L6 | Report: which modules select the most tests, and why | repo-auditor | | Done: the fan-out is real imports; the costly edge is deploy tests importing `test_deploy_stage.py`; its two selector fixes went to L2 |
| L7 | Import cuts from L6: the deploy stage helpers and `GateHarness` out of `test_*.py` files, so a coordinator change selects 79 test-seconds, not 393 | tool-fixer | #3086 | Merged |
| L8 | Two required statuses with no join job | lead | | Dropped: with `check.yml` as it is, every split still needs a join, so it saved only the join's own setup; a slimmer join is in L5, and branch protection stays as it is (JOB 50) |
| L9 | Deploy tests: tests that run the same script path are merged into one run; cases another test proves are deleted; rulings enforcers kept by name | tool-fixer | #3092 | Merged |
| L10 | The boundaries baseline lets a row move with its code, one for one and within its domain (ADR-044 amended); L7's step 2 redone: an edit to `test_deploy_preflight.py` selects 2 files, not 8 | process-engineer | #3089 | Merged |
| L11 | Completeness check: a traced full run, then for each of the 421 PRs any test that loaded a changed file but was not selected, and any job `path_gate` skipped whose traced inputs changed; zero both before L3 trusts gated records | tool-fixer | #3106 | Done as a measure (path_gate 0 misses, picker 17,660); trace tooling dropped, #3106 closed (D1222-f722) |
| L12 | The notice-only guards `habits` and `py-sizes` leave CI, `make ready` and `check.sh` (D1222-21ac, pick A); the scripts stay for the report cards; the two docstrings L10 left out go back | process-engineer | #3098 | Merged |
| L13a | Ship-process tests cut to fit the process (D1222-81c2): `make ready` and `make land` | process-engineer | #3101 | Merged |
| L13b | Ship-process tests cut to fit the process (D1222-81c2): worktrees and sessions | process-engineer | #3102 | Merged |
| L14 | Drop the rule that a change to a script of about 500 lines adds a test, its repeats and anything that enforces it (D1222-f54d) | process-engineer | #3095 | Merged |
| L15 | Delete the 6 test methods that repeat their guards (D1222-c83c) | tool-fixer | #3097 | Merged |
| L18 | Cut to fit, the L13 method (D1222-11ba): the heavy test files no lane touched; rulings enforcers kept by name; the four files PR #3090 changes go last | process-engineer | #3110, #3120 | Done |
| L2b, L3b | Picker follow-ups and trusting gated records | | | Cancelled D1222-f722 |
| L20 | Delete the test picker (D1222-f722, pick A): `changed_tests.py`, `make static TESTS=changed`, `needs_replay.py` and its reds list, with their tests; `green_tree.py` refuses gated records outright (no `TRUST_GATED`); main's push run stays the net after a gated PR | process-engineer | #3108 | Done |
| L17 | The report-cards job runs only when its inputs change (D1222-11ba); R59 wording to match; high review | process-engineer | #3118 | Closed: no saving, D1222-e27c |
| L20b | Delete `factory/ci/data_tests.py` and its tests (D1222-8b75); `unittest_command` moves into `unit_timings.py` | tool-fixer | #3115 | Done |
| L5a | `direction_breaks` reads the data folder when called (Chief Engineer's lane) | process-engineer | #3111 | Done |
| L19 | `guards.sh` time broken down and cut (D1222-11ba) | process-engineer | #3107 | Done |

L2, L3 and L5 all change `factory/ci/` and `check.yml`, so they run one after another.

L13a, L13b, L14, L17, L18 and L20b are led by Test Lead, since 2026-12-22 17:40; Test Lead lands their PRs. L13a, L13b and L14 merged 2026-12-22.

Tracked text files are inputs of the report cards (three privacy scans read every one), so the `report-cards` job runs on every pull request (D1222-e27c).

## Measures

| Stage | Docs PR | Code PR | Push of a passed tree | Push after main moved |
|---|---|---|---|---|
| Before (2026-12-22, from the owner and the desk) | all shards ran | about 1,500 test-seconds selected (owner); shard medians 109, 176 and 123 s (desk, 18:45) | full run | full run |
| After: net run 2026-12-22 20:13 to 20:17 | #3122: 110 s wall, 163 job-seconds, no test shards (docs-light 71 s, report-cards 57 s, guards 20 s) | #3123: 178 s wall, 434 job-seconds, shards 95, 106 and 93 s of test steps (294 s) | nothing runs (L3) | run 51215892533 at 4cafc0b78: 186 s wall, 475 job-seconds, shards 123, 98 and 96 s of test steps (317 s) |

The before code-PR figure counts the seconds of the tests the old picker selected; the after figures are GitHub step times, so the two are not one measure. The shards are now even (93 to 106 s against 109 to 176 s).

Mac side, same run: `make ready` 23 s for the docs PR and 29 s for the code PR (it runs no guards and no unit tests, L1). Hook overhead per tool call, median of 7 runs: Bash 251 ms (`main_guard` 77, `context_gauge` 61 + 56, `worktree_sweep` 58), Read 175 ms, Edit 231 ms; each hook is 55 to 77 ms, most of it the Python start.

## Keep list

The owner keeps every row (D1222-d180, 2026-12-22 20:38).

Every test or job that stays gets a line here with its reason. The list goes to the owner when the project ends.

| Test or job | Why it stays |
|---|---|
| `plan` (every PR and push) | Says which path the change takes (docs, light, full or passed) and finds the merged PR's run, so no job runs twice on one tree. |
| `guards` (every PR and push, except a passed push) | The only CI run of the guards. It runs beside `plan` and cancels a red PR run early. |
| `docs-light` (docs and light PRs) | The verdict for a change that needs no full run: the quick docs checks, and the check.sh jobs that read the changed files. |
| `schematic-warm` (full path, cache miss) | Solves the schematic once so the three shards restore it. It gives no verdict. |
| `check shard 1/3` to `3/3` (code PRs) | The only CI run of the unit suites and the non-guard static jobs. `factory/ci/shards.py` puts every job on one shard. |
| `check` (join; every PR and push) | The one required status check. It passes only when the guards, every shard and the report cards passed. |
| `report-cards` (every PR) | R59: stops a PR that drops a card or area below its letter. It runs on every PR since D1222-e27c. |
| `report-cards-warm` (push to main only) | Fills the cache PRs restore. It gives no verdict. |
| `shard-weights` (push to main only) | Warns on a push run when the shard weight table is over 30 days old or a job is off by more than half. It never fails a run. It replaced the nightly check (L4a). |
| `dependabot-automerge` (Dependabot PRs) | Arms auto-merge for minor and patch bumps. It is not a test. |
| `codeql.yml` (code PRs, push to main, weekly) | Security queries for Python, JavaScript and workflows. It runs only when a file CodeQL reads changed, and is not a required check. |
| Guards: `ruff` | Lint and format of every `.py` file. |
| Guards: `boundaries`, `data-readers`, `name-copies`, `hand-tables` | Code reaching across domains (ADR-044), scripts naming layout data files, stale renamed track names, new hand-typed tables of railroad names. |
| Guards: `agent-docs`, `rulings`, `retired-paths`, `docs-index` | Dead paths in agent docs and skill triggers (R41), a ruling with no enforcer or an owner mark with no ruling (R42, R76, R77), a moved path still named, a doc with no summary. |
| Guards: `tracked-policy`, `colour-literals`, `action-pins` | A tracked private or ignored file (R18), more colour literals on the site, a GitHub Action not pinned to a commit. |
| Static jobs: `mypy`, `ai-speak`, `public-text` | Type errors, AI-style phrasing, and private or banned wording on the public site (R26, R4). `public-text` also runs in `make ready`. |
| Static jobs: `panels-*` (16 steps) | Stale or unapproved panels, desks, masts, signals, SML and tables (R9, R63, R82). `panels-tables` is read by the deploy gate. |
| Static jobs: generated pages and data (`tables-browser`, `repo-guide`, `layout-index`, `layout-index-cats`, `layout-docs`, `jmri-additions`, `wiring-json`, `wiring-v86`, `levels-page`, `track-lengths`, `speedmatch-routes`, `hart-trains`, `crew-json`, `pipeline-map`) | A generated page or committed data file that no longer matches its source. |
| Static jobs: master data (`data-schemas`, `loco-refs`, `roster-locos`, `train-symbols`, `fleet-gallery`, `archive-catalogue`, `layout-runner`) | A master CSV or JSON against its schema (ADR-039), a loco or train with no master row, and the layout facts against `tables.xml`. |
| Static jobs: freezes and settings (`wiring-frozen`, `operations-settings`, `card-plugin-sync`, `binary-sizes`, `hartlib-not-installed`) | A frozen wiring edit, Operations Pro settings (R31), car-card plugin drift, a large binary, hartlib installed in a venv (R60). |
| Static jobs: process (`job-timings`, `report-card-points`, `coordinator-lines`, `home-projects`) | A repeated job with no timings (R75), a report-card point that traces to no script (R65), a project page with no lead, a stale Active projects line. |
| `unit-guards` (`factory/audit/tests`, `factory/ci/tests`) | The guards' own logic, the agent tools, CI selection and the Layout Editor build. The largest suite. |
| `unit-hosts` (`tools/hosts/tests`) | The deploy and host scripts, including the deploy gates (R1, R78). |
| `unit-portal` (`www/scripts/tests`) | The site builders. |
| `unit-schematic`, `unit-anyrail` (`jmri/build/schematic/tests`, `jmri/build/anyrail/tests`) | The panel and schematic builders, and the approval fingerprint (R9, R63). |
| `unit-jmri`, `unit-jmri-scripts` (`jmri/layouts/hart/scripts/tests`, `jmri/scripts/tests`) | The layout scripts and the scripts that run inside JMRI. |
| `unit-hartlib` (`tools/hartlib/tests`, `hartlib/layout/tests`, `ops/lib/hartops/tests`) | The shared library: device layers (R51), LCOS routes (R46), fingerprints (R66), Operations helpers. |
| `unit-cats` (`cats/scripts/tests`) | The CATS scripts. |
| `unit-hart-ops` (`ops/hart-ops/tests`) | Car cards, intake and publications. |
| `unit-mimic`, `unit-wiring` (`tools/mqtt-mimic/tests`, `tools/signal_twin/tests`, `docs/wiring/scripts/tests`) | The MQTT mimic, the signal twin and the wiring scripts. |
| Ruling-enforcer tests (named in `wiki/rulings.toml`) | Run on a PR even when the path gate skips their suite (`path_gate.py`). Each one is the named enforcer of a ruling. |
| Map drawing tests (`test_pipeline_map_draw`) | Run only when map code changed (`map_draw_gate.py`). |

## Hand-off

Every lane is in (2026-12-22 20:12): merged or done L1 to L7, L9, L10, L12 to L15, L18 to L20b and L5a; L11 done as a measure; L8 dropped; L17 closed (D1222-e27c); L2b and L3b cancelled. The net run is in Measures. The keep list is in and waits on the owner; then the page moves to archive. Side lane, low priority: the report-card recorder accepts a UX run measured at an older commit while the live site is unchanged (owner, D1222-2fcd: code only, no ruling). Left by L13a: `factory/ci/shard_weights.tsv` still lists the test files it removed; two defects seen in `factory/agent/ready.py`, not yet verified (the "left uncommitted" line drops the first letters of the first path; a rerun naming the old side of a committed move may be refused as "no change").
