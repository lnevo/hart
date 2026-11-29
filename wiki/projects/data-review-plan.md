# Data review: the plan (2026-11-28)

Status: active (approved by the owner 2026-11-28 23:50; runs overnight, gates in the morning)
Coordinator: hart-40 (lands), coordinator 1 (lanes), since 2026-11-29 00:00
Dashboard: https://claude.ai/artifact/2ghcQC2z524EsodeCr7FSz
Claimed: agent/claude/dr-coord-1, /Users/lnevo/hart/.claude/worktrees/dr-coord-1, since 2026-11-28 23:57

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
15. **Car roads (R6):** `reporting_marks` stays (what is painted on the car), `roster_road` is checked to be `roads.csv`'s code for those marks, `road_name` goes.
16. **`industry_sheet.csv` folds into `industries.csv` (R3)** once `sheet_name` is gone.
17. **The CCWB label workflow stays as it is (R5; owner, 2026-11-29 00:05).** `docs/print/waybills/HART_CC_Waybill_Labels_Session5_Missing.docx` is the good output, and the workflow that made it (`generate_cc_waybill_labels.py`, form HART-CCWB-001, a hand-picked shipment list) is the one to keep. R5's shipment-list option and API source must reproduce that docx's content for the same 9 shipments (same fields, layout and form), held by a test that compares the label text for those shipments against that file. Archiving touches only HART-WB-001 (`generate_waybill_cards.py` and the rule CSVs).

## STS: what the plan must respect (checked 2026-11-28)

- **Every STS read and write goes through the REST API v1, with `external/sts-helpers/lib/sts_api.py`.** That client checks `/health` and refuses a write to a stack other than the expected one (`STS_EXPECT_STACK`, default `uat`). The `sts-live` skill's order (sandbox, UAT and your approval, then a Pi backup and your yes for live) applies to every lane that writes. Older sts-helpers scripts write SQL straight into MariaDB (`apply_shipment_tune.sh`, `migrations/*.sql`, `diagnostics/*.php`); the new tools do not.
- **The API has gaps for a push tool.** It can create and patch shipments (`POST /shipments`, `PATCH /shipments/{id}`) but cannot delete one; it can create a location but not change or remove one; commodities, car codes and stations are read-only. `sts-docker` is ours (`sts/api/v1/routes_edit.php`), so the missing routes are added there (lane R2a), through sandbox, UAT and `pi_sts_update.sh`. Until they are live, the push tool lists the changes it cannot make and makes none of them.
- **A pull from STS already exists.** `tools/sync_hart_seed_config.py` in sts-helpers reads jobs, pickup criteria, locations and shipments through the API into `seed/hart_seed_config.json`; it last ran on 2026-07-08, for jobs only. R1 reuses that code and writes the snapshot in the repo instead, so the seed config stops being a fourth copy. The seed config's own copies (`outbound_empty_return`, `layout_party_names` in the STS spelling) stay as seed input only.
- **STS jobs are another copy.** STS has the jobs CK1, D749, NVL, STG-DEMMLER and STG-SCULLY, with descriptions, steps and pickup criteria. `apply_hart_job_descriptions.py` sets the descriptions from the seed config (`PATCH /jobs/{job}`). The job text in the repo (`crew.json`, `trains.csv`) becomes their master and the push tool sets them. Station instructions (`GET /stations`) are text too and come along.
- **The waybills to print come from the API.** `GET /car-orders` gives each waybill of the session with its shipment code and `is_empty_move` (session 5: 47 open orders), so R5 counts the shortfall from it. The label script stops exporting through PHP in the Mac container (`sts_cc_shipments.php`, which reads UAT) and reads `GET /shipments` and `GET /locations` from a named stack.
- **The snapshot leaves out** owners (a personal name), tokens and backups. The `jmri_ops` plugin settings are not in the API (`GET /settings` has six core settings), so `sts_jmri_ops_settings.json` stays a backup kept by hand.
- **The `sts-live` skill is updated in R2** to name the masters, the snapshot, the push tool and the after-session review, and to say that data writes use the API client.

## How the run works

