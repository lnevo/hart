# Platform modularity (2026-12-09)

Status: done (2026-12-11)

Goal: give each of the seven domains of [ADR-044](../../../../wiki/decisions/ADR-044-platform-domains.md) (Core, Layout, Control, Operations, Documents, Site, Factory) its own home, a published interface and a check on its boundaries, inside this repository. The layout hosts are unchanged, and each move shows byte-identical outputs.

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
- W3 `paths` split (D12): merged (#2096). `hartlib.core.paths` (the checkout, main checkout, cache, `rel`), `hartlib.layout.paths` (the layout's files and `HART_TABLES`), `hartlib.control.paths` (`lcos_bridge`, `pulled_stores_dir`: the pulled Stores folder is Control's, and Core may name no domain folder) and `hartlib.ops.paths` (`car_images_final`). Boundary list 302 → 300.
- W3 shim removal: merged (#2098). W3 is done. The finder (`MOVED`, `SPLIT`, `python3 -m <old name>`) is gone and `hartlib.__all__` names the four subpackages; the renderers, the Mac dispatcher and the PanelPro smoke script use the new names, and both `mypy.ini` sections for old names are gone. Old names in strings and prose are renamed (wiki/decisions and wiki/projects keep theirs as history). D13: the site schematic re-rendered on the Mac with the moved renderers is pixel- and byte-identical to the approved PNG once its stamp is copied over, so it was re-stamped (its stamp hashes the renderers' source). W3's gate is met: `hartlib.core` names no domain folder. Left for later: `repo_guide_page.py` lists hartlib modules by file stem; keying it by subpackage changes the published guide page.
- W4 order, one domain per PR: Layout (small), Ops (with D14), Wiring (`tools/wiring` → `docs/wiring/scripts/`), Website, then the Layout generators (scope sent to the coordinator first). Most of `tools/ops` is factory code and moves in W5.
- W4 Website: merged (#2108). `tools/ops/check_fleet_gallery.py` → `www/scripts/`, no wrapper (CI and tests run it by path). Its two baseline rows follow the rename. A coupling to fix later: `tools/hartlib/tests/test_ops_masters.py` (Core) reads the checker's `ROAD_GAPS`.
- W4 Layout generators 5a: merged (#2110). `tools/anyrail` → `jmri/build/anyrail/` (Layout's own code beside `jmri/scripts`, not in it; coordinator's option A), no wrappers. 5b (`tools/schematic` → `jmri/build/schematic/`) follows in a fresh session. `tools/signal_twin` (Layout) is a later candidate for `jmri/build/`.
- W4 Layout generators 5b: merged (#2111). `tools/schematic` → `jmri/build/schematic/` (its `AGENTS.md` and `freeze_wiring.py` with it). The Python scripts get no wrappers (make, CI and tests run them by path); the one shell script, `build_panels.sh`, keeps a guarded wrapper at its old path. `panel_stamps.py` finds the repo root one level deeper; its read of `tools/audit/traced.py` is now a crossing the check sees, so Factory publishes `traced.py` (a crossing the old form hid, now declared; W5 carries this publish when `tools/audit` moves to `factory/`). Layout publishes `build_panels.sh`, which Factory runs, since the guarded wrapper left at `tools/schematic/build_panels.sh` hides its rename from git. `tools/signal_twin` stays a later candidate for `jmri/build/`.
- W4 Layout (small): merged (#2100). `tools/jmri` → `jmri/scripts/`, the three CATS scripts → `cats/scripts/`, `pull_tables*.sh` → `jmri/scripts/`, with wrappers at the five command paths (the CATS and `pull_tables` scripts); `tools/jmri` has none, since nothing outside archived pages names it. The CATS download stays in `tools/cats/` (gitignored, named by R18). Layout publishes the MQTT overlay and both `pull_tables` scripts, which the deploy and `orient` use. Boundary list 300 → 293.
- W4: `jmri/layouts/hart/operations` becomes a Layout published file in W4's ops PR (D14), so operations.py's crossing leaves the baseline.
- W4 Ops: merged (#2104). The 8 Ops scripts in `tools/ops` (`check_locos`, `check_roster`, `cs105`, `loco_roster_import`, `pull_ops`, `pull_roster`, `rebuild_publications`, `setup_car_cards_workspace`) → `ops/hart-ops/bin/`, with wrappers at the 6 old shell-script paths; the two Python checks have none, as CI, tests and `pull_roster.sh` run them by the new path. Ops publishes the 6 that hosts tests and the snapshot tool run. Layout publishes the operations folder (D14) and the roster, which `check_roster.py` reads. The boundary baseline drops 25 rows (293 → 268). `retired_keys.py` and `screenshot.py` stay Factory for W5.
- W4 Wiring: merged (#2106). `tools/wiring`'s scripts → `docs/wiring/scripts/`, no wrappers (make, CI and tests run them by path). `freeze_wiring.py` writes Layout's `wiring.csv` from Layout's generators, so it goes to `tools/schematic/` and moves with them in PR 5. The website publishes `www/assets/behind/lcos-node-grid.svg`, which a Wiring script writes. Rulings R35 to R37 keep their text; their scope follows the move.
- W5: done (#2113, #2121, #2123, #2127, #2129). `tools/agent`, `ci`, `audit`, `pipeline` and `status` are under `factory/`, the Factory `tools/ops` files under `factory/repo/`, and `tools/check.sh` is a wrapper. `main_guard` refuses when it cannot find `worktrees.py`; `push_gate`, `check_after_edit`, `inflight_warn`, `subagent_guard` and the worktree sweep find their scripts in `factory/` or `tools/`. #2123 (owner-approved): the untested rule skips docstring- and comment-only changes. Every W0 showed path text only. After the merges the portal cron ran clean, `watch-jmri-pr` passed and the nightly was dispatched.
- W7: done (2026-12-10). The caller sweep found no callers on the hosts or in the repo outside bookkeeping, and the owner OK'd deleting all 13 wrappers (5 Layout, 6 Ops, `build_panels.sh`, `check.sh`) in one PR. Done: #2134 (9cc2cbe) deleted them and their wrapper tests, added tests that run the moved scripts at their new paths, and added the `retired-paths` guard (`factory/audit/check_retired_paths.py`; the list is `factory/audit/retired_paths.csv`, which later moves append to).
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
| W3 | `hartlib.core` first, then the modules into `core`, `layout`, `ops` and `control` subpackages (D11), with re-export shims. Order: core, ops, control, layout in four cluster PRs, the `paths` split (D12), then shim removal; callers moved; shims removed last. Files: `tools/hartlib/src/hartlib/`, callers' import lines. Phase 2 | schematic-builder (`layout`), tool-fixer (the rest), high review | 4 to 6 PRs, about 2 days | #2055 (core, merged f43857b), #2071 (ops, merged 03b71cb), #2077 (control, merged 31f6726), #2080 (layout a, merged 96d1a11), #2082 (habits guard fix, merged c051d97), #2084 (layout b, merged b532215), #2093 (layout c, merged 1805769), #2095 (layout d, merged 514ef7c), #2096 (`paths` split D12, merged cf5f5c8), #2098 (shim removal, merged cee756e) | Done: 10 PRs merged; gate met |
| W4 | Moves, one domain per PR with `git mv` and thin wrappers at old shell script paths (Python scripts get none, so git and the ratchets see renames): `tools/ops` into `ops/`, `tools/cats` into `cats/`, `tools/jmri` into `jmri/`, `tools/wiring` beside `docs/wiring`, layout generators last; `.git-blame-ignore-revs`, `domains.toml`, Makefile targets and links updated. Phase 3 wave | tool-fixer, schematic-builder (layout) | 4 to 5 PRs, about 1 day | #2100, #2104, #2106, #2108, #2110, #2111 | Done: 6 PRs merged 2026-12-10 |
| W5 | `tools/agent`, `tools/ci`, `tools/audit`, `tools/pipeline` and `tools/status` under `factory/`; hooks, Makefile, CI workflows, skills and the `.cursor/` mirror updated. Also: Factory keeps publishing `traced.py` under its new path (5b, #2111), and the portal stops filing a takeover worktree as unowned (`tools/status/work.py` `lane_branches` drops `Takeover-` lanes; map their branch to the project as project work). Phase 3 wave, after W4 | process-engineer, high review | 1 to 2 PRs, about half a day | #2113 (portal), #2121 (pre-commit hook), #2123 (untested rule), #2127 (B), #2129 (C) | Done: 5 PRs merged 2026-12-10 |
| W6 | Packaging spike: a uv workspace with one `.venv` per worktree, tried against `tools/hartlib/README.md` ("Why not `pip install -e`"). A yes or no with evidence; nothing merges unless yes. After the Phase 1 gate | tool-fixer, advisor | 2 h | #2073 | done 2026-12-09 (a5789e3): No; the owner's rule that hartlib is never installed in a venv (R60) |
| W7 | Wrapper removal: list each thin wrapper W4 left at an old shell-script path (5 Layout, 6 Ops, `build_panels.sh`) and its callers in the repo and on the hosts (Pi and Windows package copies, cron jobs, services, the Mac desktop icons); move every caller to the new path; add a check that no tracked file names an old path; delete the wrappers in one PR with the owner's OK. After W5, which moves `tools/` again | tool-fixer, process-engineer (the check) | 1 to 2 PRs, about half a day | #2134 | done 2026-12-10 (9cc2cbe): 13 wrappers deleted; the retired-paths guard fails on any tracked file that names an old path |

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
- Each PR body starts "Lane <id> of archive/history/wiki/projects/platform-modularity.md", lists what needs the Mac under "Needs the Mac", and ends "Ready: <head sha>, review done" when it is ready.

## Retro

Agent outcomes: 31 lane PRs closed: 31 merged (29 re-landed), 0 closed unmerged; first-time share 0.06; 138 guard blocks (subagent_guard: git-write 27, interpreter-code 19, expansion-subcommand 19): 134 real, 4 false (1.3 a day); 13 review findings, 10 confirmed by finding-verifier (share 0.77); 0 turn-limit stops (2026-12-09 to 2026-12-11).

What worked:

- One domain per PR with `git mv`, and W0 before and after each move: every W0 showed path text only, so no move changed an output.
- Sweeping the hosts (Pi, Windows, the Mac's cron, LaunchAgents and desktop) for callers before deleting the wrappers: the owner OK'd one deletion PR on evidence, and the retired-paths guard (#2134) keeps the old paths from coming back.
- W6 as a time-boxed spike that ended in a recorded No (R60) instead of a half-built venv.
- Taking a hand-off from the progress file alone: the 21:15 update named the next step, the conditions and the open follow-ups.

What to fix, each a lane, a PR or none:

- The "29 re-landed" figure is a counting artifact: `agent_outcomes.py` counts every PR after the first on a lane id as a re-land, and this project ran planned series under one id (9 PRs as W3, 8 as W4, 6 as W5). The count should tell a planned series from a redo; an Open work item in `wiki/home.md`: none
- #2130: the `sync_main` hint told a builder to pass `KEEP=`, which `subagent_guard` refuses, so the coordinator had to finish the W5 B merge. The guard now says who passes `KEEP=`.
- Rerunning the W5 B rewrite script after a merge of main undid #2121's `tools/audit` fallback in `.githooks/pre-commit`. A one-off script, gone with the move: none
- #2088: lane briefs told builders to send findings to finding-verifier, which they cannot launch. Lane agents verify with `make triage`; the `brief_check` launch warning was removed in lane 18 (plan C).
- #2140: the Windows box sat idle while the Mac ran over load 8 for 108 to 232 minutes a day. The offload PR (owner's go, 2026-12-11) sends tests and panel checks there when the Mac is busy, runs unpushed commits remotely, and counts Windows slots in `make capacity CAN=heavy`.

