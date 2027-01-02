# The factory watching itself

The status portal shows the agents' lanes, PRs, deploys and report cards on the website, built from logs and from `origin/main`.

**Status:** Live. The portal build runs from cron and publishes `netdata.json` to `status/data/`, the work files to `admin/data/`, and the pages when they changed ([ADR-040](../decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md), amendments of 2026-11-30, 2026-12-26 and 2027-01-02).

## Inputs

- The event log (`factory/agent/events.py`) and the job records `factory/repo/job_record.py` writes.
- GitHub's open and recent PRs; each project's page under `wiki/projects/` on `origin/main`.
- `docs/report-cards/scores.json` and the panel lamps read from JMRI.

## Outputs

- `factory/status/work.py` writes `data/work.json` (whole, for local readers) and, through `work_views.py`, what the admin pages load: `data/work-light.json` and one `data/projects/<id>.json` per project, with its host-load samples; `factory/status/build.py` builds the whole portal folder, pages and data, from `origin/main`.
- `www/scripts/deploy_hartrailroad.sh --portal` (cron, every minute) copies the folder's `data/netdata.json` to the website's `status/data/` and the work files to `admin/data/` (the [2027-01-02 amendment](../decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md)). When the pages changed since its last upload, it sends them first, so a landed page change needs no command. A failed upload is tried again at the next eligible run if the page is still changed; the cron log names the cause. `--portal-pages` copies only the pages. Nothing starts it, and agents leave it to the owner, at all times, because its build reads the Pi over ssh (and sometimes the Windows box). An agent that finds cron stopped or the pages wrong reads the cron log and tells the owner. The site deploy never deletes `status/`.
- The minute run builds nothing while `factory/agent/portal_skip.py check` finds its inputs unchanged and the last uploaded build under 3 minutes old (`HART_PORTAL_MAX_AGE` in seconds). The inputs are:
  - git's remote tips, and which worktrees and branches there are (a commit that is not pushed shows on no page);
  - the event log (today's lines less the host-load samples and the sessions' context readings, the older days by size and time);
  - the network data, the API ledger, each API job's `result.json` and the hook blocks, by size and time.
- When only the network data changed, the run sends that one file and builds nothing: the build only copies it.
- Each minute's run, built or skipped, takes its host-load sample in the background (`portal_skip.py sample`), so a slow Windows box holds up no build; the page shows it with the next build. A sample that is still being taken stops the next one from starting.
- `portal_skip.py done` records the inputs after a good upload, so a failed upload is tried again at the next run. GitHub's PR states, the host load and the layout lamps are read live and seen by none of these inputs, so they reach the page at most 3 minutes late. A session's context reading and its cost (`sessions.tsv`) start no build either; the hand-over order at 70% reads the session's own file, not the page. Only exits 3 (nothing changed) and 4 (the network data alone) skip: an error builds.

## Run

```bash
python3 factory/status/build.py OUT --from-checkout   # build the portal from this checkout
```

Nobody types the status: lanes, ETAs and PR states come from the logs and GitHub. The network data holds LAN addresses and is copied into the portal folder only, never committed.
