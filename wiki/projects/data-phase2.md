# Data masters: phase 2, drift reports (2026-12-08)

Status: done (2026-12-08)

Goal: find where the repo's masters and the live tools disagree. Phase 2 of [ADR-039](../decisions/ADR-039-data-masters-in-git.md) is drift reports only: the owner dropped the read-only SQLite on 2026-12-08.

Plan: [data masters](../../archive/history/wiki/projects/data-masters.md) finished phase 1 on 2026-11-28. This phase restarts with reports that read the masters and the Operations Pro and STS snapshots, and change nothing. A database as master stays out until several people edit records at once.

## Lanes

| Lane | Job | Owns | Starts after | Agent, review |
|---|---|---|---|---|
| G1 Catalogue fix | Quote the unquoted commas in `docs/data/entities.csv` rows 5 and 35; sidecar for `schematic/masts.csv` **Done** 2026-12-08 (#1880). The `entities.csv` and CC waybill inventory sidecars moved to G5b. | `docs/data/` | this page | `data-lane`; high review |
| G2 Drift reports | Loco and car drift against the Operations Pro and STS snapshots, read-only: `make drift` **Done** 2026-12-08 (#1879). | `ops/hart-ops/card_pipeline/drift.py`, `docs/data/drift.md` | G1 | `data-lane`; high review |
| G2b Drift follow-ups | Loco `type` drift checked (real: the snapshot is stale); the two snapshots' writers and readers in `docs/data/drift.md`. **Done** 2026-12-08 (#1900). | `drift.py`, `docs/data/drift.md` | G2 | `data-lane`; low review |
| G2c Engine snapshot retired | Retire `ops/hart-ops/data/OperationsEngineRoster.xml`, as the owner chose on 2026-12-08. Loco cards read `locos.csv`; the snapshot leaves `check_locos`, `loco-refs`, `drift.py`, the pipeline map and `entities.csv`. The owner approved the 5 changed loco cards; the stale `full_name` on 6 photo rows is blanked **Done** 2026-12-08 (#1919). | `engine_lookup.py`, those readers | G2b | `data-lane`; high review |
| G3 Backup report | `make data-backups` reports the gitignored data and its newest backup; the plan-merged cache is pruned **Done** 2026-12-08 (#1881). | `tools/hosts/gitignored_data_status.py`, `hartlib/layer_files.py` | this page | `tool-fixer`; high review |
| G4 Page and docs | This page, the ADR-039 amendment (SQLite dropped), the data-masters and home lines **Done** 2026-12-08 (#1877). | `wiki/` | this page | `docs-keeper`; low review |
| G5 Portal and JSON checks | The portal checks a save before writing it and writes the master first; new archive ids are unique across collections; schemas for `gallery.json`, `invites.json` (owner: keep it), share cards, provenance and the logo map **Done** 2026-12-08 (#1898). | `www/scripts/serve_portal.py`, `tools/ops/check_json.py` | G1 | `data-lane`; low review |
| G5b Leftovers | The `entities.csv` sidecar (with its `unit_decls.py` entry), the JSON check declarations and the `make drift` quoting **Done** 2026-12-08 (#1920). G6b's 8 re-keyed wiring ids got retired rows on #1912. The nodes dropped before node ids existed have no key to retire; git keeps their history. | `docs/data/`, `tools/ci/unit_decls.py`, `Makefile` | G6b, G7 | `data-lane`; high review |
| G5c Waybill inventory | A hartlib reader for the CC waybill inventory, then its sidecar **Done** 2026-12-08 (#1921). | `hartlib/waybill_inventory.py`, `cc_waybill_api.py` | G5b | `schematic-builder`; high review |
| G6a Stable node ids: master | `lcos_nodes.csv` gets `node_id` (`node:<area>-<level>-<letter>`) as its key; `node` becomes `address`; readers unchanged **Done** 2026-12-08 (#1902). | `lcos_nodes.csv`, `hartlib/lcos_nodes.py` | G1 | `schematic-builder`; high review |
| G6b Stable node ids: lists | `wiring.csv`, `mast_nodes.csv` and `switch_nodes.csv` name nodes by `node_id`; hartlib resolves the address; outputs byte-identical **Done** 2026-12-08 (#1912). | `hartlib/wiring.py`, `hartlib/hand_lists.py`, `tools/schematic/freeze_wiring.py` | G6a | `schematic-builder`; high review |
| G7 Retired keys | `docs/data/retired_keys.csv` (104 rows from history) and a check that no key is dropped without a row or reused **Done** 2026-12-08 (#1904). | `docs/data/retired_keys.csv`, `tools/ops/retired_keys.py` | G1 | `data-lane`; high review |
| G8 LAN addresses | The last LAN addresses leave `sts_jmri_ops_settings.json` and the Pi image's `wifi-watchdog`; values come from `tools/env/hart.env`. Reaches the Pi at its next image build or deploy **Done** 2026-12-08 (#1903). | those files, `hartlib/hosts.py` | this page | `tool-fixer`; high review |
| G3b View-cache prune | The prune deleted by full path so the read-only test guard stops failing **Done** 2026-12-08 (#1918). | `hartlib/layer_files.py` | G3 | `schematic-builder` |
| G10 Lane ids | The status portal reads lane ids without a hyphen (G7) **Done** 2026-12-08 (#1917). | `tools/agent/lanes.py` | this page | `process-engineer` |
| G9 Rescore | The data card from `origin/main` once the lanes are in, with the method unchanged; then one site deploy for the status portal. **Done** 2026-12-08 (#1923): 8.7 (B+), from 8.5. | `docs/report-cards/scores.json` (data only), `wiki/report-cards.md` | every lane | rescore workflow |

## Rules for the lanes

- A lane edits only the files in its row. Each lane opens its own PR from its own worktree.
- No lane writes to STS, Operations Pro or a host. The reports read snapshots.
- Lane agents leave this page to the coordinator, who updates the table after each merge.

## Left for later

- Drift reports cover locos and cars only. STS, trains, industries and waybills are not covered, and nothing is compared with the live hosts (data card, area 4, scored 6).
- `sts_jmri_ops_settings.json` has no check.
- Not checked: `make twin` after the wiring re-key (outputs byte-identical).
- A layout deploy is due for the hartlib changes (G6b, G5c); the site deploy publishes the rescore.
