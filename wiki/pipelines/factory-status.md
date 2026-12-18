# The factory watching itself

The status portal shows the agents' lanes, PRs, deploys and report cards on the website, built from logs and from `origin/main`.

**Status:** Live. The portal build runs from cron and publishes only `status/data/*.json`; the pages go up with `--portal-pages` ([ADR-040](../decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md), amendment of 2026-11-30).

## Inputs

- The event log (`factory/agent/events.py`) and the lane records `factory/agent/work_state.py` reads.
- GitHub's open and recent PRs; each project's page under `wiki/projects/` on `origin/main`.
- `docs/report-cards/scores.json`, `factory/status/shelf.json` and the panel lamps read from JMRI.

## Outputs

- `factory/status/work.py` writes `data/work.json` and `data/samples.json` (the host-load samples, once; a project page takes its span from it); `factory/status/build.py` builds the whole portal folder, pages and data, from `origin/main`.
- `www/scripts/deploy_hartrailroad.sh --portal` (cron, every minute) copies only the folder's `data/*.json` to the website's `status/data/`; `--portal-pages` (by hand, after `factory/status/site/` changes on `origin/main`) copies only the pages. The site deploy never deletes `status/`.

## Run

```bash
python3 factory/status/build.py OUT --from-checkout   # build the portal from this checkout
```

Nobody types the status: lanes, ETAs and PR states come from the logs and GitHub. The network data holds LAN addresses and is copied into the portal folder only, never committed.
