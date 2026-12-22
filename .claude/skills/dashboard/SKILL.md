---
name: dashboard
description: Use when coordinating more than one lane, agent or session, when the owner asks for status or an ETA, when a lane is blocked or its ETA changes, when a report card is scored or rescored (project, code, data, website UX, agent experience or a new category), when the owner asks for a report card update, a slippage check or how a score moved, or when the status portal (www.hartrailroad.com/status/) shows something wrong or stale.
---

# The status portal, lanes and report cards

The owner follows the work on one page: **https://www.hartrailroad.com/status/work/** (Home at `/status/`, network at `/status/net/`). It builds itself every minute from logs ([ADR-040, 2026-11-30 amendment](../../../wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md)); nobody types rows. The owner wanted pages that generate with little work for the lead (owner, 2026-11-30). This project's own timeline was the first one shown (owner, 2026-11-30).

## What a lead does

1. **Name each lane once, when its worktree starts:** `make wt TOPIC=<topic> PROJECT=<wiki/projects page, no .md> LANE=<id>` (ids as `3-L7`). That `worktree` event ties the branch, and so its PRs, merges and remote runs, to the lane. A lane split in two is two worktrees with the same `LANE`.
   `make wt PROJECT= LANE=` stops when the page on origin/main has no row for the lane and no `WHAT="<one line>"` is given. Lane descriptions and the "lanes missing data" count: [`portal.md`](portal.md), "Lane descriptions".
2. **Type only what no tool knows:** an ETA, a blocker or an owner ruling.
   `make note PROJECT=<page> LANE=<id> ETA=23:40 TEXT="remote run started"` · `make note PROJECT=<page> LANE=<id> BLOCKED="waits on owner: mast colour" TEXT="blocked"` · `make note PROJECT=<page> TEXT="Owner: keep the old desk"`. A later note without `BLOCKED` clears the blocker, as does the lane's next lane event; the ETA note `make ready` and `make land` post keeps it. An `ETA` needs `PROJECT`. ETA forms (`HH:MM`, `"Thu 14:00"`, a date, `+35m`) and how each is placed: [`portal.md`](portal.md), "ETAs".
   ETAs stay current (R56): the lane workflow posts each round's, `make ready` and `make land` take `ETA=HH:MM` or `ETA=+Nm` for the PR's lane (it must be ahead; a bare `HH:MM` within 12 hours), and move a passed lane or project ETA forward (typical land or ready time, else 30 minutes) and go on. A merge ends the lane's ETA when the lane has no other open PR, even an ETA noted after the merge; a lane with another open PR keeps it. A lane merged outside `make land`, or a review lane whose id differs from its PR's Lane line, takes `make note PROJECT=<page> LANE=<id> TEXT="merged #N"`; it ends the ETA once #N shows merged.
3. **Start and end a project** with project events when the wiki page has no `Status:` line, or let the page's `Status: active` / `Status: done` decide (the page wins): `python3 factory/agent/events.py project "Wave 3 started" project=<page> status=running`. To end a project with a page, run `make close-project PROJECT=<page>` in a worktree and ship it. `make close-project` needs a `## Retro` first ([`portal.md`](portal.md), "Closing a project"). It then marks the page done, drops its Lead line (or an old Coordinator line) and its link on the home page's Active projects line, and ends its ETAs. The portal then shows every lane not merged, done or failed as closed. `make orient` prints this command for an active or in-progress page whose lanes all merged with no PR open and no lane event for 6 hours, and for a watching page past the date in its Status line; paused and proposed pages are owner holds.
4. Steps of a lane that has no worktree of its own (a host job, a review) go in as lane events: `python3 factory/agent/events.py lane "Remote check green" project=<page> lane=<id> status=review`. Statuses: queued, running, remote, review, ci, merged, done, blocked, failed; the portal shows `closed` for a done project's unfinished lane and logs none.
5. To ask the owner a decision, run `make ask PROJECT=<page or unowned> Q="..." OPTIONS="recommended|other"`; a page's "Waiting on the owner" items become asks by themselves. The session the owner talks to (Dispatch, when one runs) gets each waiting question once from its prompt hook and in `orient --short`, asks it with AskUserQuestion (options in order, the first recommended) and records the reply with `make answer ID=<id> PICK=<letter> [NOTE="..."]`. Needs attention on the portal lists the questions still waiting; GitHub carries none. Failed checks and stopped lands show muted under "Agents are handling".
6. Asked for status or an ETA: reply with the link and one line on the lanes running or blocked. Read the page or `data/work.json` from a fresh `python3 factory/status/build.py <scratchpad>/st --no-sample`; never answer from memory.

Agent work with no project shows as the Unowned project while any of it is open ([`portal.md`](portal.md), "Unowned").

Everything else logs itself: `make wt` (worktree), `make land` (merge or land), `sync_hart_package.sh` and `deploy_hartrailroad.sh` (deploy, with host, exit code and commit), `make remote` (remote, with exit code), and the portal build (a host-load sample a minute). Claims come from the `Claimed:` lines of the wiki pages, the hook blocks from `~/.cache/hart/hooks/blocks.jsonl`. PR states come from GitHub at each build.

## How it is built and deployed

The log helper, the build from origin/main, the minute cron deploy, the `gh` login cron needs, the network project's data contract and how to change a page: [`portal.md`](portal.md). `/status/` stays behind its login, and its data is never committed. HART never edits the network project's files. Show a page change to the owner on the real page after the merge and a `deploy_hartrailroad.sh --portal-pages` run (cron copies data only).

## Report cards

Rescore a category or answer a slippage check by [`report-cards.md`](report-cards.md). Every score shows as a letter with + or -, the number beside it (owner, 2026-11-28). The portal's Home and Work pages read `docs/report-cards/scores.json` from origin/main, so a merged rescore shows within a minute; there is no page to republish.

## When the page is wrong or stale

Old data (the Mac asleep or a cron line stopped), a missing lane (add a lane event naming its branch) or a wrong state (fix the tool that wrote the event): [`portal.md`](portal.md), "When the page is wrong or stale". Never edit or delete event-log lines by hand.
