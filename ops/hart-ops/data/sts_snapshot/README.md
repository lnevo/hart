# STS snapshot (built)

Every `.json` file in this folder is built by `ops/hart-ops/sts/sts_snapshot.py pull` (`make sts-snapshot`) from the live STS on the Pi, through the REST API v1, GET requests only. Do not edit them by hand: a change made here is lost at the next pull, and STS does not read this folder.

| File | From | Rows |
|------|------|------|
| `locations.json` | `GET /locations` (sync_hart_seed_config.py's reader), with `station_name` from `GET /stations` | one per location, by id |
| `shipments.json` | `GET /shipments`, with commodity, car code and location codes for their ids | one per shipment, by id |
| `commodities.json` | `GET /commodities` | as STS gives them, by id |
| `car_codes.json` | `GET /car-codes` | as STS gives them, by id |
| `cars.json` | `GET /cars`: reporting marks, car code, remarks, and the session state (location, status, load) as STS gives them | one per car, by id |
| `stations.json` | `GET /stations`, and `GET /stations/{id}` when the list has no instructions | as STS gives them, by id |
| `jobs.json` | `GET /jobs/{id}`: name, description, steps | one per job, by id |
| `pickup_criteria.json` | `GET /jobs/{id}`: each job's pickup criteria | one per criterion, by id |
| `settings.json` | `GET /settings` | the core settings |
| `meta.json` | `GET /health` | source URL, stack, time taken (UTC), row counts |

The pull leaves out owners (a personal name), tokens and backups, and drops any key, and any `GET /settings` row, whose name is `owner`, `owner_id`, `owner_name` or `owners` or holds `token`, `password` or `secret`. The `jmri_ops` plugin settings are not in the API; `jmri/layouts/hart/data/sts_jmri_ops_settings.json` stays their hand backup.

This folder takes only a pull from the stack `/health` calls `live`. `--out <folder>` writes a pull of UAT or the sandbox elsewhere.

After a session, `make sts-snapshot` then `make sts-compare` lists what changed in STS against the masters `sts_locations.csv`, `sts_shipments.csv`, `sts_stations.csv` and `sts_jobs.csv`; the owner decides each difference. The masters were seeded from this folder's pull of 2026-11-29, so that comparison was empty.

`make drift` reports the same differences, and compares `cars.json` with the car master `image_metadata.csv` by reporting marks (road and number) and remarks (type and length); the session state in `cars.json` is not compared.
