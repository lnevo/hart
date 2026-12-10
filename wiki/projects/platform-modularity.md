# Platform modularity (2026-12-09)

Status: active
Coordinator: Make takeover for platform-modularity, since 2026-12-09 17:20

Goal: give each of the seven domains of [ADR-044](../decisions/ADR-044-platform-domains.md) (Core, Layout, Control, Operations, Wiring and docs, Site, Factory) its own home, a published interface and a check on its boundaries, inside this repository. The layout hosts are unchanged, and each move shows byte-identical outputs.

## Why

A review on 2026-12-09, at `cda684b`, measured about 201,000 lines of non-test Python with no named products. Code is grouped by kind of file. Operations code sits in `ops/hart-ops` and `tools/ops`, CATS code in `cats/scripts` and `tools/cats`, and JMRI code in `jmri/scripts`, `jmri/layouts/hart/scripts` and `tools/jmri`. `tools/hartlib` is imported by 27 components, mixes layout, operations, wiring and host logic in 66 flat modules, and reads other domains' files directly (`sts_car_codes.py`, `coordinator.py`, `paths.py`). The process tooling (`tools/agent`, `tools/ci`, `tools/audit`, `tools/pipeline`, `tools/status`) and `.claude/` are about 36,500 lines beside the railroad code.

A split into more repositories was considered and not chosen: ADR-019 brought hart-ops back in, and the separable pieces are already submodules. The measurements and the reasons are in ADR-044.

## Decisions (2026-12-09)

