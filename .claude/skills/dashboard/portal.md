# The status portal: how it works

Detail for the `dashboard` skill. Not a skill: it loads when the skill links here. The skill says what a lead does; this page says how the portal builds lanes, ETAs and pages.

## Lane descriptions

A lane's description on the portal is the first sentence of its What or Work cell in the project page's Lanes table (any table whose first column is Lane; a column named "Work and files" counts as Work); a part such as `P-L23b` uses `P-L23`'s row when it has none. The first `what` logged for a lane is used only when the page has no row for it (an Unowned lane, a page with no Lanes table), so a side branch's `WHAT=` does not replace a lane's row. The lane workflow logs each lane's title (else its `what`, else its brief's first sentence) with the build's first `make note ... WHAT="..."`, and does not build a lane that has none of them. `make wt PROJECT= LANE=` stops, making no worktree, when the page on origin/main has no row for the lane and no `WHAT="<one line>"` is given; `WHAT=` is logged on the worktree event.

The minute portal build counts the lanes missing data (`factory/status/work_check.py`: no description, running with no ETA, an unknown status; projects running with every lane merged) and shows "lanes missing data: N" under "Agents are handling". `python3 factory/status/work_check.py <scratchpad>/st/data/work.json --list` names them.

## ETAs

An `ETA` is placed from the note that gives it: `HH:MM` is the first such time from an hour before the note on, so `ETA=00:15` noted at 22:44 is tonight and `ETA=23:50` noted at 00:05 is 15 minutes late, not tomorrow; `ETA="Thu 14:00"` is the first such Thursday by the same rule; `ETA="2026-12-05 08:15"` is that day, for anything further off; `ETA=+35m` is 35 minutes from the note.

A merge ends the lane's ETA when the lane has no other open PR, even an ETA noted after the merge; a lane with another open PR keeps it. A lane merged outside `make land`, or a review lane whose id differs from its PR's Lane line, takes `make note PROJECT=<page> LANE=<id> TEXT="merged #N"`; it ends the ETA once #N shows merged.

## Clean merges

How easily the work merges, not how much. Home's first Railroad gauge and a Work tile show the clean-merge rate: the share of today's merged PRs that no process break touched, with the 7-day rate and the daily rates as a line; the Activity tab lists the breaks. `factory/status/merge_flow.py` builds it into work.json's `friction`.

A break is the process failing so that someone had to do unexpected work; routine is not one (a guard that redirects once, a lint fix, a missing review line, a passed ETA). Kinds:

- **main broken:** main's `check` failed on a push, or a revert merged.
- **collision:** another agent's merge got in the way: a land stopped on a conflict with main, or the head moved under `make land`.
- **repeated check:** a long check had to run again past the first try: a PR's second or later failed check (CI `check`, `make land`'s wait or `make remote`; one failure per commit), or a run re-run. `make ready` runs no unit tests, so CI is where they run first: a PR's first failure is the designed test loop and stays routine.
- **tooling:** the tools broke: a GitHub error, a `check` that never registered, a land killed by a signal.
- **stuck on guard:** one session hit the same guard rule 3 or more times in a row, 30 minutes or less apart. The Activity chart lists these by rule, to show which guard messages do not steer.

A merge is clean when no break names its PR, or its branch before it merged. Stuck and tooling breaks with no PR count in the day's breaks but mark no merge. Merges and check runs come from GitHub one day per call (its search returns at most 1000) through `~/.cache/hart/status/github-cache.json`: the first build reads 14 days, later builds today and yesterday. The merge counts (Merged today, in 14 days) come from the same reads, so they are no longer capped at the newest 100 PRs.

`factory/agent/friction.py` is the older command-line report of guard blocks, land results and subagent turn limits; it counts every block, where the gauge counts only breaks.

## How it is built and deployed

