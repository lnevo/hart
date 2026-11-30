# ADR-043 — The status portal is built from logs and served from the web server

- **Status:** Accepted
- **Date:** 2026-11-30
- **Deciders:** lnevo
- **Related:** [ADR-040](ADR-040-site-deploys-recorded-current-one-at-a-time.md) (site deploys), the `dashboard` skill

## Context

Wave dashboards, the report-card master page and the network pages were claude.ai artifacts. Every row, event and sample on a wave dashboard was typed by the coordinator through `tools/agent/dash_rows.py`, applied by a steward with version pins, and synced against GitHub every 10 minutes; the master page was rebuilt from dumps. The network pages were built by the separate network project on the Mac every 5 minutes, but a Claude session had to republish them, and that project carried the portal and website code as well as the network work. The owner (2026-11-30): "a lot of overhead for the coordinator"; the pages should build themselves from standard logs, and the network project should not have to deal with portal or website work.

## Decision

1. **One portal at `https://www.hartrailroad.com/status/`**, behind HTTP basic auth and `noindex` (it shows LAN addresses and device names): `/status/` home, `/status/net/` network, `/status/work/` waves, lanes, PRs, merges, deploys, host load and report cards.
2. **HART owns every page and the one deploy.** The page source lives in this repo and holds code only: no addresses, no network names, no data. `www/scripts/deploy_hartrailroad.sh --status` builds the portal from `origin/main` and rsyncs only `status/`, with the site deploy's key and lock. A site deploy never deletes `status/`.
3. **The network project only writes data**: one `netdata.json` with a `schema` number. Its field names are the contract with `/status/net/`; a schema the page does not know shows a message, not a blank page. The network project reads nothing from HART and builds no pages.
4. **The work page is built from logs, not typed.** Tools append one JSON line per event (merge, deploy, remote run, worktree, claim, hook block, sample) to the day's file under `~/.cache/hart/events/`, through one helper that stamps the time. Lanes come from branch names (`agent/claude/w<wave>-L<n>-<topic>`), with a `Lane:` line in the PR body as the override. A coordinator types only an ETA or a blocker, with `make note`.
5. **Updates every minute** from a cron line on the Mac, with no Claude session. The network data still changes every 5 minutes. A page whose data is over 5 minutes old says so.
6. The claude.ai dashboards, master page and network pages are retired: left as they are, no longer republished.

## Consequences

- The coordinator's dashboard work is naming lanes in branches and the odd `make note`; no steward, ledger or version pins.
- When the Mac is asleep the portal goes stale and says so.
- `dash_rows.py`, the dashboard steward and the claude.ai master-page refresh are removed once `/status/work/` is live.