| # | Decision | Chosen |
|---|---|---|
| D1 | How far the reorganisation goes | Map first, then move the scattered pieces into existing folders; `jmri/` and `cats/` keep their names |
| D2 | Where the factory lives | One top-level `factory/` folder |
| D3 | Shape of the domain libraries | Subpackages inside `hartlib` (`core`, `layout`, `ops`, `control`; no `wiring`, D11) |
| D4 | Domain list | Core, Layout, Control, Operations, Wiring and docs, Site, Factory |
| D5 | Packaging spike | Run it after Phase 1 |
| D6 | Pace | Phase 3 is a dedicated wave: other code lanes pause while its moves land back to back |
| D7 | Host package under a move | Generated outputs stay byte-identical. The host package may differ, as long as its host scripts run from the staged package ("the package does not need to be identical"; ADR-044 decision 8, wording fixed in #2077) |
| D8 | Factory free reads | Only Factory's checks and tests read freely (`free_reads`, #2054), as a fallback. The owner prefers the strictest rule |
| D9 | W6 timing | Run now, beside W3 |
| D10 | Phase 3 go | Given: W4 starts when the last W3 PR (shim removal) lands |
| D11 | `hartlib.wiring` | None: `wiring.py` and `wiring_rows.py` read and write Layout's `wiring.csv`, so they go into `hartlib.layout` (ADR-044 amendment, four subpackages) |
| D12 | `hartlib.paths` | Split by owner in its own PR after the layout clusters: the repo-root helpers to `hartlib.core.paths`, the layout constants to `hartlib.layout.paths`, `lcos_bridge` to control, `car_images_final` to ops; the old name keeps working until shim removal |
| D13 | Schematic stamp at shim removal | Re-render `HART_le_schematic.png` on the Mac after the two renderers move. Byte-identical to the approved PNG: re-stamp and land. Any pixel differs: stop, leave the PR unready, tell the coordinator; no re-stamp (2026-12-10) |
| D14 | `jmri/layouts/hart/operations` in W4 | Stays where it is (a runtime path) and becomes one of Layout's published files in `domains.toml`, so `operations.py`'s crossing leaves the baseline; in W4's ops PR (2026-12-10) |
| D15 | Agents-page refresh deploy | The site deploy after the agents-page refresh is pre-approved once voice-reviewer and site-reviewer have passed it (2026-12-10) |

## Phases and gates

1. **Foundations** (W0, W1, W2): no behaviour change, beside other work. Gate: the snapshot command and the boundary check green on main.
2. **Layer `hartlib`** (W3), one PR at a time. Gate: `hartlib.core` names no domain folder.
3. **Move code** (W4, W5), a dedicated wave. Gate: every move byte-identical (W0).
4. **Packaging spike** (W6), after the Phase 1 gate and independent of Phases 2 and 3: a decision only.

Phases 2 and 3 start only on the owner's go, through the coordinator. Phase 1's gate was met on 2026-12-09 (#2051, main green). Phase 2: the owner's go, 2026-12-09. Phase 3: the owner's go, 2026-12-09; it starts after W3's last PR lands.

## Next

- W3 layout cluster (d), the last 21 flat Layout modules: merged. Flat Layout modules left: 0; Layout publishes `hartlib/layout` only.
- W3 `paths` split (D12): in review. `hartlib.core.paths` (the checkout, main checkout, cache, `rel`), `hartlib.layout.paths` (the layout's files and `HART_TABLES`), `hartlib.control.paths` (`lcos_bridge`, `pulled_stores_dir`: the pulled Stores folder is Control's, and Core may name no domain folder) and `hartlib.ops.paths` (`car_images_final`). Boundary list 302 → 300.
- W3 after (a): layout clusters (b) device modules, (c) tables and store, (d) railroad and the rest; then the `paths` split (D12); then shim removal. Layout owns and publishes its flat modules by path until they move; each cluster deletes its lines and states the count left. Deferred to the shim-removal PR: the finder's `SPLIT` entry for `hartlib.paths` (each old name served from its owner, read-only) and two comments in host-package files that still say `hartlib.paths` (`panel_window_sizes.py`, `control/jmri_profile.py`), kept so the package changes only `__init__.py`; `tools/hosts/mac/dispatcher/dispatcher.py`'s `from hartlib import railroad_facts` and its `mypy.ini` section (it loads only with its Mac packages, and naming it in a test brings its helper's `raise SystemExit` under the import-exit habit); `hartlib.__all__` (it still names moved modules: `cats`, `names`, `parked`, `railroad`, `tables`); old module names left in strings (`run_panelpro_smoke_test.sh`'s `python3 -m hartlib.level_devices` and `python3 -m hartlib.parked features` and its test, argparse `prog=` and usage text, test fixtures that import an old name on purpose); the re-render and re-stamp of the site schematic under D13; mypy.ini's `render_le_layout` and `render_le_geometry` section (`from hartlib import level_masts`, `tables`); the finder's `python3 -m <old name>` alias (`_OldNames.get_code`, cluster b); render_le_geometry.py and render_le_layout.py still on hartlib.errors (and render_le_layout.py on hartlib.level_masts) (needs a Mac re-render of the HART_le_schematic.png stamp), and repo_guide_page.py keyed by stem (changes the published guide page).
- W4: `jmri/layouts/hart/operations` becomes a Layout published file in W4's ops PR (D14), so operations.py's crossing leaves the baseline.
- Agents-page refresh (hand-off): after W3–W5, report-card-ratchet and housekeeping-rest land, refresh www/behind/agents.html (counts, Kept-by tags, factory/ paths, dates; done work plain, open work tagged), voice-reviewer and site-reviewer at phone width, then deploy the site (owner pre-approved after reviews, D15).
- The three checks W2 folded in stay. Removing any of them needs the owner.

## Lanes

Each lane is a draft PR from a cloud session, on its own `agent/claude/<topic>` branch from `origin/main`; the coordinator lands it. ETAs are from the go.

| Lane | Work and files | Agent | ETA | PR | State |
|---|---|---|---|---|---|
| L0 | ADR-044, the decision. Files: new `wiki/decisions/ADR-044-platform-domains.md`, one row in `wiki/decisions/README.md`, the Active projects link and one Open work line in `wiki/home.md`. This page lands with it | docs-keeper | 20 min | #2039 | merged 2026-12-09 (6c03fca) |
| W0 | Snapshot of every generated output (`tables.xml`, both CATS desks, the USS panel, `GUIObjects.xml`, site data, publications) and a `tools/hosts/sync_hart_package.sh --stage-only` package into a folder, and a byte-for-byte compare of two such folders naming each file that differs. Files: new `tools/pipeline/snapshot_outputs.py`, new `tools/pipeline/tests/test_snapshot_outputs.py`. The Makefile target follows after #2035 merges, on the coordinator's word. Needs the Mac: one stage-only run to confirm the package snapshot | tool-fixer | 3 h | #2043, #2049 (make targets) | merged 2026-12-09 (7c4e272, 8a77377) |
| W1 | Domain map: every tracked path to exactly one domain, and each domain's published files. Extends the map's existing `tools/pipeline/map/domains.toml` (ids kept, Core added, labels led by the ADR names) instead of a new file. Files: `tools/pipeline/map/domains.toml`, its reader, new `tools/pipeline/tests/test_domains.py`, new `wiki/platform.md`, `README.md` rewritten around the domains, one line in `wiki/home.md` | docs-keeper (pages), tool-fixer (manifest, test) | 2 h | #2041 | merged 2026-12-09 (f286a15) |
| W2 | Boundary check over imports and repo path strings against `domains.toml`; folds in what it duplicates ([detail](#w2)). Files: new `tools/audit/check_boundaries.py`, its starting list and tests, one step in `tools/pipeline/checks.toml`, the folded checks. After W1 lands, with the coordinator's go | process-engineer, high review | 4 h | #2051 | merged 2026-12-09 (35e077e) |
| W2b | Factory read rule (option 3): `free_reads` key in domains.toml, a ratchet allowance for rows that a rule change creates, ADR-044 Factory row amended | process-engineer, high review | | #2054 | merged 2026-12-09 (da68de4) |
| W3 | `hartlib.core` first, then the modules into `core`, `layout`, `ops` and `control` subpackages (D11), with re-export shims. Order: core, ops, control, layout in four cluster PRs, the `paths` split (D12), then shim removal; callers moved; shims removed last. Files: `tools/hartlib/src/hartlib/`, callers' import lines. Phase 2 | schematic-builder (`layout`), tool-fixer (the rest), high review | 4 to 6 PRs, about 2 days | #2055 (core, merged f43857b), #2071 (ops, merged 03b71cb), #2077 (control, merged 31f6726), #2080 (layout a, merged 96d1a11), #2082 (habits guard fix, merged c051d97), #2084 (layout b, merged b532215), #2093 (layout c, merged 1805769), #2095 (layout d, merged 514ef7c); `paths` split (D12) in review | PR 8 of about 10 merged |
| W4 | Moves, one domain per PR with `git mv` and thin wrappers at old script paths: `tools/ops` into `ops/`, `tools/cats` into `cats/`, `tools/jmri` into `jmri/`, `tools/wiring` beside `docs/wiring`, layout generators last; `.git-blame-ignore-revs`, `domains.toml`, Makefile targets and links updated. Phase 3 wave | tool-fixer, schematic-builder (layout) | 4 to 5 PRs, about 1 day | | |
| W5 | `tools/agent`, `tools/ci`, `tools/audit`, `tools/pipeline` and `tools/status` under `factory/`; hooks, Makefile, CI workflows, skills and the `.cursor/` mirror updated. Phase 3 wave, after W4 | process-engineer, high review | 1 to 2 PRs, about half a day | | |
| W6 | Packaging spike: a uv workspace with one `.venv` per worktree, tried against `tools/hartlib/README.md` ("Why not `pip install -e`"). A yes or no with evidence; nothing merges unless yes. After the Phase 1 gate | tool-fixer, advisor | 2 h | #2073 | done 2026-12-09 (a5789e3): No; the owner's rule that hartlib is never installed in a venv (R60) |

Later, not a lane yet: whether the general parts of `factory/` become a plugin repository, once it changes less than weekly. Factory's free reads move to the strictest rule: checks and tests declare the paths they read (the owner's preference, 2026-12-09).

Later, not a lane yet: narrow Layout's published hartlib library to the modules other domains actually use (after W3).

## Lane detail

### W2

Boundary check: Python imports and repo path strings against `domains.toml`; fails a PR only for a crossing it adds; starts from today's crossings, a list that may only shrink; refuses a `hartlib` import in a script that imports `jmri` or `java`. Folds in what it duplicates of `check_data_readers.py`, `check_devices_one_path.py` and the `path-edit` rule of `check_habits.py`, each listed with its catch count. The `checks.toml` change is one step, on top of #2019's change. Tests: new `tools/audit/tests/test_check_boundaries.py`.

## Rules for the lanes

- No lane deploys, acts on a layout host, publishes to MQTT or pushes to STS (R1, R2, R3). The stage-only package is built and not sent.
- A move changes no behaviour. Every Phase 2 and 3 PR shows W0's compare (no file differs) in its body.
- Host paths stay: the package still carries `cats/scripts/pi` and `cats/scripts/windows`, and `tools/hosts/tests/test_host_copies.py` keeps passing.
- A lane edits the files in its row. The coordinator edits this table.
- Each PR body starts "Lane <id> of wiki/projects/platform-modularity.md", lists what needs the Mac under "Needs the Mac", and ends "Ready: <head sha>, review done" when it is ready.
