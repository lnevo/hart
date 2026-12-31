# The factory watching itself

The status portal shows the agents' lanes, PRs, deploys and report cards on the website, built from logs and from `origin/main`.

**Status:** Live. The portal build runs from cron and publishes `status/data/*.json`, and the pages when they changed ([ADR-040](../decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md), amendments of 2026-11-30 and 2026-12-26).

## Inputs

- The event log (`factory/agent/events.py`) and the job records `factory/repo/job_record.py` writes.
- GitHub's open and recent PRs; each project's page under `wiki/projects/` on `origin/main`.
- `docs/report-cards/scores.json` and the panel lamps read from JMRI.

## Outputs

- `factory/status/work.py` writes `data/work.json` and `data/samples.json` (the host-load samples, once; a project page takes its span from it); `factory/status/build.py` builds the whole portal folder, pages and data, from `origin/main`.
- `www/scripts/deploy_hartrailroad.sh --portal` (cron, every minute) copies the folder's `data/*.json` to the website's `status/data/`. When the pages changed since its last upload, it sends them first, so a landed page change needs no command. A failed upload is tried again at the next eligible run if the page is still changed; the cron log names the cause. `--portal-pages` copies only the pages. Nothing starts it, and agents leave it to the owner, at all times, because its build reads the Pi over ssh (and sometimes the Windows box). An agent that finds cron stopped or the pages wrong reads the cron log and tells the owner. The site deploy never deletes `status/`.
- The minute run builds nothing while `factory/agent/portal_skip.py check` finds its inputs unchanged and the last uploaded build under 3 minutes old (`HART_PORTAL_MAX_AGE` in seconds). The inputs are git's branch and remote tips, the worktree list, the events folder (not the step-timings log, which no page reads), the network data, the API jobs folder and ledger, the hook blocks, the report cards' daily folder and the rc dumps (each from the env name the status build uses), each by its file sizes and times (folders with every file under them, `.log` files and the sessions' cost file `sessions.tsv` left out; the day's events by their lines less the host-load samples). A skipped minute still logs its host-load sample, so the load history keeps one a minute. `portal_skip.py done` records them after a good upload, so a failed upload is tried again at the next eligible run if the data is still changed. GitHub's PR states, the host load and the layout lamps are read live and seen by none of these, so they reach the page at most 3 minutes late. Only exit 3 skips: an error builds.

## Run

```bash
python3 factory/status/build.py OUT --from-checkout   # build the portal from this checkout
```

Nobody types the status: lanes, ETAs and PR states come from the logs and GitHub. The network data holds LAN addresses and is copied into the portal folder only, never committed.
