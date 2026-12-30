# ADR-037 — One step manifest for the checks and the panels build

- **Status:** Accepted
- **Date:** 2026-11-25
- **Deciders:** lnevo

## Context

The pipeline's steps are written down by hand in several places: `tools/check.sh` and `tools/ci/docs_checks.sh` list the checks; `build_panels.sh`, its header, the wiki table, `test_build_panels.STEPS` and `panel_stamps.STEPS` list the panels steps; `pipeline_map.json` draws both. Checks exist to catch the copies disagreeing (map coverage, the stamps audit), and they have drifted anyway: 13 of the 35 checks have no edge to `check.sh` in the map, 11 more have one with no job name, the five panels guards have no edges, and three copies still say the masts step writes the device master, which stopped at naming-layers step 12. A read-only design study measured this; it is in [`archive/history/docs/pipeline-map/build-graph-design.md`](../../archive/history/docs/pipeline-map/build-graph-design.md).

## Decision

1. One manifest in TOML under `tools/pipeline/` (`checks.toml`, later `panels.toml`), read by a stdlib loader, `tools/pipeline/manifest.py`. TOML because `tomllib` is in Python 3.11 and later (the Mac, CI and the Windows box run 3.12 or 3.13), it keeps comments, and its blocks merge line by line.
2. `check.sh`, `docs_checks.sh`, the make panels step list and the map's script nodes and check edges are generated from it. A load error or an empty list fails the run.
3. The read trace stays what decides a skip. Declared inputs are checked against the trace (a warning first, then a failure in the weekly full run); they never replace it.
4. Unit-test jobs and the map's hand-kept file, host and human nodes stay out of the manifest; `pipeline_map.json` stays a committed source with generated lanes.
5. The migration goes in stages that each merge alone and leave everything green (design, section 5). The panels stage (`jmri/build/schematic/`) waits until the naming-layers work (ADR-033) is closed and unclaimed.

## Consequences

- A new check or panels step is written once. The registration checks shrink, and the regex scan of `check.sh` and `build_panels.sh` in map coverage goes.
- Splitting today's single `static` job into one job per check (stage 4b) lets an unchanged check skip after a commit and in CI, which it cannot today.
- Each job's stamp key must hold its own manifest entry, so that a changed command reruns that job; stage 2 tests this.
- The stage that converts the map's script nodes is a large JSON diff; it lands when `make orient` shows few open map changes.

## Amendment 2026-11-29: the map is derived, not committed

Owner's ruling (2026-11-29): the pipeline map stops being kept by hand. Nobody hand-edits a graph file, no merge driver is needed, and no check fails a pull request because the map is out of date. Everything that read the map keeps working. This replaces point 4's "`pipeline_map.json` stays a committed source".

