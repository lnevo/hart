# Status portal (2026-11-30)

Status: active

Decision: [ADR-040, 2026-11-30 amendment](../decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md). Owner's choices, 2026-11-30: one portal at `/status/` on the web server, basic auth and `noindex`; HART builds and deploys every page; the network project writes data only; the work page builds from logs; updates every minute; claude.ai dashboards retired.

## Steps

| Step | What | State |
|------|------|-------|
| 1 | ADR (folded into ADR-040 as the 2026-11-30 amendment) and this page | done |
| 2 | Network project writes `netdata.json` only (schema 1); its site, links and HART reads removed | done |
| 3 | Portal pages (home, net) moved into HART; home reads `scores.json` directly | done |
| 4 | Event log helper; tools write events; `tools/status/work.py` builds the work page data | done |
| 5 | `deploy_hartrailroad.sh --portal`; the site deploy keeps `status/` | done |
| 6 | nginx basic auth and `noindex` on `/status/` (owner approves first); first upload; cron line (owner adds) | |
| 7 | `dashboard` skill rewritten; `dash_rows.py` and the steward removed; claude.ai pages retired | done (skill rewritten; `dash_rows.py`, the sampler, the ledger and the wave template removed) |

## Done when

- `/status/work/` shows this project, finished, with its own timeline from the first event (2026-11-30 11:59) to the first upload (owner, 2026-11-30). Its events are logged from the start in `~/.cache/hart/events/`; the first four are backfilled from file times and marked `backfill`.

## Left for later

- `report_cards_page.py build` and `.claude/skills/dashboard/report-cards.html` built the retired master page; remove them once nobody needs a claude.ai copy.
