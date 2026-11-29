# Data review: the plan (2026-11-28)

Status: parked (2026-11-28: a draft plan; no lane starts until the owner approves it)

A read-only review on 2026-11-28 (`repo-auditor`, Opus) looked at every hand-kept layout and operations master, CSV or JSON, for overlap, reuse and structure, and for readers that skip hartlib. Parked features were left out. The owner went through each finding the same evening; the rulings are below, then the lanes. It follows [data masters phase 1](data-masters.md) and [ADR-039](../decisions/ADR-039-data-masters-in-git.md).

## What the review found (checked against the files and the live STS)

- Layout masters are all read through hartlib. Many operations scripts open their masters directly (`build_hart_trains.py`, `crew_master.py`, `generate_waybill_cards.py`, `car_repo.py`, the loco scripts), and `tools/audit/check_data_readers.py` only scans `jmri/layouts/hart/data/`. Cars, the car and loco queues and `crew.json` have no hartlib reader.
- The repo describes traffic three times: the rule CSVs (`waybill_loads`, `waybill_parties`, `waybill_empty_returns`) feed the old HART-WB-001 deck; `HART_Spot_Waybills.csv` (87 rows) seeded STS (`external/sts-helpers/seed/generate_hart_seed.py` reads all of it); the live STS holds 72 shipments. Interchange is special only in the WB-001 generator. In STS every waybill is a shipment from one location to another.
- The labels the owner prints are HART-CCWB-001 (`generate_cc_waybill_labels.py`, the car-card sticker template, filled from STS shipments). The last sheet was `docs/print/waybills/HART_CC_Waybill_Labels_Session5_Missing.docx` (2026-11-08, 9 pairs, picked by hand). Its `--refresh` exports from `sts-docker-web-1`, the Mac's UAT STS, not the Pi. `HART_CC_Waybill_Inventory.csv` is the printed record: 70 shipments, last updated 2026-11-09, missing `COAL-SHEN-BAILEY` and `COAL-SHEN-CONSOL`.
- `crew.json` repeats each industry's history, traffic line, spot table and suppliers and customers. Its Aristech history (plasticizers; acrylic sheet came from other plants) disagrees with `industry_notes.csv` ("major producer of acrylic sheet"), and both may be true for different years.
- Industry names: live STS prints `A Stucki Co` and `Ferrel Gas`; `industries.csv` has `A. Stucki Co.` / `A. Stucki Company` and `Ferrellgas`; `industry_sheet.csv` and the `Industry` columns copy the STS spelling.
- Staging: `stations.csv` gives Brick Switches 1 and 3, `interlockings.csv` gives cp:brick 1, 3 and 5. Masts 2R and 6R are home signals at both ends of Track Brick-Plane. It is the only such conflict: at Barn, East End and Princess the station's extra switches are local (yard, engine house).
- The site's `www/scripts/layout_docs_labels.csv` names blocks with generic labels (Yard track Y2, Return loop RS-2, two "Double-track section" rows, "Main line (east)" on Brick-Plane at the west end) where the JMRI user names already match the prototype diagram (S-1, S-2, W-1, K-1).
- Missing column files: `wiring.csv`, `schematic/lcos_nodes.csv`, `schematic/sheets.csv`, `image_metadata.csv`, `car_queue.csv`, `loco_queue.csv`. `sheets.csv` lists stations by name. 30 wiring rows (20 panel buttons, 6 calibration relays, 4 detectors) have no `id`.
- The review was wrong on two points, corrected here: the 57 industry rows of `HART_Spot_Waybills.csv` are read (by the STS seed), and `party_logo_map.json` is used (by the CCWB label script).

## Owner rulings (2026-11-28)

