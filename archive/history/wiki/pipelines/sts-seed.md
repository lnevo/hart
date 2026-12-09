# STS seed (from Pipeline 14 — STS)

Build the HART STS database from the seed in `external/sts-helpers/seed/`, then warm-start it for a session.

**Status:** Retired in the hart repo on 2026-12-09 (owner: "the STS seed is no longer relevant"; equipment is added that the seed never held). The live STS on the Pi is the database now, and its nightly backups (ADR-035) are what a restore uses. `make drift` and `bin/cars compare` and `sync` compare the car master with the live STS directly. The seed itself stays in the `external/sts-helpers` submodule, which has its own remote. These were the steps in `wiki/pipelines/sts.md` until then; the hart-ops wrapper `apply_hart_seed.sh` is in `archive/code/sts-seed/`.

## Inputs

- `external/sts-helpers/seed/` (`hart_seed_config.json`, roster/waybill CSVs)
- `external/sts-helpers/seed/inputs/` (resolved by seed: roster XML, waybills, spots)
- `ops/car-cards/car-images/CarImagesFinal/` for car photos in generated seed

## Outputs

- MySQL `hart_seed` (and session backups under `external/sts-docker-data/backups`)

## Run

From the project root:

```bash
(cd external/sts-docker && docker compose up -d)
cd external/sts-helpers
./apply_hart_seed.sh --generate --merge-fleet
./apply_warm_start.sh
./begin_session.sh --run-stg-scully --switchlists
```

Do not restore or generate with `apply_hart_seed.sh --merge-fleet`: it takes the fleet from a backup and drops added cars. Do not regenerate the seed in the middle of a run of sessions: ids stay fixed, but home yards rebalance across the fleet.