- **No waves.** A lane starts when the lanes it needs have merged and no running lane holds its files. Each lane claims its files when it starts.
- **One lane at a time on each shared thing:**
  - the schematic inputs and the generated panels (`devices_generated.csv`, `tables.xml`): R10's schematic part, then R8, then R9's file edits (R9's report only reads, so it can run beside them);
  - the STS sandbox (8981): R2a, then R2b, then R5's tests; UAT only in the morning, with the owner;
  - the ops scripts (`card_pipeline/`, `crew_master.py`, the loco scripts): R7b runs last, after R4, R5 and R6;
  - `crew.json` and `industries.csv`: R3, then R4.
- **R0 lands alone and first**, after hart-55's close-out PR, before any data lane enters the queue (it changes `land.py`, `ready`, the sweep and the dashboard).
- **Every lane merges `main` locally just before it lands** and resolves its own rows in `docs/data/entities.csv` and `docs/data/sidecars.md` (no merge driver). `pipeline_map.json` merges itself.
- **Code merges overnight once reviewed.** What waits for the owner: every UAT step, the Pi deploy of R2a, the first live push, R8's merge (panel approval), R3's history rows, the LCOS sample. No live STS write and no layout deploy overnight.
- **Lane briefs** (hart-55's retro, 2026-11-28): a tool-call budget (about 70); a data change and the tests or expected files it breaks ship as two stages; run the tests that read the changed data files locally before a remote run; one push per round of review fixes, never a push to a queued PR; on a remote failure, the log path and failed jobs go in the dashboard row and the hand-off.
- **Coordinators.** A fresh coordinator takes over at about 02:30, 05:30 and 08:00, or sooner if it runs long. It holds the merge queue (its `Coordinator:` line under Status), launches lanes in their worktrees, runs reviews (`finding-verifier` for each finding), lands PRs and keeps the dashboard current. It sends the main session only a hand-off, a blocker, a gate or a plan change. Sessions that need the coordinator message the main session (hart-40), which passes it on.
- **Hand-off.** The outgoing coordinator writes its section below as it goes (merged PRs and main's runs, lanes running and where, lanes at a gate, failures with log paths, what to start next), then returns. A read-only `repo-auditor` checks the note against GitHub, `make land-status` and the dashboard; the main session reads its verdict and starts the next coordinator.
- **Morning list.** Each gate goes into the list below as a multiple-choice question when it comes up; at about 07:30 the coordinator orders it so the owner can clear it fastest.

## Lanes

| Lane | Job | Needs | Agent, review |
|---|---|---|---|
| R0 Agent tooling | `make ready` runs the tests that read the changed data files before a remote run; `make remote`'s failure line names its log and failed jobs; `make land` removes a merged lane's worktree once main is green; the sweep drops a claim whose worktree is gone; the dashboard shows the queue as events and the Coordinator line in its header | hart-55's close-out | `tool-fixer`, opus; `/code-review medium` |
| R0b Deploy guard | a check that the files `deploy/` and `land.py` call still exist, so a PR that removes one fails | R0 | `tool-fixer`; `/code-review medium` |
| R1 STS snapshot | A read-only pull through the API (reusing `sync_hart_seed_config.py`'s readers) of locations, shipments, commodities, car codes, stations, jobs with steps and pickup criteria, and settings into a built snapshot, never edited by hand; a comparison report against the masters, run by hand after a session | R0 merged | `data-lane`, opus; `/code-review medium` |
| R2a STS API routes | In `sts-docker`: `PATCH` and retire for locations, retire for shipments, `POST`/`PATCH` for commodities, `PATCH` for stations; tests and sandbox overnight; UAT and `pi_sts_update.sh` in the morning | R0 merged | `general-purpose`, opus, in the submodule; `/code-review high` |
| R2 STS-shaped masters | `sts_locations.csv` and `sts_shipments.csv` with column files, seeded from R1 (first diff empty); `hartlib` readers; job descriptions and station instructions | R1 | `data-lane`, opus; `/code-review medium` |
| R2b Push tool | the push through `sts_api.py`: diff, then UAT, then live with the owner's yes; it lists the changes the API cannot make yet and makes none of them; the `sts-live` skill updated | R2 | `data-lane`, opus; `/code-review high` (writes to STS) |
| R3 Names and history | `sts_name` in `industries.csv`; `industry_sheet.csv` folds in; `sheet_name` and the copied `Industry` columns go; `industry_history.csv` with eras, sources and a verified flag, from `crew.json`, `industry_notes.csv` and `archive-researcher`'s Aristech research | R2 | `data-lane`, opus; the owner confirms each industry's rows |
| R4 Crew sheet | `crew.json` slims to its own fields; `build_crew_json.py` and the operator sheet fill spots, traffic and parties from R2 and history from R3; output diff shown before merge | R2, R3 | `data-lane`, opus; `/code-review medium`; site and docx diff for the owner |
| R5 Waybill printing | archive HART-WB-001 and the rule CSVs; the CCWB label script reads shipments and locations through the API from a named stack (the Pi by default) and takes a shipment list; the shortfall from `GET /car-orders`; the documented "waybills to print" command; inventory rows for the two missing shipments | R1 | `data-lane`; `/code-review medium` |
| R6 Locos, trains and car roads | `roster_id` key and refs; `trains.engine` an optional `roster_id`; the car road columns (ruling 15) | R0 merged | `data-lane`; `/code-review medium` |
| R7a Ops readers | hartlib readers for cars, the queues and crew | R2, R6 | `tool-fixer`, opus; `/code-review high` |
| R7b Reader moves and the check | the direct readers move to hartlib; `check_data_readers.py` covers `ops/`, `docs/wiring/`, `www/scripts/` | R7a, R4, R5 | `tool-fixer`, opus; `/code-review high` |
| R8 Brick and Plane | cp:plane with Switch 5, cp:brick with 1 and 3; masts and SML rebuilt; `make panels`, PanelPro test overnight; panel approval, merge and layout deploy in the morning | R10's schematic part | `schematic-builder`, opus; `/code-review high` |
| R9 Mast names | the lever-rule check and report (read-only, any time); hand files (`native_sml_qa.csv`, the LCOS signal files) key by mast id after R8 | report: R0 merged; edits: R8 | `schematic-builder`; `/code-review high` |
| R10 Layout cleanups | schematic part: `sheets.csv` ids, ids for the 30 wiring rows, the missing layout column files; site part: `layout_docs_labels.csv` to descriptions, the page reading the JMRI name | R0 merged | `schematic-builder`, then `site-builder`; `/code-review medium` |
| R11 LCOS reference | a sample of one node's page for the owner (`tool-fixer`), then the new format | sample: R0 merged; build: R9 and the owner's shape | `tool-fixer`; `/code-review medium` |

Side job: `archive-researcher` checks Aristech's eras and sources (and the other five industries' history) for R3; it changes no files.

## Morning list

1. **R2a STS API routes to UAT, then the Pi.** The new routes (location PATCH and retire, shipment retire, commodity POST/PATCH, station PATCH) pass the sandbox overnight and wait in an `sts-docker` feature branch. Look at: the `sts-docker` PR and its sandbox test log; then UAT at `localhost:8980`. Choose: (a) merge, refresh UAT, try one location PATCH there, then `pi_sts_update.sh` after a Pi backup (recommended); (b) UAT only today, the Pi after a session; (c) hold the routes.
2. **hart-55's signal twin follow-ups** ([future-directions](future-directions.md), B "Left": the 228RA/230LA to 224LA pairs that stay at Stop, the sensor reply check in `DeviceSetter.sensor`, folding `all_block_sensors` into `run_twin.py`). Look at: that section. Choose: (a) start the read-only twin probe for the two 224LA pairs next, the rest after (recommended); (b) all three as one lane after the data review; (c) park them.
3. **The 1x3/1x2 cut list for `docs/benchwork/main_level/`** (hart-55's offer). Choose: (a) yes, make it from the benchwork files now (recommended); (b) later, with the next benchwork session; (c) no.

## Hand-offs

### Coordinator 1 (2026-11-29 00:00 to about 02:30)

- Landing: the subagent guard blocks `make land` and `make triage` for a subagent, so hart-40 lands every PR; the coordinator sends `land #N <head>` once a PR's review and fixes are in.
- Load 11 to 14 at the start: at most 4 lane agents at once, one heavy Mac job at a time (hart-40, 00:00).
- R2a: `sts-docker` is a submodule; a worktree-isolated agent gets no submodules and cannot push there, so R2a ships as a patch for hart-40 to commit in the submodule.
- Lanes started 00:01: R1 (`data-lane`, branch `agent/claude/dr-r1-snapshot`), R6 (`data-lane`, `agent/claude/dr-r6-locos`), R10 schematic part (`schematic-builder`, `agent/claude/dr-r10-schematic`), industry history (`archive-researcher`, read-only).
- Files held: R1 a new snapshot tool and built snapshot under `ops/hart-ops/`; R6 `locos.csv`, `trains.csv`, `image_metadata.csv`, `car_queue.csv`, `loco_queue.csv` and their column files and readers; R10 `sheets.csv`, `wiring.csv`, the three new layout column files and their hartlib readers. All three touch `docs/data/entities.csv` and `docs/data/sidecars.md` (each its own rows).
- Industry history research done 00:04 (`archive-researcher`): proposed rows for six industries in [`docs/data/industry-history-research-2026-11-29.md`](../../docs/data/industry-history-research-2026-11-29.md), R3's input. Aristech: plasticizers on the island in every Aristech year; the acrylic sheet was cast at Florence, Kentucky, so `industry_notes.csv`'s line is company-level, not a different era.
- R2a started 00:07 (`general-purpose`, opus): an `sts-docker` clone in the scratchpad, sandbox 8981 only; it hands hart-40 a branch or patch.

## Not checked

The review did not run `check_data.py`, `check_json.py` or `check.sh`, read `devices_field.csv` cell by cell, or look at `archive_catalogue.csv`, `published-files.json`, `share-cards.json`, `provenance.json` or `schematic/inputs/*.json`.
