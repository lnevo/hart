# Drift report

`make drift` compares each data master with the copies of it and lists every record that differs. It is phase 2 and phase 3 of [ADR-039](../../../wiki/decisions/ADR-039-data-masters-in-git.md). The code is `ops/hart-ops/card_pipeline/drift.py` and the package `ops/hart-ops/card_pipeline/drift_kinds/`: one module per kind (`loco`, `car`, `train`, `industry`, `spot`, `waybill`), `sts.py` for the STS masters, `live.py` for `LIVE=1`, and `core.py` and `output.py` for what they share. A new kind is one module with a `KIND` and one line in `registry.py`. The tests are `ops/hart-ops/tests/test_drift*.py`.

Without `LIVE=1` it reads files only. It writes no master, no roster and no outside tool, and it opens no network connection. It reads the files that the deploy, `make ops-pull`, `make roster-pull` and `make sts-snapshot` leave in the repo, so run those first if you want the latest state of the Pi. `LIVE=1` fetches the copies now; see [Live mode](#live-mode).

## What it compares

A master row is matched to a copy by a key. Each copy gets the same four lists:

- **Missing there:** keys in the master that the copy lacks.
- **Not in the master:** keys in the copy that the master lacks.
- **Field differences:** the record is in both, and a compared field differs.
- **Listed twice or with no id:** a key the copy holds more than once, or an entry with no key. The first entry is the one compared.

A copy whose file is missing, or cannot be read, is listed as not compared, and the totals count it.

The expected value of a field is what the copy's writer makes from the master row. A field left blank in the master is not compared, except for the CATS train list, whose builder writes every column. A DCC address is compared as a number on both sides, so `06` in `locos.csv` matches `6` in the roster.

| Kind | Master | Copy | Key | Fields compared |
|------|--------|------|-----|-----------------|
| loco | `ops/hart-ops/data/locos.csv` | DecoderPro roster `jmri/layouts/hart/roster/roster.xml` | `roster_id` (`BO 2235`) | road name, road number, DCC address |
| loco | `locos.csv` | Operations Pro engines `jmri/layouts/hart/operations/OperationsEngineRoster.xml` | road and number with no space (`BO2235`) | road name, road number, engine type |
| car | `ops/hart-ops/data/image_metadata.csv` | `ops/hart-ops/data/HART_MergedCarRoster.xml` (built from the master) | `roster_id` | road, number, car type |
| car | `image_metadata.csv` | Operations Pro cars `jmri/layouts/hart/operations/OperationsCarRoster.xml` and `ops/hart-ops/data/OperationsCarRoster.xml` | `roster_id` | road, number |
| car | `image_metadata.csv` (missing only when `car_queue.csv` sends the car to STS) | STS cars in `ops/hart-ops/data/sts_snapshot/cars.json` | reporting marks (road and number) | remarks (type and length, `Hopper 50ft`, where STS has that form) |
| train | `ops/hart-ops/data/trains.csv` | Operations Pro trains `OperationsTrainRoster.xml` | `opspro_name`, else `train_symbol` | engine road, engine model |
| train | `trains.csv` | CATS train list `cats/data/hart_trains.csv` (built) | `train_symbol` | train name, engine, font, runs job, notes |
| industry | `ops/hart-ops/data/industries.csv` | Operations Pro locations `OperationsLocationRoster.xml` | `industry_id` | location name against `public_name` |
| spot | `ops/hart-ops/data/spot_assignments.csv` | Operations Pro tracks in the same file | `industry_id/Usage` | track type is Spur |
| waybill | `ops/hart-ops/data/HART_Spot_Waybills.csv` | STS shipments, in `sts_shipments.csv` and in the snapshot | shipper, receiver and commodity, squashed to letters and digits | via, from, to, spots, car type |
| waybill | `sts_shipments.csv` | CC waybill inventory `ops/hart-ops/docs/print/waybills/HART_CC_Waybill_Inventory.csv` | shipment `code` | none: the codes, both ways |
| STS location, shipment, station, job | `sts_locations.csv`, `sts_shipments.csv`, `sts_stations.csv`, `sts_jobs.csv` in `ops/hart-ops/data/` | `locations.json`, `shipments.json`, `stations.json`, `jobs.json` in `ops/hart-ops/data/sts_snapshot/` | `code` for locations and shipments, `name` for stations and jobs | every master column that the snapshot rows also have |

### Locos and cars

Operations Pro's engine `type` attribute is the engine type, one of the names in the roster's `<types>` list; the model is a separate `model` attribute. `locos.engine_element` writes `loco_type` there, so `type` is compared with `loco_type`. Rows of `image_metadata.csv` with car type Locomotive or Streetcar are not cars and are left out, as `bin/cars compare` does. Operations Pro's car type is not compared, because it follows the STS car code and not `car_type` (see `car_fields.py`). STS car remarks are compared as `bin/cars publish` writes them; the STS car code is not (see [What is not compared](#what-is-not-compared)).

The STS car side compares the car master with the STS directly. The STS seed was retired on 2026-12-09 and is not read. The rule is in `car_live_sts.py`, which `bin/cars compare --live-sts` and `sync --live-sts` share:

- **Any master car may be in STS**, whatever its type: an STS car whose reporting marks are a master car's is not listed. An STS car the master lacks is listed as not in the master. Rows with car type Locomotive or Streetcar are not cars.
- **A master car is missing from STS only when `car_queue.csv` sends it there.** `bin/cars publish` sends every queue row with no `sts` date, and a new car's row keeps its date once sent, so a row with reason `new car`, or with no `sts` date, says the car belongs in STS. A `photo added` row starts with the date set and sends nothing. No other master column says a car belongs in STS, so a car with no such row is not listed when STS lacks it (the cars with no photo yet, HART 1776, the passenger cars and cabooses).
- **Remarks** are compared as publish (`add_hart_cars.py`) writes them, `<Type> <length>ft` from `car_type` and `roster_length_ft`, for the STS cars whose remarks have that form. A remark in another form (`MOW crane car`, `Scale test car`) was typed in STS or came from the retired seed's `mow_equipment` list; no master column holds it, so it is not compared, sync never overwrites it, and the note names those cars. A master car with a blank length is not compared.

### Trains

Trains with `opspro` no run on the CATS desks only and are left out of the Operations Pro side. A train whose engine road is blank in Operations Pro takes its power on the day (the owner's rule, CK1), so its engine is not compared. A train is on the CATS side only when `on_desks` is set.

### Industries and spots

No master holds the Operations Pro location name, so `public_name` is the working value. A location is an industry's when its name is the industry's name or `public_name`, else when the block colour at the start of its comment is the colour of the industry's STS locations in `sts_locations.csv`. A colour that two industries share names neither. A location of no industry that has a spur is listed as not in the master.

The staging towns of the offline parties are not industries. An Operations Pro location of no industry is left out, with its tracks, when its name is an STS town whose locations in `sts_locations.csv` are all `Staging`. The name is matched with case ignored and the state suffix (`-PA`) dropped, so `McKeesport` is the town `Mckeesport-PA` and `McKees Rocks` is `McKees Rocks-PA`. The note of the industry and spot sides names the locations left out. Spots are one Operations Pro track per `Usage`; spot numbers are not in Operations Pro.

### Waybills

Each load card (loaded or interchange) is matched to one STS shipment. The empty-car cards have no shipment, because STS routes the empties itself, and are left out. The card's via is the road of the offline party (POHC at McKees Rocks, CSX at Mckeesport). A card whose usage has an STS location of its own (`Aristech Chemical Corp., Pellet Unload`) is matched and compared in full. A card whose usage has none is matched at industry level, on the industry's name, and its industry end's track text and its spots are not compared. STS keeps Shenango as one location, `SHEN-COKE-SHIPPING` (`Shenango Inc.`, spot `OUT`), so Shenango's cards 89 to 95 are compared this way; when STS gets a location per track, the full comparison applies with no change to the report. A card that reaches no offline party (card 95, the coke reload) has the via `none`, and a shipment with no offline party reads as `none`, so a card with a road matched to such a shipment is a difference. The sidecar requires a via on every card.

The CC waybill inventory is compared by shipment code both ways: a code STS has that the inventory lacks, and a code the inventory has that STS lacks. Its description is the text printed on labels already printed, which the owner will not reprint (2026-12-08), so it is not compared. A shipment's car code is turned into a car type by `sts_car_codes.csv`; a code with no type there (the MOW codes) is not compared.

### STS masters

These are the same comparisons as `make sts-compare`. `sts_snapshot.compare_kind` reads each master and the snapshot rows. A master column that the snapshot rows have no field for is listed in the note as not compared. The STS car side needs `cars.json`, which `make sts-snapshot` writes; without it the report says so and lists the side as not compared.

## What is not compared

The `wins_in_session` column of [`entities.csv`](../../../factory/data/entities.csv) says which side is right during a session. Identity is the repo's. Location, track, load, status, destination, moves and the out-of-service flag belong to Operations Pro and STS, so the report never compares them. Besides that:

- **STS car code.** `add_hart_cars.py` derives it from type, length and its config, so it is not a field of the master.
- **Operations Pro car type.** It follows the STS car code.
- **The CC waybill inventory's rows.** Pairs, needs, status and sessions are session state. The description is the text of labels already printed. Only the shipment codes are compared.
- **Spot numbers.** Operations Pro has none.
- **STS locos.** STS holds none, so the loco kind lists the STS snapshot as not compared.

## Known drift on 2026-12-08

These are expected. The report lists them every run. None is a fault in the tool.

| Kind | Drift | Why |
|------|-------|-----|
| waybill | Shenango's 7 cards (89 to 95) are compared at industry level: no Shenango track text or spots. | STS keeps Shenango as one location. K-1, K-2, McKees Rocks and McKeesport are placeholder names that change as the upper level is finished. The side's note says so. |

Left out since 2026-12-08, and named in each side's note: the staging towns McKees Rocks and McKeesport (industry and spot), and the CC inventory descriptions of labels already printed (waybill). Since 2026-12-09 the car side names the STS cars whose remarks are not in publish's form (CO 377700, COST 1, COW 86). HART 1776 stays out of STS until it has a real number; 1776 is a placeholder that is not on the car. It has no queue row, so the car side does not list it.

On 2026-12-09 the 4 STS cars the car side counted as not in the master (CO 377700, COST 1, COW 86, MOW 0017; all four are in the master, and the seed's rule left MOW cars out) stopped counting when the seed was dropped, and MOW 0017's `car_type` became Tank, a 40 ft tank car, matching STS's `Tank 40ft`. The live car side reads 0.

## Live mode

```
make drift LIVE=1
```

It compares the masters with copies fetched now instead of the repo's copies.

- **Pi files, over ssh.** `scp` copies these into a temporary folder: the Operations Pro engine, car, train and location rosters, and the DecoderPro `roster.xml`. The host and folder come from `tools/env/load_env.sh` (`HART_PI_SSH`, `HART_PI_USERFILES`). The ssh options are no password prompt and a 15 second connect time out.
- **STS, by GET.** `sts_snapshot.py pull --out <folder>` writes the snapshot, cars included, into the temporary folder. The STS address is `STS_API_URL`; the recipe sets it to `RPi-JMRI.local` when you do not.
- **Everything else** is still the repo's file. The report heading says which copies were fetched and when.

It writes nothing on a host and nothing in the repo. The temporary folder is `hart-drift-live-*` under `TMPDIR`, outside the repo, and is deleted when the report ends. If `TMPDIR` is inside the repo, it stops.

It refuses while the operating flag is set (`tools/hosts/operating.sh`): no host is read, nothing is printed but the reason, and the exit status is 2. If a host does not answer, the report does not stop. A Pi file that did not come, or does not parse, is listed as not compared with the reason, and the other copies are compared. The same holds when the STS does not answer: its sides are not compared, with the error.

## Output

```
make drift                 text report
make drift JSON=-          the JSON summary on stdout instead of text
make drift JSON=<file>     the text report, and the JSON summary in <file>
make drift ALL=1           every record, not the first 20 of each list
make drift LIVE=1          the live copies (combine with the others)
```

The JSON summary has the totals per kind (`loco`, `car`, `train`, `industry`, `spot`, `waybill` and the STS kinds: `missing`, `extra`, `mismatches`, `duplicates`, `not_compared`) and one entry per copy under `sides`. With `LIVE=1` it adds a `live` list of the sources with the time each was fetched. The exit status is 0 whatever drift it finds. It is 2 when a master cannot be read, a copy does not parse, the JSON file cannot be written, or `LIVE=1` is refused; nothing is printed then but the error.

The report does not fix anything. The owner decides each difference: a change to a master goes through its own tool (`bin/cars`, `bin/cars locos`), and a copy in an outside tool is brought into line by that tool's step.

## The snapshot in `ops/hart-ops/data/`

The report prints a line "About this copy" for it.

- `OperationsEngineRoster.xml` was a snapshot with no writer, last changed 2026-11-09. The owner retired it on 2026-12-08. The loco cards now take maker, model and length from `locos.csv` (`engine_lookup.load_engine_roster`).
- `OperationsCarRoster.xml` is written by `export_operations_roster.py`, which `build_car_roster_sor.py` runs in `bin/cars publish`; it is then the merged roster with a different comment line. Its readers are `build_merged_car_roster.py`, `car_compare.py`, `bin/cars import-legacy`, `process_car_images.py` and this report.