1. **Operations facts are mastered in the repo and pushed to STS.** New masters in STS's own shape: `sts_locations.csv` (code, station, track, spot, printed name, colour) and `sts_shipments.csv` (code, from, to, commodity, car type, intervals and amounts). They are seeded once from the live STS, so the first diff is empty and STS does not change. A push tool shows the diff and applies it to UAT, then to the Pi with the owner's yes (`sts-live` skill).
2. **After a session, corrections made live in STS are reviewed.** A read-only pull writes a snapshot of the live STS; the owner asks for the comparison against the masters by hand and decides each difference.
3. **Interchange is traffic like any other.** One kind of shipment row. Each card half takes its STS location's colour: McKees Rocks-PA (Scully) orange, Mckeesport-PA (Demmler) blue, confirmed on all 30 `IX-` shipments.
4. **HART-WB-001 goes to the archive.** `generate_waybill_cards.py`, its modules, `make waybills` and the rule CSVs move to `archive/`. This replaces the 2026-11-25 ruling that the waybill generator stays. `HART_Spot_Waybills.csv` stays only as the STS seed's frozen input until the seed reads the new masters.
5. **Printing waybills is a step the owner asks for while preparing a session, not part of the pipeline.** One documented command: after STS generates the session, count its waybills per shipment code, subtract the pairs on hand in the inventory, and print the shortfall plus any shipment never printed, as CCWB-001 labels beside the session's new car cards. The inventory is updated when the docx is made. The label script gets an "only these shipments" option and reads the Pi, not UAT, by default.
6. **Names: the accurate company name, with an `sts_name` column** for the spelling STS prints. Output that must match STS uses `sts_name` until STS is redone (new waybills are not wanted now). `industry_sheet.sheet_name` and the copied `Industry` and `industry` columns go; files key by `industry_id`.
7. **History stays apart from operations data**, in one file: `industry_history.csv` (industry, era from and to, owner name, text, source, and whether it is verified or comes only from STS). The site and the operator sheet pick the era they show; a disagreement is two rows for two eras, or a flagged row, never two files.
8. **`crew.json` keeps only what is its own** (jobs, colours, maps, tracks, served by). Spots, traffic and parties come from the STS-shaped masters, history from the history file. Where a fact lives matters less than STS being right, since STS is what the owner browses and may edit.
9. **Locos and trains.** `locos.csv` keys on `roster_id` (its column file too). `trains.csv` `engine` holds a `roster_id` or stays blank (CK1, Extra), checked only when set; each output formats the id for its own system (the 2026-11-25 ruling).
10. **Brick becomes two interlockings.** cp:brick holds Switches 1 and 3, and a new cp:plane holds Switch 5; Masts 2R and 6R stay and a train may wait on Brick-Plane. This replaces the 2026-11-19 ruling that 1, 3 and 5 are one interlocking. The masts and their Signal Mast Logic are rebuilt and the owner approves the panel.
11. **Masts keep their names; hand files key by device id.** Names follow the US&S lever plan (odd levers for switches, even for signals, L and R by direction, A and B by route); a check holds every mast name to those rules and reports any that break them. `retired_virtual_masts.csv` keeps names, since a retired mast has no id.
12. **The site shows the JMRI name and a description.** `layout_docs_labels.csv` keeps one short description per block (yard track, engine storage) and no second name.
13. **The LCOS signal reference gets a new format, shaped by the owner from a sample.** It is the reference for setting the field Signal Manager by hand to match the JMRI logic. A mock-up of one node comes first.
14. **Small cleanups:** `sheets.csv` gets a sheet id and lists `station_id`s; the 30 wiring rows get ids, and the `lcos_nodes.csv` column file says its `level` is where the node sits (helix node 41 serves a level-2 block); the missing column files are written; hartlib readers are added for the ops files and the reader check covers `ops/`, `docs/wiring/` and `www/scripts/`.

## Lanes

Order matters for the operations lanes; the layout lanes are independent of them. Each lane is its own PR, with its own worktree and agent.

| Lane | Job | Starts after | Agent, review |
|---|---|---|---|
| R1 STS snapshot | A read-only pull of the live STS locations, shipments and commodities into a built snapshot (never edited by hand); a comparison report against the masters, run by hand after a session | this page | `data-lane`, opus; `/code-review medium` |
| R2 STS-shaped masters | `sts_locations.csv` and `sts_shipments.csv` with column files, seeded from R1 (first diff empty); `hartlib` readers; the push tool (diff, then UAT, then live with the owner's yes) | R1 | `data-lane`, opus; `/code-review high` (writes to STS) |
| R3 Names and history | `sts_name` in `industries.csv`; `industry_sheet.sheet_name` and the copied `Industry` columns go; `industry_history.csv` with eras, sources and a verified flag, each text from `crew.json` and `industry_notes.csv` kept and labelled; the owner confirms each industry's rows | R2 | `data-lane`, opus; owner review of the history rows |
| R4 Crew sheet | `crew.json` slims to its own fields; `build_crew_json.py` and the operator sheet fill spots, traffic and parties from R2 and history from R3. Output diff shown before merge | R2, R3 | `data-lane`, opus; `/code-review medium`; site and docx diff for the owner |
| R5 Waybill printing | archive HART-WB-001 and the rule CSVs; the CCWB label script reads the Pi by default and takes a shipment list; the documented "waybills to print" command; inventory rows for the two missing shipments | R1 | `data-lane`; `/code-review medium` |
| R6 Locos and trains | `roster_id` key and refs; `trains.engine` as an optional `roster_id`; `image_metadata.csv`'s three road columns reduced to one reference to `roads.csv` (open: the owner confirms) | this page | `data-lane`; `/code-review medium` |
| R7 Ops readers | hartlib readers for cars, the queues and crew; the direct readers move to them; `check_data_readers.py` covers `ops/`, `docs/wiring/`, `www/scripts/` | R2, R6 | `tool-fixer`, opus; `/code-review high` |
| R8 Brick and Plane | cp:plane with Switch 5, cp:brick with 1 and 3; masts and SML rebuilt; `make panels`, PanelPro test, panel approval, layout deploy | this page | `schematic-builder`, opus; `/code-review high` |
| R9 Mast names | the lever-rule check over every mast name, and a report of the ones that break it, for the owner; hand files (`native_sml_qa.csv`, the LCOS signal files) key by mast id | R8 | `schematic-builder`; `/code-review high` |
| R10 Layout cleanups | `sheets.csv` ids; ids for the 30 wiring rows; the missing layout column files; `layout_docs_labels.csv` to descriptions only, the page reading the JMRI name | this page | `schematic-builder` (schematic files), `site-builder` (the page); `/code-review medium` |
| R11 LCOS reference | a mock-up of one node's page on the real output for the owner, then the new format of the Signal Manager reference | R9 | main session for the mock-up; `tool-fixer` builds it |

Open, for the owner when R6 starts: whether `industry_sheet.csv` (6 rows) folds into `industries.csv` once `sheet_name` is gone.

## Not checked

The review did not run `check_data.py`, `check_json.py` or `check.sh`, read `devices_field.csv` cell by cell, or look at `archive_catalogue.csv`, `published-files.json`, `share-cards.json`, `provenance.json` or `schematic/inputs/*.json`.
