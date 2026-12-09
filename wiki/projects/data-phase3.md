# Data masters: phase 3, drift for the rest (2026-12-08)

Status: done (2026-12-08)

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

## Outcome

The data card went from B+ 8.7 to A- 9.1 (#1948), with the drift area from 6 to 9. `make drift LIVE=1` on main finds no differences, apart from 4 cars in STS that are not in the master, which the owner keeps listed.

| Lane | PR |
|---|---|
| H0 Drift package | #1928 |
| H1 STS | #1931 |
| H2 Operations Pro | #1930 |
| H3 Waybills | #1932 |
| H4 Live | #1936 |
| H5 Docs and rescore | #1939, #1948 |
| H6 Owner decisions after the live run: staging towns, printed labels, cars not ready for STS, Shenango cards 89 to 95 | #1944 |
| H7 Lane workflow: a fix round applies its brief (`apply: true`) | #1943 |
| Not a lane: 5 locos added to Operations Pro; Aristech Chemical and A. Stucki Company renamed in Operations Pro and the STS plugin settings; deployed to the Pi and Windows | #1935 |

Owner decisions on 2026-12-08: the Operations Pro names follow the public names; Shenango gets spurs K-1 and K-2 (placeholders, like McKees Rocks and McKeesport, which will be relabelled as the upper level is finished), coal in at K-1 and coke out at K-2; the receiver names on cards follow STS; card 42 is a covered hopper; card 95's via is `none`; printed labels keep their old party names and are not reprinted; cars not ready for STS stay out of it, HART 1776 until it has a real number.

## Left for later

- The 4 STS cars drift counts as not in the master: CO 377700, COST 1, COW 86, MOW 0017. All four are in the car master (2026-12-08). Drift counts them because `drift_kinds/sts.py` drops every MOW car from the cars it expects in STS, while the seed sends MOW equipment by `mow_equipment` (`external/sts-helpers/seed/hart_seed_config.json`); MOW 0017 is not in that list and STS codes it TA. Open: drift to expect the `mow_equipment` cars, and where MOW 0017 belongs.
- Shenango's 7 waybills print at the next `make waybills`; 4 have never been printed. To print all 7: `generate_cc_waybill_labels.py --shipments COAL-SHEN-BAILEY,COAL-SHEN-CONSOL,COKE-CLEV,COKE-CLEV-BULK,COKE-RELOAD-SHEN,COKE-USS,COKE-USS-BULK --record`.
- Cards 89 to 95 still need to reach the seed's frozen copy in `external/sts-helpers` (`docs/data/sidecars.md`).
- STS car code HM is mapped to Hopper without confirmation (`sts_car_codes.csv`).
- `sts_jmri_ops_settings.json` has no check; the JSON snapshots' contents are not compared.
