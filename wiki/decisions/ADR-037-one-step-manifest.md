# ADR-037 — One step manifest for the checks and the panels build

- **Status:** Accepted
- **Date:** 2026-11-25
- **Deciders:** lnevo

## Context

The pipeline's steps are written down by hand in several places: `tools/check.sh` and `tools/ci/docs_checks.sh` list the checks; `build_panels.sh`, its header, the wiki table, `test_build_panels.STEPS` and `panel_stamps.STEPS` list the panels steps; `pipeline_map.json` draws both. Checks exist to catch the copies disagreeing (map coverage, the stamps audit), and they have drifted anyway: 13 of the 35 checks have no edge to `check.sh` in the map, 11 more have one with no job name, the five panels guards have no edges, and three copies still say the masts step writes the device master, which stopped at naming-layers step 12. A read-only design study measured this; it is in [`docs/pipeline-map/build-graph-design.md`](../../docs/pipeline-map/build-graph-design.md).

## Decision

1. One manifest in TOML under `tools/pipeline/` (`checks.toml`, later `panels.toml`), read by a stdlib loader, `tools/pipeline/manifest.py`. TOML because `tomllib` is in Python 3.11 and later (the Mac, CI and the Windows box run 3.12 or 3.13), it keeps comments, and its blocks merge line by line.
2. `check.sh`, `docs_checks.sh`, the make panels step list and the map's script nodes and check edges are generated from it. A load error or an empty list fails the run.
3. The read trace stays what decides a skip. Declared inputs are checked against the trace (a warning first, then a failure in the weekly full run); they never replace it.
4. Unit-test jobs and the map's hand-kept file, host and human nodes stay out of the manifest; `pipeline_map.json` stays a committed source with generated lanes.
5. The migration goes in stages that each merge alone and leave everything green (design, section 5). The panels stage (`tools/schematic/`) waits until the naming-layers work (ADR-033) is closed and unclaimed.

## Consequences

- A new check or panels step is written once. The registration checks shrink, and the regex scan of `check.sh` and `build_panels.sh` in map coverage goes.
- Splitting today's single `static` job into one job per check (stage 4b) lets an unchanged check skip after a commit and in CI, which it cannot today.
- Each job's stamp key must hold its own manifest entry, so that a changed command reruns that job; stage 2 tests this.
- The stage that converts the map's script nodes is a large JSON diff; it lands when `make orient` shows few open map changes.

## Amendment 2026-11-29: the map is derived, not committed

Owner's ruling (2026-11-29): the pipeline map stops being kept by hand. Nobody hand-edits a graph file, no merge driver is needed, and no check fails a pull request because the map is out of date. Everything that read the map keeps working. This replaces point 4's "`pipeline_map.json` stays a committed source".

- `docs/pipeline-map/pipeline_map.json` and its merge driver (`tools/ops/merge_pipeline_map.py`, `.gitattributes`) are removed. The graph is derived at run time by `tools/ops/build_pipeline_map.py` (`graph()`, `--json`) from the hand-kept declarations in `tools/pipeline/map/` (one TOML file per lane, the lanes in `domains.toml`, the Start presets in `presets.toml`; read by `tools/pipeline/map_sources.py`) and the two generated lanes (this manifest's, and the agent-doc lane). The declarations sit under `tools/pipeline/` rather than in each lane's code folder, which other agents own.
- A box lists the links out of it. The derived graph lists boxes lane by lane in file order, then each generated lane's: the layout breaks cycles in that order. Measured on the 763-box map, that draws about 4 percent wider than the old file order, at the same height.
- Every reader calls the derived graph: `pipeline_query.py`, `move_path.py`, `tools/ci/changed_kind.py` and `data_tests.py`, the manifest loader (the declarations only, without the lanes built from it), the coverage check and the site build. Over the last 30 merged PRs, `changed_kind.py` picks the same verdict and the same light jobs, and `pipeline_query.py node` gives the same boxes and links for every changed path.
- Checks: `build_pipeline_map.py --check` fails only when the graph cannot be derived (a TOML error, a link to no box, a lane error) or a page fails to build, and when git still tracks the old graph file. A box whose path git does not track is a warning. `pipeline_map_coverage.py` warns on a script or output in no box (exit 1 only with `--strict`); a file in no box only makes `changed_kind.py` choose the full checks. An entry file that calls a file that is gone still fails.
- `tools/pipeline/map/presets.toml` alone is a light change; any other lane file is full, since `changed_kind.py` reads the boxes to choose the checks.

## Amendment (2026-12-04): the coverage check removed

`pipeline_map_coverage.py` and its `pipeline-map-coverage` step are deleted (lane P-L4 of [process-reset](../projects/process-reset.md)). Since the amendment above it only warned, and it had one catch in the 60 days before, on 2026-11-26 (669359a2c), while it still failed. A file in no box still makes `changed_kind.py` choose the full checks, and `test_agent_docs_map.py` still holds every agent doc to a box.
