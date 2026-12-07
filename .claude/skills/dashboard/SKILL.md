---
name: dashboard
description: Use when coordinating more than one lane, agent or session, when the owner asks for status or an ETA, when a lane is blocked or its ETA changes, when a report card is scored or rescored (project, code, data, website UX, agent experience or a new category), when the owner asks for a report card update, a slippage check or how a score moved, or when the status portal (www.hartrailroad.com/status/) shows something wrong or stale.
---

# The status portal, lanes and report cards

The owner follows the work on one page: **https://www.hartrailroad.com/status/work/** (Home at `/status/`, network at `/status/net/`). It builds itself every minute from logs ([ADR-040, 2026-11-30 amendment](../../../wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md)); nobody types rows. The owner's reasons: the claude.ai dashboards were "a lot of overhead for the coordinator", and the pages should generate "without the coordinator having to do very much" (owner, 2026-11-30). This project's own timeline was the first one shown (owner, 2026-11-30).

## What a coordinator does

1. **Name each lane once, when its worktree starts:** `make wt TOPIC=<topic> PROJECT=<wiki/projects page, no .md> LANE=<id>` (ids as `3-L7`). That `worktree` event ties the branch, and so its PRs, merges and remote runs, to the lane. A lane split in two is two worktrees with the same `LANE`.
   A lane's description on the portal is the first sentence of its What cell in the project page's Lanes table (`| Lane | What |`); a part such as `P-L23b` uses `P-L23`'s row when it has none. A new lane gets its row there before it starts; `make wt` warns when the row is missing.
2. **Type only what no tool knows:** an ETA, a blocker or an owner ruling.
   `make note PROJECT=<page> LANE=<id> ETA=23:40 TEXT="remote run started"` · `make note PROJECT=<page> LANE=<id> BLOCKED="waits on owner: mast colour" TEXT="blocked"` · `make note PROJECT=<page> TEXT="Owner: keep the old desk"`. A later note without `BLOCKED` clears the blocker, as does the lane's next lane event; the ETA note `make ready` and `make land` post keeps it. An `ETA` needs `PROJECT`. An `ETA` is placed from the note that gives it: `HH:MM` is the first such time from an hour before the note on, so `ETA=00:15` noted at 22:44 is tonight and `ETA=23:50` noted at 00:05 is 15 minutes late, not tomorrow; `ETA="Thu 14:00"` is the first such Thursday by the same rule; `ETA="2026-12-05 08:15"` is that day, for anything further off; `ETA=+35m` is 35 minutes from the note.
   ETAs stay current (R56): the lane workflow posts each round's, `make ready` and `make land` take `ETA=HH:MM` or `ETA=+Nm` for the PR's lane (it must be ahead; a bare `HH:MM` within 12 hours), and refuse while its lane or project ETA has passed, printing the command again with `ETA=`. A merge ends the lane's ETA only when the lane has no other open PR. A lane merged outside `make land` takes `make note PROJECT=<page> LANE=<id> TEXT="merged #N"`. The project timeline cuts out any gap of more than 90 minutes with no lane on it and labels the break with its length, so a run of a day or more stays readable (2026-12-01).
3. **Start and end a project** with project events when the wiki page has no `Status:` line, or let the page's `Status: active` / `Status: done` decide (the page wins): `python3 tools/agent/events.py project "Wave 3 started" project=<page> status=running`. To end a project with a page, run `make close-project PROJECT=<page>` in a worktree and ship it: it marks the page done, drops its Coordinator line and its link on the home page's Active projects line, and ends its ETAs. The portal then shows every lane not merged, done or failed as closed. `make orient` prints this command for an active page whose lanes all merged with no PR open and no lane event for 6 hours.
4. Steps of a lane that has no worktree of its own (a host job, a review) go in as lane events: `python3 tools/agent/events.py lane "Remote check green" project=<page> lane=<id> status=review`. Statuses: queued, running, remote, review, ci, merged, done, blocked, failed; the portal shows `closed` for a done project's unfinished lane and logs none.
5. A decision asked of the owner (AskUserQuestion or in chat) is also logged with `make ask PROJECT=<page> Q="..." OPTIONS="recommended|other"`, so it shows under Needs attention, the portal's list of what waits for the owner's answer; `make answer ID=<id> PICK=<letter>` once answered. Failed checks and stopped lands show muted under "Agents are handling".
6. Asked for status or an ETA: reply with the link and one line on the lanes running or blocked. Read the page or `data/work.json` from a fresh `python3 tools/status/build.py <scratchpad>/st --no-sample`; never answer from memory.

