# ADR-044 — The platform is seven domains, each with its own home

- **Status:** Accepted 2026-12-09, amended 2026-12-09 (Factory's free reads; the package's `hartlib` copy; packaging: no; four subpackages), amended 2026-12-12 (Layout and Operations libraries become own packages), amended 2026-12-22 (a row moves with its code)
- **Date:** 2026-12-09
- **Deciders:** lnevo
- **Related:** amends [ADR-007](ADR-007-repository-layout.md) (target root) and [ADR-021](ADR-021-shared-library-and-switch-facts.md) (shape of `hartlib`); project [platform-modularity](../../archive/history/wiki/projects/platform-modularity.md)

## Context

A review on 2026-12-09, at `cda684b`, asked whether HART has the right architecture and modularity to keep growing as one repository. It found that one repository is not the problem. The internal layout is:

- **About 201,000 lines of non-test Python (358,000 with tests) and no named products.** The README lists ten folders. It does not say that they make up a layout control system, an operations system, a public website, documents, and the process tooling that runs the agents.
- **Each domain's code is in several folders.** Code is grouped by kind of file, so `tools/` holds most of it. Operations code is in `ops/hart-ops` and `tools/ops`; CATS code in `cats/scripts` and `tools/cats`; JMRI code in `jmri/scripts`, `jmri/layouts/hart/scripts` (174 Python files) and `tools/jmri`; wiring in `docs/wiring` and `tools/wiring`.
- **`hartlib` is imported by 27 components and reads several of their files back.** Its 66 modules sit in one flat package that mixes layout, operations, wiring and host logic, and several read other domains' files directly (`sts_car_codes.py` reads `ops/hart-ops/data`; `coordinator.py` reads a JMRI script; `paths.py` points into `cats/`, `external/lcos-bridge` and `ops/car-cards`).
- **The process tooling is about 36,500 lines of non-test Python.** It sits in `tools/agent`, `tools/ci`, `tools/audit`, `tools/pipeline`, `tools/status` and `.claude/`, beside the railroad code. The slim-down and process-reset waves cut rules and checks but kept this structure.

Non-test Python by today's grouping of folders (2026-12-09), not by the domains below:

| Folders | Lines |
|---|---|
| Layout code (`tools/schematic`, `jmri/`, `cats/`, `tools/anyrail`, `tools/signal_twin`, `tools/jmri`, `tools/cats`) | 50,800 |
| Process tooling (`tools/agent`, `tools/ci`, `tools/audit`, `tools/pipeline`, `tools/status`, `.claude/`) | 36,500 |
| Operations (`ops/`, `tools/ops`) | 25,900 |
| `tools/hartlib` | 17,000 |
| Website (`www/`) | 12,700 |
| Wiring (`tools/wiring`) | 5,300 |
| Hosts and MQTT (`tools/hosts`, `tools/mqtt`, `tools/mqtt-mimic`) | 4,900 |
| Everything else (`archive/`, scripts under `docs/`, the other `tools/` folders) | 48,400 |

Splitting into more repositories was considered and not chosen: ADR-019 brought hart-ops back in because the coordination cost of a separate repository was higher than its benefit, and the genuinely separate pieces are already submodules under `external/`.

## Decision

