---
name: dashboard
description: Use when coordinating more than one lane, agent or session, when the owner asks for status or an ETA, when a lane is blocked or its ETA changes, when a report card is scored or rescored (project, code, data, website UX, agent experience or a new category), when the owner asks for a report card update, a slippage check or how a score moved, or when the status portal (www.hartrailroad.com/status/) shows something wrong or stale.
---

# The status portal, lanes and report cards

The owner follows the work on one page: **https://www.hartrailroad.com/status/work/** (Home at `/status/`, network at `/status/net/`). It builds itself every minute from logs ([ADR-040, 2026-11-30 amendment](../../../wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md)); nobody types rows. The owner wanted pages that generate with little work for the lead (owner, 2026-11-30). This project's own timeline was the first one shown (owner, 2026-11-30).

## What a lead does

1. **Start each lane:** `make wt TOPIC=<topic> PROJECT=<wiki/projects page, no .md> LANE=<id> WHAT="<one line>"` (ids as `3-L7`). It writes the job's record (`make jobs`), which the portal does not read yet.
2. **Tell the portal**, from the lane's worktree: `make note PROJECT=<page> LANE=<id> ETA=23:40 TEXT="remote run started"` puts the lane on the page and ties its branch to it. Stuck: `make note PROJECT=<page> LANE=<id> BLOCKED="waits on owner: mast colour" TEXT="blocked"`; a later note without `BLOCKED` clears it, as does the lane's next lane event. An owner ruling: `make note PROJECT=<page> TEXT="Owner: keep the old desk"`. An `ETA` needs `PROJECT`; the lane workflow posts each round's. ETA forms, and what ends one: [`portal.md`](portal.md), "ETAs".
3. **Start and end a project** with project events when the wiki page has no `Status:` line, or let the page's `Status: active` / `Status: done` decide (the page wins): `python3 factory/agent/events.py project "Wave 3 started" project=<page> status=running`. To end a project with a page, run `make close-project PROJECT=<page>` in a worktree and ship it. It asks for a retro only in some cases ([`portal.md`](portal.md), "Closing a project"). It marks the page done, drops its Lead line (or an old Coordinator line) and its link on the home page's Active projects line, and ends its ETAs. The portal then shows every lane not merged, done or failed as closed. The session-start bulletin and `python3 factory/agent/lanes.py status` print this command for an active or in-progress page whose lanes all merged with no PR open and no lane event for 6 hours, and for a watching page past the date in its Status line; paused and proposed pages are owner holds.
4. Steps of a lane that has no worktree of its own (a host job, a review) go in as lane events: `python3 factory/agent/events.py lane "Remote check green" project=<page> lane=<id> status=review`. Statuses: queued, running, remote, review, ci, merged, done, blocked, failed; the portal shows `closed` for a done project's unfinished lane and logs none.
5. To ask the owner a decision, run `make ask PROJECT=<page or unowned> Q="..." OPTIONS="recommended|other"`; a page's "Waiting on the owner" items become asks by themselves. A question waits in the tray; the Superintendent brings the waiting ones to the owner in batches (`make decisions-waiting`), asks with AskUserQuestion (options in order, the first recommended) and records each reply with `make answer ID=<id> PICK=<letter> [NOTE="..."]`. Needs attention on the portal lists the questions still waiting; GitHub carries none. Failed checks and stopped lands show muted under "Agents are handling".
6. Asked for status or an ETA: reply with the link and one line on the lanes running or blocked. Read the page or `data/work.json` from a fresh `python3 factory/status/build.py <scratchpad>/st --no-sample`; never answer from memory.

Agent work with no project shows as the Unowned project while any of it is open ([`portal.md`](portal.md), "Unowned").

These log themselves: `make land-wait` (merge), `sync_hart_package.sh` and `deploy_hartrailroad.sh` (deploy, with host, exit code and commit), `make remote` (remote, with exit code), and the portal build (a host-load sample a minute). The hook blocks come from the day files `~/.cache/hart/hooks/blocks-YYYY-MM-DD.jsonl`. PR states come from GitHub at each build.

## How it is built and deployed

The log helper, the build from origin/main, the minute cron deploy, the `gh` login cron needs, the network project's data contract and how to change a page: [`portal.md`](portal.md). `/status/` stays behind its login, and its data is never committed. HART never edits the network project's files. Show a page change to the owner on the real page after the merge and a `deploy_hartrailroad.sh --portal-pages` run (cron copies data only).

## Report cards

Four cards are scored nightly on the Mac; the portal still shows the old scores: [`report-cards.md`](report-cards.md). Every score shows as a letter with + or -, the number beside it (owner, 2026-11-28). The portal's Home and Work pages read `docs/report-cards/scores.json` from origin/main.

## When the page is wrong or stale

Old data (the Mac asleep or a cron line stopped), a missing lane (add a lane event naming its branch) or a wrong state (fix the tool that wrote the event): [`portal.md`](portal.md), "When the page is wrong or stale". Never edit or delete event-log lines by hand.
