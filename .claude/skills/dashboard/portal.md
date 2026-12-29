# The status portal: how it works

Detail for the `dashboard` skill. Not a skill: it loads when the skill links here. The skill says what a lead does; this page says how the portal builds lanes, ETAs and pages.

## Lane descriptions

A lane's description on the portal is the first sentence of its What or Work cell in the project page's Lanes table (any table whose first column is Lane; a column named "Work and files" counts as Work); a part such as `P-L23b` uses `P-L23`'s row when it has none. The first `what` logged for a lane is used only when the page has no row for it (an Unowned lane, a page with no Lanes table), so a side branch's `WHAT=` does not replace a lane's row. The lane workflow logs each lane's title (else its `what`, else its brief's first sentence) with the build's `make job-start ... WHAT="..."`, and does not build a lane that has none of them.

The minute portal build counts the lanes missing data (`factory/status/work_check.py`: no description, running with no ETA, an unknown status; projects running with every lane merged) and shows "lanes missing data: N" under "Agents are handling". `python3 factory/status/work_check.py <scratchpad>/st/data/work.json --list` names them.

## ETAs

A lane's ETA is the due time of its job's record (`make jobs`), worked out from the usual times when the job starts and again when its PR opens.

A merge or a close on GitHub ends the lane when it has no other open PR; a lane with another open PR keeps its ETA. A job with no PR ends when its worktree is removed (`make wt-rm`, or the sweep). The five-minute sync ends the rest (`end_stale` in `factory/repo/job_record.py`): a job 3 hours past its due time whose worktree is gone or did not change for 3 hours. A job that names a project lane is never ended this way: its lane stays on the page as lost.

## Who is doing what

The table on the Projects page (`factory/status/doing.py`, `doing` in `work.json`) has a row for each Engineer and each Claude session on the Mac. Nobody writes anything for it.

- **Engineers:** the "Open jobs" and "Latest result" lines of their notes, checked against the newest `JOB n BRIEF`, `ACK` and `RESULT` comments on #2780. A comment newer than the notes wins. Where the two differ the row says "not sure". A brief with no ACK is "ordered", and an ACK past its ETA with no result is "late".
- **Mac sessions:** busy, idle or waiting from Claude Code's own session files. Their helpers come from the job records, so a helper launched without a `Lane:` line shows only once `make ready` opens its PR.
- A helper with an open PR is never "late". Its row says what GitHub shows: "on hold" (the `hold` label), "conflicts with main", "checks running", "checks failed", "checks not started", "waiting to land" (checks passed and a `Reviewed:` line with its findings in the description) or "checks passed" (no such line; GitHub does not show whether a review is running or needed).
- A title that holds a path, an address or the private name is left out.

## Merges

Home's first Railroad gauge and a Work tile show the merged PRs of today. The list comes from `factory/status/merge_local.py`, which reads origin/main's first-parent merge commits; only when git cannot answer does `factory/status/merge_flow.py` ask GitHub, one day per call, through `~/.cache/hart/status/github-cache.json`.

## How it is built and deployed

- `factory/agent/events.py`: the log, `~/.cache/hart/events/YYYY-MM-DD.jsonl`, one JSON line per event, the time stamped by the helper. Shell: `python3 factory/agent/events.py KIND "TEXT" key=value ...`.
- `build.py` runs its data code (`factory/status`, `factory/agent`) from origin/main, extracted to `~/.cache/hart/status-code/<sha>`, so the data is built from one commit; cron's main checkout need not be pulled. A failure there builds with the checkout's code and says so on stderr.
- `factory/status/work.py` writes `data/work.json`; `factory/status/build.py OUT` builds the folder (pages from origin/main's `factory/status/site/`, `work.json`, `cards.json` and `cards-detail.json` (`cards_read.py`: the old scores and the nightly results, [`report-cards.md`](report-cards.md)), `layout.json` from `factory/status/layout.py`, the network project's `netdata.json`).
- `www/scripts/deploy_hartrailroad.sh --portal` builds the portal and copies `status/data/*.json` to the web server, and first the pages when they changed since its last upload; cron runs it every minute from the main checkout, under its own lock, and copies nothing unless `/status/` asks for a login (401, or the passkey redirect to `/oauth2/start` that hands over to the provider's `/authorize`). A site deploy never deletes `status/`.
- A landed page change goes live by itself: the cron run sends it, normally within about 3 minutes of the merge while the Mac is awake. A failed upload is tried again at the next eligible run if the page is still changed. If the page is still old, read the cron log and fix the cause it names. `deploy_hartrailroad.sh --portal-pages` sends the pages alone, after the same login and host key checks. Agents leave it to the owner, at all times, because its build reads the Pi over ssh (and sometimes the Windows box). An agent that finds cron stopped, or the live pages wrong though the log shows no error, reads the cron log and tells the owner.
- Cron reads GitHub with `gh`'s file login (`~/.config/gh/hosts.yml`), not the keychain, which cron cannot open (owner, 2026-11-30). With the login back in the keychain, PRs vanish from the portal: `gh auth token | gh auth login --with-token --insecure-storage`, run by the owner.
- `/status/` is behind the passkey login ([ADR-045](../../../wiki/decisions/ADR-045-passkey-login.md)) and `noindex`: the network page shows LAN addresses and device names. Its data is never committed. nginx checks the oauth2-proxy cookie (7 days, renewed while used) on `/status/`, `/admin/vpn/` and `/sessions/admin/`; the portal bar's Sign out ends the site's and Pocket ID's sessions, and a page whose cookie ran out says "Signed out: reload the page to sign in again".
- The network data is the network project's (`~/dev/net`, `out/netdata.json`, `schema` 1). Its field names are a contract with `site/net/index.html`; that project raises `schema` for a rename and says which fields changed. HART never edits that project's files, and it never builds pages.
- Change a page: edit `factory/status/site/`, preview with `python3 factory/status/build.py <scratchpad>/st/out --from-checkout --no-sample` served on 127.0.0.1, and show the owner on the real page after the merge.

## Unowned

Agent work no project takes (an open `agent/*` PR with no Lane line, a live agent worktree no project event names, a `lane` run with no project) shows as the Unowned project while any of it is open.

## Timeline gaps

The project timeline cuts out any gap of more than 90 minutes with no lane on it and labels the break with its length, so a run of a day or more stays readable (2026-12-01).

## Closing a project

Every project's close lands at least one item from the [tighten backlog](../../../wiki/projects/repo-trim.md#tighten-backlog-owner-d1214-fb2a), or another CI-time or Lean-factory gain, measured against the `clean-baseline-20261214` numbers; the close says which and by how much (owner D1214-fb2a).

`make close-project PROJECT=<page>` (`factory/agent/project_close.py`) asks for a retro only with `RETRO=miss|incident|owner` (a missed definition of done, an incident or the owner's ask) or when the page already has one (owner D1213-8412). It then checks the `## Retro` section's two parts:

- "What worked:" with at least one bullet.
- "What to fix" with at most 3 bullets, each naming a lane id (such as `P-L45`), a PR (`#N`) or `none`. A lesson becomes work, not a new prose rule; other lessons go in [`wiki/lessons.md`](../../../wiki/lessons.md).

When a part is missing it changes nothing and prints a template to paste at the end of the page. A page already done is left as it is.

## When the page is wrong or stale

- "Old data" on a page: the Mac is asleep, or a cron line stopped. Check `crontab -l` for the `--portal` line and the network project's netmon line, and the cron log.
- A lane missing: it has no job record. In its worktree run `make job-start PROJECT=<page> LANE=<id> WHAT="<one line>"`; a lane event changes no lane.
- A wrong state: find the event in the day's file, then fix the tool that wrote it. Never edit or delete lines in the log by hand, except lines a test wrote by mistake.