1. **Seven domains.** Each has a home (the folders in the table), a list of the files it publishes, and a rule for what it may use.

   | Domain | Home | Publishes | May use |
   |---|---|---|---|
   | Core | `hartlib.core`: paths, root, files, errors, XML round-trip, host settings; `tools/env` | the library | nothing of HART |
   | Layout | `jmri/`, `cats/`, `tools/schematic`, `tools/anyrail`, `tools/signal_twin`, `docs/jmri`, `docs/ctc` (not `history`), `docs/parked`, `docs/ops/stations`, `docs/ops/schematic-system-draft.*`; `jmri/lib/hartlayout` (target; H2 moves `hartlib.layout`) | `tables.xml`, panels, the device and switch masters, signal plans | Core |
   | Control | `tools/hosts`, `tools/mqtt`, `tools/mqtt-mimic`, `external/lcos-bridge`, `docs/hosts`; `hartlib.control` | the deploy package and stamp | Core; Layout's published files |
   | Operations | `ops/` (it takes in `tools/ops`), the rest of `docs/ops`, `external/sts-*`, `external/crew-call`; `ops/lib/hartops` (moved by H1, #2380) | car inventory, waybills, publications, STS data | Core; Layout's published files |
   | Documents | `docs/wiring`, `docs/ap`, `docs/benchwork`, `tools/wiring` | wiring documents | Core; Layout's published files |
   | Site | `www/`, `docs/website`, `docs/ctc/history`, `tools/ctc_history` | the public website | any domain's published files; nothing imports from it |
   | Factory | `factory/` (from `tools/agent`, `tools/ci`, `tools/audit`, `tools/pipeline`, `tools/status`), `.claude/`, `.cursor/`, `.github/`, `wiki/`, `docs/agent`, `docs/report-cards`, `docs/pipeline-map`, the root files (`README.md`, `Makefile`, `requirements.txt`, `LICENSE`, `mypy.ini`, `ruff.toml`) | checks, the PR flow, dashboards; `factory/data/entities.csv` (the catalogue of masters) | Core; its checks and tests (the `free_reads` globs) may read anything, its other files are judged like any domain's (amendment 2026-12-09); no product code imports it |

   `archive/` belongs to no domain: nothing in it runs. `tools/pipeline/map/domains.toml`, which already names the pipeline map's lanes, becomes the manifest: it maps every tracked path to exactly one domain and lists each domain's published files. Its ids were first the lane ids `hosts`, `website`, `agents` and `wiring`; R2 (#2251, 2026-12-11) renamed them to `control`, `site`, `factory` and `documents`, and Core is added. Documents is the name D10 of [repo-trim](../../archive/history/wiki/projects/repo-trim.md) keeps for the wiring domain. Where it and this table differ, the manifest wins and this table is corrected.
2. **Map first, move second.** The domains are declared over today's folders before any file moves. Then the scattered pieces move into their domain's existing folder, one domain per PR: `tools/ops` into `ops/`, `tools/cats` into `cats/`, `tools/jmri` into `jmri/`, `tools/wiring` beside `docs/wiring`, the layout generators last. `jmri/` and `cats/` keep their names. The moves land as one dedicated wave: other code lanes pause while they land back to back.
3. **Imports point down.** Core imports no HART code. A domain's library imports Core and no other domain's library. Product code does not import Factory code. Jython scripts that run inside JMRI do not import `hartlib` (ADR-021).
4. **Domains meet at published files.** A domain reads another's file only when the owner lists it as published in `domains.toml`. The declarations in `tools/pipeline/map/` record most of these edges today.
5. **`hartlib` becomes subpackages:** `hartlib.core`, `hartlib.layout`, `hartlib.ops` and `hartlib.control` (amended 2026-12-09: no `hartlib.wiring`, see below). Callers move one at a time behind re-export shims, which are removed when the last caller has moved. The two-line bootstrap stays.
6. **The factory gets one top-level folder, `factory/`**, so product and process changes separate in `git log` and in review. `.claude/`, `.cursor/` and `.github/` stay where their tools expect them. Whether parts of it become a plugin repository, as `model-railroad-skills` is, is decided later, once it changes less than weekly.
7. **One boundary check** reads `domains.toml` and checks Python imports and repo path strings. It fails a PR only for a crossing that PR adds. Today's crossings start in a list that may only shrink.
8. **Runtime paths do not change.** The deploy package, the JMRI user files and the CATS files on the Pi and Windows hosts keep their layout (ADR-007 amendment of 2026-11-12). Every move shows that the generated outputs and a `tools/hosts/sync_hart_package.sh --stage-only` package are byte-identical before and after. Amended 2026-12-09: the package may differ, as long as its host scripts run (see the amendment below).

9. **A packaging spike** (a uv workspace, one `.venv` per worktree) runs after the first phase and decides yes or no with evidence; nothing changes unless yes. Decided 2026-12-09: no (see the amendment below).

## Consequences

- The README and `wiki/platform.md` name the seven domains before the folders.
- A new cross-domain dependency is added to `domains.toml` and shows up in review.
- Moving a script still needs no edit to its bootstrap lines (they walk up to `tools/hartlib/src`). Old script paths keep thin wrappers for one release, as `cats/scripts/sync_hart_package.sh` does.
- ADR-007's target root gains `factory/`. ADR-021's "CPython tools use `hartlib`" holds; its modules now sit in subpackages.
- The work, its lanes and its gates are in [platform-modularity](../../archive/history/wiki/projects/platform-modularity.md).

## Amendment 2026-12-09: Factory's free reads

The owner chose that only Factory's checks and tests read any domain's files freely: they must look at everything to check it. Factory's other files, such as `tools/agent`, `tools/ops`, `tools/pipeline`, `tools/status` and the hooks, act on the repo and are judged like any domain's. `domains.toml` states this as the `free_reads` globs of the `factory` domain, and the boundary check reads them there. The crossings this added went into the starting list. The check lets a new row in when the base commit's copy of the file already made the reach and only the change to `domains.toml` made it a crossing.

## Amendment 2026-12-09: the package's `hartlib` copy

The owner ruled that the outputs are what must not change, not the package's bytes. Every move still shows that every generated output is byte-identical before and after. The `--stage-only` package may differ ("the package does not need to be identical"); the host scripts must run from the staged package. The first `hartlib` subpackage PR (#2055) showed this: `errors.py` and `files.py` moved into `core/` unchanged, and the package's `__init__.py` and `jmri_profile.py` changed only to load them from there. The `hartlib.control` PR moved `jmri_profile.py` itself: its relative imports go up a level, and the two profile scripts import it by its new name.

## Amendment 2026-12-09: packaging (decision 9)

The owner's verdict on the packaging spike (lane W6) is no: every CPython script keeps the `sys.path` bootstrap lines, and no uv workspace or per-worktree `.venv` replaces them. The reasons:

- About 330 call sites run plain `python3` (the Makefile, `tools/check.sh`, hooks, CI, other shell scripts and docs). Without the bootstrap each would stop with `ModuleNotFoundError` or would need the worktree's `.venv`.
- The host scripts run the system Python with no `.venv`, so they need the bootstrap anyway.
- The migration would touch about 1,000 files, about 910 of them only to remove the bootstrap.
- Cost was not the reason: a fresh worktree's `uv sync --frozen` took 0.2 s and about 5 MB.

The owner also ruled ([R60](../rulings.toml)) that `hartlib` is never installed in any Python virtual environment: no `hartlib = { workspace = true }`, no `-e tools/hartlib` or `tools/hartlib` line in a requirements file, no editable install and no `.pth` file that points at it. Venvs hold third-party packages only. Any interpreter then loads the `hartlib` next to the script, through the bootstrap, or stops with `ModuleNotFoundError`; it never loads another checkout's copy without an error, which matters because agents work in many worktrees. `tools/audit/check_hartlib_not_installed.py` (the `hartlib-not-installed` step) fails on a tracked packaging file that installs it; `tools/hartlib/pyproject.toml` stays, for editors and linters only. The third-party pins in the requirements files, and dependabot, are unchanged.

## Amendment 2026-12-09: four subpackages

The owner ruled that `hartlib` has no `wiring` subpackage. `wiring.py` and `wiring_rows.py` read and write `wiring.csv`, which is Layout's master (`jmri/layouts/hart/data`, published by Layout); Layout's device-map build calls them and they import Layout's device modules. In a Wiring-owned subpackage Layout's device-map build would import Wiring's library, and Layout may use only Core (the table above; decision 4 lets other domains read only what an owner publishes). They go into `hartlib.layout`, and `tools/wiring` reads them as Layout's published library. Decision 5 has four subpackages: `core`, `layout`, `ops` and `control`.

## Amendment 2026-12-12: the Layout and Operations packages

Decided in repo-trim Replan, Q3 and H0 (option A). The paper comes first; H1 and H2 of [repo-trim](../../archive/history/wiki/projects/repo-trim.md) move the code.

- **Where.** `hartlib.layout` becomes the package `hartlayout` in `jmri/lib/hartlayout/`. `hartlib.ops` becomes `hartops` in `ops/lib/hartops/`. Callers import `hartlayout.x` and `hartops.x`. `hartlib` keeps `core` and `control`. H1 (Operations, the pilot) moved `hartops` in #2380; until H2 (Layout) lands, the domain table names `jmri/lib/hartlayout` as the target.
- **Why.** Criterion 8 of repo-trim says `tools/` holds only Core and Control. Decision 5 left the Layout and Operations libraries in `tools/hartlib`, which put each domain's code in Core's folder.
- **How they load.** Nothing is installed (R60). A script's bootstrap lines add `tools/hartlib/src` and, where it imports them, `jmri/lib` and `ops/lib` to `sys.path`. A missing folder gives `ModuleNotFoundError`, as `hartlib` does.
- **Deploy package.** Unchanged. `tools/hosts/deploy/stage.sh` copies only `hartlib.control`, so neither move changes what reaches the Pi.
- **Imports.** Decision 3 holds: `hartlayout` and `hartops` import Core and no other domain's library.
- **Not chosen.** B: keep the `hartlib.layout` and `hartlib.ops` names as a namespace package spread over three folders. It hides where a module lives and makes a stray copy in another checkout easy to load. C: leave the code in `tools/` and reword criterion 8, which keeps the cause of the problem.
- **R60's scope.** The ruling's text now names the two packages. `check_rulings.py` accepts only scope globs that match a tracked file, so H1 adds `ops/lib/**` and H2 adds `jmri/lib/**` to R60's `scope` in the PR that creates the folder.

## Amendment 2026-12-22: a row moves with its code

Decided in ci-trim lane L10. A starting-list row may move with its code, one for one: a new row (B, target, kind) passes when the same PR removes a row (A, target, kind) with the same target and kind, A and B are in the same domain under this PR's `domains.toml`, and the base commit's copy of A made that reach. The check prints a notice naming the move, so the list still never grows.
