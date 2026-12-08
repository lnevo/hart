# Drift report: locos and cars

`make drift` compares the loco and car masters with the copies of them in the repo and lists every record that differs. It is phase 2 of [ADR-039](../../wiki/decisions/ADR-039-data-masters-in-git.md). The code is `ops/hart-ops/card_pipeline/drift.py`.

It reads files only. It writes no master, no roster and no outside tool, and it opens no network connection. It reads the files that the deploy, `make ops-pull`, `make roster-pull` and `make sts-snapshot` leave in the repo, so run those first if you want the latest state of the Pi.

## What it compares

| Master | Copy | Key in the copy | Fields |
|--------|------|-----------------|--------|
| `ops/hart-ops/data/locos.csv` | DecoderPro roster `jmri/layouts/hart/roster/roster.xml` | `id` = `roster_id` (`BO 2235`) | road, number, DCC address |
| `ops/hart-ops/data/locos.csv` | Operations Pro engines `jmri/layouts/hart/operations/OperationsEngineRoster.xml` and the snapshot `ops/hart-ops/data/OperationsEngineRoster.xml` | `id` = road and number with no space (`BO2235`) | road, number, type |
| `ops/hart-ops/data/image_metadata.csv` | `ops/hart-ops/data/HART_MergedCarRoster.xml` (built from the master) | `id` = `roster_id` | road, number, type |
| `ops/hart-ops/data/image_metadata.csv` | Operations Pro cars `jmri/layouts/hart/operations/OperationsCarRoster.xml` and `ops/hart-ops/data/OperationsCarRoster.xml` | `id` = `roster_id` | road, number |

For each copy the report lists:

- **Missing there:** records in the master that the copy lacks.
- **Not in the master:** records in the copy that the master lacks.
- **Field differences:** the record is in both, and a field differs.
- **Listed twice or with no id:** an id the copy holds more than once, or an entry with no id. The first entry with an id is the one compared.

A copy whose file is missing is listed as not compared, and the totals count it.

The expected value of a field is the value the copy's writer makes from the master row: `locos.engine_element` for the engine rosters and `car_fields.expected_cars` (the merged roster build) for the cars. A field left blank in the master is not compared. A DCC address is compared as a number on both sides, so `06` in `locos.csv` matches `6` in the roster.

Operations Pro's engine `type` attribute is the engine type, one of the names in the roster's `<types>` list (Diesel, Steam, Electric and others); the model is a separate `model` attribute. `locos.engine_element` writes `loco_type` there, so `type` is compared with `loco_type`. On 2026-12-08 all 12 engines of the layout roster `jmri/layouts/hart/operations/OperationsEngineRoster.xml` say Diesel, as the master does. `Engine` is a name in the same list that only the snapshot uses, on 7 placeholder entries (length 50, hp 2000); those 7 are real differences of a stale file.

Operations Pro's car type is not compared, because it follows the STS car code and not `car_type` (see `car_fields.py`). Rows of `image_metadata.csv` with car type Locomotive or Streetcar are not cars and are left out, as `bin/cars compare` does.

## The two snapshots in `ops/hart-ops/data/`

The report prints a line "About this copy" for each of them.

- `OperationsEngineRoster.xml` has no writer. It was last changed when hart-ops moved into the repo (2026-11-09) and still has CWRY2091, which the owner renamed POHC 2091 (2026-11-25). Its readers are `engine_lookup.py` (the maker, model and length on loco cards, for `generate_all_cards.py`, `bin/cars` card printing and `site_gallery.py`), `tools/ops/check_locos.py` (step `loco-refs`) and this report.
- `OperationsCarRoster.xml` is written by `export_operations_roster.py`, which `build_car_roster_sor.py` runs in `bin/cars publish`; it is then the merged roster with a different comment line. Its readers are `build_merged_car_roster.py` (it fills color and the caboose and passenger flags of cars from it), `car_compare.py` (`bin/cars compare`, "Roster export"), `bin/cars import-legacy` (`car_intake.py`), `process_car_images.py` and this report.

## What is not drift

The `wins_in_session` column of [`entities.csv`](entities.csv) says which side is right during a session. Identity is the repo's. Location, track, load, destination, moves and the out-of-service flag belong to Operations Pro and STS, so the report never compares them.

## STS

The STS snapshot in `ops/hart-ops/data/sts_snapshot/` holds no cars or locos, so the report lists STS as not compared for both kinds. `bin/cars compare --live-sts` reads the live STS cars over GET.

## Output

```
make drift                 text report
make drift JSON=-          the JSON summary on stdout instead of text
make drift JSON=<file>     the text report, and the JSON summary in <file>
make drift ALL=1           every record, not the first 20 of each list
```

The JSON summary has the totals per kind (`loco`, `car`: `missing`, `extra`, `mismatches`, `duplicates`, `not_compared`) and one entry per copy under `sides`. The exit status is 0 whatever drift it finds. It is 2 when a master cannot be read, a copy does not parse, or the JSON file cannot be written; nothing is printed then but the error.

The report does not fix anything. The owner decides each difference: a change to a master goes through its own tool (`bin/cars`, `bin/cars locos`), and a copy in an outside tool is brought into line by that tool's step.
