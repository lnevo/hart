# Data masters: phase 2, drift reports (2026-12-08)

Status: in progress (2026-12-08)

Goal: find where the repo's masters and the live tools disagree. Phase 2 of [ADR-039](../decisions/ADR-039-data-masters-in-git.md) is drift reports only: the owner dropped the read-only SQLite on 2026-12-08.

Plan: [data masters](data-masters.md) finished phase 1 on 2026-11-28. This phase restarts with reports that read the masters and the Operations Pro and STS snapshots, and change nothing. A database as master stays out until several people edit records at once.

## Lanes

| Lane | Job | Owns | Starts after | Agent, review |
|---|---|---|---|---|
| G1 Catalogue fix | `docs/data/entities.csv` rows 5 and 35 have unquoted commas: quote them. Add sidecars for `entities.csv`, `schematic/masts.csv` and `HART_CC_Waybill_Inventory.csv`. | `docs/data/entities.csv`, the three sidecars | this page | `general-purpose`; `/code-review medium` |
| G2 Drift reports | Loco and car drift reports against the Operations Pro and STS snapshots: ids and fields that differ, the side that wins per the catalogue. Read-only. | a new report script under `tools/ops/`, its test | G1 | `general-purpose`; `/code-review medium` |
| G3 Backup report | A report of the gitignored data and whether it is backed up, and a plan to prune the merged-plan cache. | `tools/ops/`, its test | this page | `general-purpose`; `/code-review medium` |
| G4 Page and docs | This page, the ADR-039 amendment, the data-masters, home and Open work lines. | `wiki/` | owner's decision | docs-keeper; no review |

## Rules for the lanes

- A lane edits only the files in its row. Each lane opens its own PR from its own worktree.
- No lane writes to STS, Operations Pro or a host. The reports read snapshots.
- Lane agents leave this page to the coordinator, who updates the table after each merge.