- `factory/agent/events.py`: the log, `~/.cache/hart/events/YYYY-MM-DD.jsonl`, one JSON line per event, the time stamped by the helper. Shell: `python3 factory/agent/events.py KIND "TEXT" key=value ...`.
- `build.py` runs its data code (`factory/status`, `factory/agent`) from origin/main, extracted to `~/.cache/hart/status-code/<sha>`, so the data is built from one commit (the live pages change only with `--portal-pages`); cron's main checkout need not be pulled. A failure there builds with the checkout's code and says so on stderr.
- `factory/status/work.py` writes `data/work.json`; `factory/status/build.py OUT` builds the folder (pages from origin/main's `factory/status/site/`, `work.json`, `cards.json`, `history.json`, `layout.json` from `factory/status/layout.py`, the network project's `netdata.json`, `shelf.json`).
- `www/scripts/deploy_hartrailroad.sh --portal` builds and copies only `status/data/*.json` to the web server (the pages go up by hand with `--portal-pages` after `factory/status/site/` changes on origin/main); cron runs it every minute from the main checkout, under its own lock, and copies nothing unless `/status/` asks for a login (401, or the passkey redirect to `/oauth2/start` that hands over to the provider's `/authorize`). A site deploy never deletes `status/`.
- Cron reads GitHub with `gh`'s file login (`~/.config/gh/hosts.yml`), not the keychain, which cron cannot open (owner, 2026-11-30). With the login back in the keychain, PRs vanish from the portal: `gh auth token | gh auth login --with-token --insecure-storage`, run by the owner.
- `/status/` is behind the passkey login ([ADR-045](../../../wiki/decisions/ADR-045-passkey-login.md)) and `noindex`: the network page shows LAN addresses and device names. Its data is never committed. nginx checks the oauth2-proxy cookie (7 days, renewed while used) on `/status/`, `/admin/vpn/` and `/sessions/admin/`; the portal bar's Sign out ends the site's and Pocket ID's sessions, and a page whose cookie ran out says "Signed out: reload the page to sign in again".
- The network data is the network project's (`~/dev/net`, `out/netdata.json`, `schema` 1). Its field names are a contract with `www/admin/signals/index.html` (the old `net/` page is in `archive/status-portal/`); that project raises `schema` for a rename and says which fields changed. HART never edits that project's files, and it never builds pages.
- Change a page: edit `factory/status/site/`, preview with `python3 factory/status/build.py <scratchpad>/st/out --from-checkout --no-sample` served on 127.0.0.1, and show the owner on the real page after the merge.

## Unowned

Agent work no project takes (an open `agent/*` PR with no Lane line, a live agent worktree no project event names, a `lane` run with no project) shows as the Unowned project while any of it is open; its notes use `make note PROJECT=unowned LANE=U-<pr>`.

## Timeline gaps

The project timeline cuts out any gap of more than 90 minutes with no lane on it and labels the break with its length, so a run of a day or more stays readable (2026-12-01).

## Closing a project

Every project's close lands at least one item from the [tighten backlog](../../../wiki/projects/repo-trim.md#tighten-backlog-owner-d1214-fb2a), or another CI-time or Lean-factory gain, measured against the `clean-baseline-20261214` numbers; the close says which and by how much (owner D1214-fb2a).

`make close-project PROJECT=<page>` (`factory/agent/project_close.py`) closes a page that is not yet done only when it has a `## Retro` section with two parts:

- "What worked:" with at least one bullet.
- "What to fix" with bullets that each name a lane id (such as `P-L45`), a PR (`#N`) or `none`. A lesson becomes work, not a new prose rule.

Without them it changes nothing. It prints the agent outcomes from `factory/agent/agent_outcomes.py` (land success, guard blocks by rule, review findings confirmed by finding-verifier, turn-limit stops) for the project's span, from the day git added the page to today, or the last 7 days when git cannot say. The tool counts by time, not by project. It then prints a template to paste at the end of the page. A page already done is left as it is. The retros in `wiki/projects/process-reset.md` and `ux-eight.md` show the form.

## When the page is wrong or stale

- "Old data" on a page: the Mac is asleep, or a cron line stopped. Check `crontab -l` for the `--portal` line and the network project's netmon line, and the cron log.
- A lane missing: its worktree was made without `PROJECT` and `LANE`. Add a lane event for it, naming its branch: `python3 factory/agent/events.py lane "..." project=<page> lane=<id> branch=<branch> status=running`.
- A wrong state: find the event in the day's file, then fix the tool that wrote it. Never edit or delete lines in the log by hand, except lines a test wrote by mistake.
