# Data masters: phase 3, drift for the rest (2026-12-08)

Status: active (2026-12-08)
Coordinator: hart-0a, since 2026-12-08 16:25

Goal: bring the data card's drift area (area 4, scored 6 on 2026-12-08) to an A. [Data phase 2](data-phase2.md) gave `make drift` locos and cars against the repo's copies. This phase adds STS, trains, industries, spots and waybills, and a live mode that compares the masters with what the Pi and STS hold now. The owner asked for it on 2026-12-08.

Plan: one report, `make drift`, with one module per kind, reading files. The live mode fetches read-only copies into a temporary folder outside the repo and refuses while the operating flag is set. The `wins_in_session` column of `docs/data/entities.csv` decides what counts as drift, so session state such as location, load and moves is left out.

## Lanes

| Lane | Job | Owns | Starts after | Agent, review |
|---|---|---|---|---|
| H0 Drift package | Split `ops/hart-ops/card_pipeline/drift.py` into a package with one module per kind and a shared report, output unchanged, so H1 to H3 can run side by side. | `ops/hart-ops/card_pipeline/drift*`, `tests/test_drift.py` | this page | `tool-fixer`; low review |
| H1 STS | `make drift` takes in what `make sts-compare` reports (STS locations, shipments, stations, jobs). The snapshot pull adds STS cars (GET only), so cars are compared with STS too. | the drift STS module, `ops/hart-ops/sts/sts_snapshot.py` | H0 | `data-lane`; high review |
| H2 Operations Pro | Trains (`trains.csv`) against `OperationsTrainRoster.xml` and `cats/data/hart_trains.csv`; industries and spots against `OperationsLocationRoster.xml`. | the drift trains and industries modules | H0 | `data-lane`; high review |
| H3 Waybills | `HART_Spot_Waybills.csv` against STS shipments in the snapshot and the CC waybill inventory. | the drift waybills module | H0 | `data-lane`; high review |
| H4 Live | `make drift LIVE=1`: read-only copies of the Pi's Operations Pro files and roster (ssh) and of STS (GET) into a temporary folder, then the same report. Refuses while the operating flag is set; writes nothing on a host or in the repo. | the drift live module, `Makefile` drift recipe | H1, H2, H3 | `data-lane`; high review |
| H5 Docs and rescore | `docs/data/drift.md` for every kind, then the data card rescored from `origin/main`, method unchanged. | `docs/data/drift.md`, `docs/report-cards/scores.json` (data only), `wiki/report-cards.md` | H4 | `docs-keeper`, rescore workflow |

## Rules for the lanes

- A lane edits only the files in its row. Each lane opens its own PR from its own worktree.
- No lane writes to STS, Operations Pro, JMRI or a host. Only H4 reads a host, and only with the operating flag clear.
- The report lists differences, and the owner decides each one.
- Lane agents leave this page to the coordinator, who updates the table after each merge.
