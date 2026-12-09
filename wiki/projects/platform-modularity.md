# Platform modularity: seven domains, one home each (2026-12-09)

Status: active (2026-12-09: Phase 1 open)

Goal: Gives each of the seven domains of [ADR-044](../decisions/ADR-044-platform-domains.md) one home, a published interface and a check that holds its boundaries, inside this one repository. Nothing changes on the layout hosts, and every move shows byte-identical outputs.

Proposal and review: https://claude.ai/artifact/EDTjzksGJkV7qhYjPkPppf (the measurements, the target architecture and the six decisions below).

## Decisions (2026-12-09)

| # | Decision | Chosen |
|---|---|---|
| D1 | How far the reorganisation goes | Map first, then move the scattered pieces into existing folders; `jmri/` and `cats/` keep their names |
| D2 | Where the factory lives | One top-level `factory/` folder |
| D3 | Shape of the domain libraries | Subpackages inside `hartlib` |
| D4 | Domain list | Core, Layout, Control, Operations, Wiring and docs, Site, Factory |
| D5 | Packaging spike | Run it after Phase 1 |
| D6 | Pace | Phase 3 is a dedicated wave: other code lanes pause while its moves land back to back |

## Phases and gates

1. **Foundations** (W0, W1, W2): no behaviour change, runs beside other work. Gate: the snapshot command and the boundary check are green on main.
2. **Layer `hartlib`** (W3), one PR at a time. Gate: `hartlib.core` names no domain folder.
3. **Move code** (W4, W5), a dedicated wave. Gate: every move byte-identical (W0).
4. **Optional** (W6 after Phase 1; W7 later): decisions only.

## Lanes

| Lane | Job | Owns | Starts after | Agent, review |
|---|---|---|---|---|
| W0 Safety net | One command (`make snapshot`, or a mode of an existing one) that writes every generated output (`tables.xml`, both CATS desks, the USS panel, `GUIObjects.xml`, site data, publications) and a `tools/hosts/sync_hart_package.sh --stage-only` package to a folder, and compares two such folders byte for byte, naming each file that differs. Its tests. | the new command, its Makefile target, its tests | this page | `tool-fixer`; medium review |
| W1 Platform map | `domains.toml` (every tracked path to exactly one domain; each domain's published files), a test that every tracked path maps once, `wiki/platform.md`, the README rewritten around the domains, a "Platform" line in `wiki/home.md`. ADR-044's table corrected where the manifest differs. | `domains.toml`, its test, `wiki/platform.md`, `README.md` | this page | `docs-keeper` for the pages, `tool-fixer` for the manifest test; low review |
| W2 Boundary check | One check over Python imports and repo path strings that reads `domains.toml`, fails a PR only for a crossing it adds, and starts from a list of today's crossings that may only shrink (count in the PR). Also refuses a `hartlib` import in a script that imports `jmri` or `java`. Review `check_data_readers.py`, `check_devices_one_path.py` and the `path-edit` rule of `check_habits.py`; fold in what the new check duplicates, listing each with its catch count. Added to `tools/pipeline/checks.toml`. | the new check, its tests, its starting list, the checks it folds in | W1 | `process-engineer`; high review |
| W3 Layer `hartlib` | `hartlib.core` first; then the 66 modules into `core`, `layout`, `ops`, `wiring`, `control` subpackages, one subpackage per PR, re-export shims at the old names; callers moved; shims removed last. Core loses every path into another domain. | `tools/hartlib/src/hartlib/`, callers' import lines | Phase 1 gate | `schematic-builder` for `layout`, `tool-fixer` for the rest; high review |
| W4 Co-locate domains | `tools/ops` into `ops/`, `tools/cats` into `cats/`, `tools/jmri` into `jmri/`, `tools/wiring` beside `docs/wiring`, the layout generators last. One domain per PR, `git mv` only, `.git-blame-ignore-revs` updated, thin wrappers at old script paths for one release. W0 shows outputs and the stage-only package byte-identical. | the moved folders, `domains.toml` rows, Makefile targets, links | Phase 2 gate | `tool-fixer`; `schematic-builder` for the layout move; medium review |
| W5 Separate the factory | `tools/agent`, `tools/ci`, `tools/audit`, `tools/pipeline`, `tools/status` under `factory/`; hooks, Makefile, CI workflows, skills and `.cursor/` mirror updated. | the moved folders and every reference to them | W4 | `process-engineer`; high review |
| W6 Packaging spike | Try a uv workspace with one `.venv` per worktree against the reasons in `tools/hartlib/README.md` ("Why not `pip install -e`"). A yes or no with evidence; nothing merges unless yes. | a spike branch only | Phase 1 gate | `tool-fixer`; `advisor` second opinion |
| W7 Extraction review | Whether the general parts of `factory/` (worktrees, landing, capacity, report cards) become a plugin repository. Decision only. | none | W5, and `factory/` changing less than weekly | none yet |

## Rules for the lanes

- No lane deploys, acts on a layout host, publishes to MQTT or pushes to STS (R1, R2, R3). The stage-only package is built, never sent.
- A move changes no behaviour. Every Phase 2 and 3 PR shows W0's comparison (no file differs) in its body.
- During the Phase 3 wave no other code lane opens; docs-only and owner work go on. Each move lands before the next one starts.
- Host paths stay: the package still carries `cats/scripts/pi` and `cats/scripts/windows`, and `tools/hosts/tests/test_host_copies.py` keeps passing.
- A lane edits only the files in its row and opens its own PR from its own worktree (`make wt`). The lane table here is updated by the coordinating session, not by the lanes.

## Result

Filled in as lanes land: lane, PR, merge commit, what was learned.
