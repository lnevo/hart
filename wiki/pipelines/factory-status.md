# The factory watching itself

The status portal shows the agents' lanes, PRs, deploys and report cards on the website, built from logs and from `origin/main`.

**Status:** Live. The portal build runs from cron and publishes only `status/` ([ADR-040](../decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md), amendment of 2026-11-30).

## Inputs

- The event log (`factory/agent/events.py`) and the lane records `factory/agent/work_state.py` reads.
- GitHub's open and recent PRs; each project's page under `wiki/projects/` on `origin/main`.
- `docs/report-cards/scores.json`, `factory/status/shelf.json` and the panel lamps read from JMRI.

## Outputs

- `factory/status/work.py` writes `data/work.json`; `factory/status/build.py` builds the whole portal folder, pages and data, from `origin/main`.
- `www/scripts/deploy_hartrailroad.sh --portal` copies that folder to the website's `status/`. The site deploy never deletes it.

## Run

```bash
python3 factory/status/build.py OUT --from-checkout   # build the portal from this checkout
```

Nobody types the status: lanes, ETAs and PR states come from the logs and GitHub. The network data holds LAN addresses and is copied into the portal folder only, never committed.
