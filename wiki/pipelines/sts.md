# Pipeline 14 — STS

Shipit Transportation System: HART seed database, warm-start, operating sessions, and switch lists.

**Status:** Live on the Pi at `http://RPi-JMRI.local:8980/sts/` (ADR-020); update it with `tools/hosts/pi_sts_update.sh`. The Mac's `external/sts-docker` (localhost:8980) and the sandbox (8981) are for preparing and testing, with data in `external/sts-docker-data` and helpers in `external/sts-helpers`; the steps below run against the Mac copy. Prepared data reaches the Pi as an STS backup restored there. The JMRI Home.html STS link uses the host the page was opened from, on port 8980.

## Inputs

- `external/sts-helpers/seed/` (`hart_seed_config.json`, roster/waybill CSVs)
- `external/sts-helpers/seed/inputs/` (resolved by seed: roster XML, waybills, spots)
- `ops/car-cards/car-images/CarImagesFinal/` for car photos in generated seed

## Outputs

- MySQL `hart_seed` (and session backups under `external/sts-docker-data/backups`)
- Switch lists at `http://localhost:8980/switchlists/index.html`
- Session editor `http://localhost:8980/sts/editor.html`

## Run

From the project root:

```bash
(cd external/sts-docker && docker compose up -d)
cd external/sts-helpers
./apply_hart_seed.sh --generate --merge-fleet
./apply_warm_start.sh
./begin_session.sh --run-stg-scully --switchlists
```

Canonical PHP runtime is **`external/sts-docker/sts/`**. Diagnostics live in `external/sts-helpers/diagnostics/`, not in the web tree. Read `external/sts-docker/AGENTS.md`.

Switch-list styles and gaps: `external/sts-helpers/docs/SWITCHLIST_BUILDING.md`.

## Masters in the repo

Operations facts that STS holds are mastered in `ops/hart-ops/data/` in STS's own shape (ruling 1 of the data review, 2026-11-28), each with a column file (`docs/data/sidecars.md`). They were seeded once from the snapshot of 2026-11-29, so they agree with the live STS of that date:

| Master | Key | Holds |
|--------|-----|-------|
| `sts_locations.csv` | `code` | station, track, spot, the printed name (`rpt_station`), colour, remarks |
| `sts_shipments.csv` | `code` | description, commodity, car code, from and to locations, intervals, amounts, load and unload times, special instructions; interchange (`IX-`) is one kind of row (ruling 3) |
| `sts_stations.csv` | `name` | station number, sort order, colour fields, the station instructions |
| `sts_jobs.csv` | `name` (a train symbol) | the job description STS shows; steps and pickup criteria stay in STS |

Commodities, car codes, job steps, pickup criteria and settings have no master: STS holds them and the snapshot copies them. Nothing writes these masters to STS yet; the push tool is lane R2b. Until then a change to a master is not in STS, and `make sts-compare` lists it.

## After a session: snapshot and comparison

`make sts-snapshot` reads the live STS on the Pi through the REST API v1 (GET only) into `ops/hart-ops/data/sts_snapshot/`: locations, shipments, commodities, car codes, stations with their instructions, jobs with steps and pickup criteria, and the core settings, one JSON file each, with `meta.json` (source, stack, time, counts). It leaves out owners, tokens and backups, and refuses a non-local read while the operating flag is set. The folder is built; do not edit it. `make sts-compare` then lists what differs between the snapshot and the masters (ruling 2 of the data review, 2026-11-28): keys on one side only and each differing field. It says "no master yet" for a master that does not exist. The owner decides each difference. The tool is `ops/hart-ops/sts/sts_snapshot.py`; it reuses `external/sts-helpers/lib/sts_api.py` and the readers of `tools/sync_hart_seed_config.py` (set `HART_STS_HELPERS` in a worktree without submodules).

`ops/hart-ops/sts/sts_push.py` pushes the masters to the stack at `STS_API_URL` through the same client (ruling 1). `diff`, the default, reads the stack (GET only) and prints each change per record with the request that makes it, or why none is sent. `apply` sends each change the API can make, asking before each write and naming the token role, then reads the stack again. A shipment create or PATCH with a blank `consignment_id` is blocked in the plan, before any write. A 409 on a location retire reads the location back, reports it as retired, still in use or other, and stops, listing the writes applied and not applied. Location creates, shipment creates and PATCHes and job description PATCHes use the editor token (sts_api's rules). Location PATCH and retire, shipment retire, commodity POST and station PATCH are the admin routes of sts-docker #23 (ruling 18) and use the admin token in the file `STS_ADMIN_TOKEN_FILE` names; without it they are listed as not sent. A route the stack's `openapi.json` does not list, or that answers "No such API route", is listed as not sent. Commodity PATCH is never planned: commodities have no master. A stack that calls itself `live` needs `STS_EXPECT_STACK=live` for that run, a terminal and the Pi backup confirmed. `make sts-review` is the after-session review (ruling 2): a fresh snapshot of the live STS into `data/sts_snapshot/`, then the diff from it.