- `docs/pipeline-map/pipeline_map.json` and its merge driver (`tools/ops/merge_pipeline_map.py`, `.gitattributes`) are removed. The graph is derived at run time by `tools/ops/build_pipeline_map.py` (`graph()`, `--json`) from the hand-kept declarations in `tools/pipeline/map/` (one TOML file per lane, the lanes in `domains.toml`, the Start presets in `presets.toml`; read by `tools/pipeline/map_sources.py`) and the two generated lanes (this manifest's, and the agent-doc lane). The declarations sit under `tools/pipeline/` rather than in each lane's code folder, which other agents own.
- A box lists the links out of it. The derived graph lists boxes lane by lane in file order, then each generated lane's: the layout breaks cycles in that order. Measured on the 763-box map, that draws about 4 percent wider than the old file order, at the same height.
- Every reader calls the derived graph: `pipeline_query.py`, `move_path.py`, `tools/ci/changed_kind.py` and `data_tests.py` (removed in L20b, D1222-8b75), the manifest loader (the declarations only, without the lanes built from it), the coverage check and the site build. Over the last 30 merged PRs, `changed_kind.py` picks the same verdict and the same light jobs, and `pipeline_query.py node` gives the same boxes and links for every changed path.
- Checks: `build_pipeline_map.py --check` fails only when the graph cannot be derived (a TOML error, a link to no box, a lane error) or a page fails to build, and when git still tracks the old graph file. A box whose path git does not track is a warning. `pipeline_map_coverage.py` warns on a script or output in no box (exit 1 only with `--strict`); a file in no box only makes `changed_kind.py` choose the full checks. An entry file that calls a file that is gone still fails.
- `tools/pipeline/map/presets.toml` alone is a light change; any other lane file is full, since `changed_kind.py` reads the boxes to choose the checks.

## Amendment (2026-12-04): the coverage check removed

`pipeline_map_coverage.py` and its `pipeline-map-coverage` step are deleted (lane P-L4 of [process-reset](../projects/process-reset.md)). Since the amendment above it only warned, and it had one catch in the 60 days before, on 2026-11-26 (669359a2c), while it still failed. A file in no box still makes `changed_kind.py` choose the full checks, and `test_agent_docs_map.py` still holds every agent doc to a box.

## Amendment (2026-12-04): no check-skipping stamps

Point 3 and the consequence "lets an unchanged check skip after a commit and in CI" are withdrawn (lane P-L4b of [process-reset](../projects/process-reset.md)). Every queued `check.sh` job runs every time, in CI and locally. `tools/ci/changed_kind.py` (docs, light or full) is the only thing that picks the job set, from the changed paths, and no state passes between runs. The manifest (points 1, 2, 4 and 5) stays.

Measured before the change (2026-12-04):

- CI, 123 successful runs: pull request runs that skipped 50 or more jobs (29 runs, a median 26 % of the jobs) took a median 239 s; pull request runs that skipped none (37 runs) took 231 s. Main's push runs, which traced and recorded the stamps, took 280 s (54 runs), about 50 s more.
- Only 32 of 69 full-path pull request runs skipped any job.
- The Windows box, 18 complete runs: a full run took a median 730 s; runs that skipped 78 to 175 jobs took 667 s. The skipped jobs were 98 to 426 of about 2,400 job-seconds, and 11 of the 18 runs skipped at most 2 jobs.
- The stamp code's own tests took 176 job-seconds in every full run.

What goes: the CI stamp restore, gate, record and save steps and the weekly skip guard (`tools/ci/stamp_gate.py`); the cache probe in the deploy gate (`tools/hosts/deploy/ci_pass.py` needs every shard passed and the `panels-tables` job run, as before); the local stamps, the trace of each job and the declaration audit (`check_stamps.py`, `stamps_cache.py`, `stamps_audit.py`, `stamp_audit/`) with their tests. The weekly full run stays, without the skip guard and the audit. The unit-job declarations move beside `changed_kind.py`, which reads them; they lose their trace audit. `tools/audit/tests/test_unit_imports.py` checks that every module a unit job's tests import lies under its declaration; the data files a suite reads have no such check. `tools/audit/traced.py` and `jmri/build/schematic/panel_stamps.py` stay: `make panels` uses them.

Residual risk: a unit suite that starts reading a data file its declaration does not name can be skipped on a light pull request. Main's full push run, which runs every job, is the net.

## Amendment (2026-12-15): pull requests skip unchanged deploy and layout unit jobs

The owner decided path-gating (D1214-12a6, phase 2 go D1215-446b): "every queued job runs each time" now holds for pushes to main, the nightly and weekly runs and workflow_dispatch, and on a pull request for every job but these. `factory/ci/path_gate.py` in the plan job of `check.yml` skips the unit-hosts, unit-jmri, unit-jmri-scripts, unit-schematic, unit-cats, unit-anyrail and unit-wiring jobs when no changed path is among their declarations in `factory/ci/unit_decls.py` (narrowed from traced runs of each suite). The guards, the report-cards and trim gates, every static step (the panels steps and the approval fingerprints among them), mypy, ruff, public-text always run. So does every test file `wiki/rulings.toml` names as an enforcer: `factory/check.sh` queues it on its own when its kind is skipped. A changed path that no declaration covers runs every job. The plan job's summary lists each skipped job and why.

Residual risk: a gated suite that starts reading a file its declaration does not name passes a pull request that breaks it. Main's push run, which runs every job, is the net.

Amendment (2026-12-20, D1220-0621): unit-hosts no longer declares all of `factory/`, only `factory/agent/` and `factory/mk/` (two of its tests run make) beside its other reads (`factory/ci/unit_reads.csv`). A traced run of `tools/hosts/tests` read no other `factory/` file but `factory/ci/` (declared through the runner group) and `factory/check.sh`; the one whole-repo scan, `test_jmri_cmd_writers.py`, enforces R74 and runs on every pull request. `ruff.toml` is declared by unit-guards, so a change to it alone skips the gated jobs; `.gitignore` is in the runner group, so a change to it runs every gated job by declaration instead of as an unknown path (git's view of each checkout follows it).

## Amendment (2026-12-21): CodeQL runs only when code changed

D1221-90c4: CodeQL is an advanced workflow (`.github/workflows/codeql.yml`) that starts on a push to main or a pull request only when a changed path is code (and on its weekly schedule), so the 2026-12-15 amendment's "CodeQL always runs" no longer holds; the languages and query suite match the earlier default setup.

## Amendment (2026-12-26, rerail W2b): the path gate gives way to a selection by kind

`factory/ci/path_gate.py` is gone. A full-path pull request whose changed files are all edits (git status M) of content files of the website or ops data, by ending (`factory/ci/path_kinds.csv`) runs the checks `factory/ci/select_checks.py` selects (the kind's base list, every step and unit job whose declared reads match a changed path, the guards, public-text, and every test and step a ruling names as its enforcer) as one shard of `check.sh` with `CHECK_ONLY` set to those names. A code path, layout path (`jmri/`, `cats/`), unmapped path, added, deleted, type-changed, renamed or copied path, empty list or any error runs every job on three shards, with no skip. `check` also compares the names the selection wrote and each shard planned with the results it passed. Main's push run still runs every job and is the net.

## Amendment (2026-12-30, D1229-3e42): CI no longer runs the tests of how a script behaves

The unit tests (every folder in `factory/ci/unit_folders.csv`; the car card, CATS and wiring tests since step 3) run where the script is changed and in a `check.sh` run off CI; `make ready` runs the ones that use a changed file, directly or through other files, worked out from the code at run time (`factory/ship_tests.py`, D1230-d7e1). CI runs only their files that `wiki/rulings.toml` names as enforcers, `test_private_hosts` among them, and `test_requirements_pins` (the torch and torchvision pins, for Dependabot), of the two deploy-gate files only four classes (D1230-c7af), and the docs-only path only the two of those that read docs. `docs_unit_tests.py`, `unit_extra.csv`, `unit_solo.txt`, `unit_batch.py`, the unit tests' declared reads (`unit_reads.csv`) and `ops/hart-ops/requirements-test.txt` are gone. CI runs what is left as one job, `checks`, not three shards: `factory/ci/shards.py`, its weights, `CHECK_SHARD` and the join of the shards' results are gone, and a pull request's selection sets the names that one job runs.

## Amendment (2026-12-30, D1230-890f): no selection by kind

The selection of the 2026-12-26 amendment is gone (`path_kinds.py`, `path_kinds.csv`, `kind_base.csv` and `CHECK_PLAN_ONLY`): a full-path pull request runs every job CI queues, as main's push run does. `factory/ci/select_checks.py` keeps only `--kept`, the list of unit test files CI runs. `job_summary.py` is gone too. It drew the job table on the GitHub run page and printed one `::error title=check.sh job <name> failed::` annotation per failed job, so a red pull request's checks page no longer names the failed job; the log of `checks` does. The deploy gate no longer reads the `panels-tables` job from CI's log: it runs G3 and G4 itself.