Everything else logs itself: `make wt` (worktree), `make land` (merge or land), `sync_hart_package.sh` and `deploy_hartrailroad.sh` (deploy, with host, exit code and commit), `make remote` (remote, with exit code), and the portal build (a host-load sample a minute). Claims come from the `Claimed:` lines of the wiki pages, the hook blocks from `~/.cache/hart/hooks/blocks.jsonl`. PR states come from GitHub at each build.

## How it is built and deployed

- `tools/agent/events.py`: the log, `~/.cache/hart/events/YYYY-MM-DD.jsonl`, one JSON line per event, the time stamped by the helper. Shell: `python3 tools/agent/events.py KIND "TEXT" key=value ...`.
- `build.py` runs its data code (`tools/status`, `tools/agent`) from origin/main, extracted to `~/.cache/hart/status-code/<sha>`, so the pages and their data are always from one commit; cron's main checkout need not be pulled. A failure there builds with the checkout's code and says so on stderr.
- `tools/status/work.py` writes `data/work.json`; `tools/status/build.py OUT` builds the folder (pages from origin/main's `tools/status/site/`, `work.json`, `cards.json`, `history.json`, `layout.json` from `tools/status/layout.py`, the network project's `netdata.json`, `shelf.json`).
- `www/scripts/deploy_hartrailroad.sh --portal` builds and copies only `status/` to the web server; cron runs it every minute from the main checkout, under its own lock, and copies nothing unless `/status/` asks for a login. A site deploy never deletes `status/`.
- Cron reads GitHub with `gh`'s file login (`~/.config/gh/hosts.yml`), not the keychain, which cron cannot open (owner, 2026-11-30). With the login back in the keychain, PRs vanish from the portal: `gh auth token | gh auth login --with-token --insecure-storage`, run by the owner.
- `/status/` is behind HTTP basic auth and `noindex`: the network page shows LAN addresses and device names. Its data is never committed.
- The network data is the network project's (`~/dev/net`, `out/netdata.json`, `schema` 1). Its field names are a contract with `site/net/index.html`; that project raises `schema` for a rename and says which fields changed. HART never edits that project's files, and it never builds pages.
- Change a page: edit `tools/status/site/`, preview with `python3 tools/status/build.py <scratchpad>/st/out --from-checkout --no-sample` served on 127.0.0.1, and show the owner on the real page after the merge.

## Report cards

Rescore a category or answer a slippage check by [`report-cards.md`](report-cards.md). Every score shows as a letter with + or -, the number beside it (owner, 2026-11-28). The portal's Home and Work pages read `docs/report-cards/scores.json` from origin/main, so a merged rescore shows within a minute; there is no page to republish.

## When the page is wrong or stale

- "Old data" on a page: the Mac is asleep, or a cron line stopped. Check `crontab -l` for the `--portal` line and the network project's netmon line, and the cron log.
- A lane missing: its worktree was made without `PROJECT` and `LANE`. Add a lane event for it, naming its branch: `python3 tools/agent/events.py lane "..." project=<page> lane=<id> branch=<branch> status=running`.
- A wrong state: find the event in the day's file, then fix the tool that wrote it. Never edit or delete lines in the log by hand, except lines a test wrote by mistake.
