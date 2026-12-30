# Make targets

The arguments, refusals and outputs of each `make` target.

`make` lists the targets with one short line each. `make help T=<target>` prints one section of this page. The recipes are in `factory/mk/`. Arguments in `[ ]` are optional.

## Start, ship and land

### wt

`make wt TOPIC=short-topic [AGENT=claude] [PROJECT=<slug> LANE=<id> WHAT="<one line>"] [JOB=<id of a waiting job>]`

Starts a task in its own worktree with `factory/ship.py`. It writes the job record (`make jobs`), or starts the one `JOB` names, and prints the path. It refuses inside a subagent's own worktree.

### job-start

`make job-start PROJECT=<slug> LANE=<id> WHAT="<one line>" [WHERE=cloud|windows] [JOB=<id>]`

Writes a job's record. Run it in the job's worktree, or with `WHERE=cloud|windows` by the lead at dispatch (GitHub then fills the PR and its end). `make wt` and an agent launch with a Lane line write it themselves. `JOB=<id>` starts that waiting job's own record; one that ended or has a PR gets a new record and id.

### job-add

`make job-add WHAT="<one line>" [PROJECT=<slug> LANE=<id>] [NEXT="<next action>"] [TO=<role or person>] [REMOTE=<n of JOB n>] [AT=<place, default last>]`

Puts a job in the queue before its work starts, and prints its id.

### job-move

`make job-move JOB=<id> AT=<place>`

Moves a waiting job to another place in the queue.

### job-close

`make job-close JOB=<id>`

Takes a waiting job out of the queue. Its record stays, ended.

### blocked

`make blocked WHY="..." KIND=owner|ci|review|other`

Says what a stuck job waits on, in its worktree. `WHY=` (empty) clears it, and so does `make ready`.

### ready

`make ready TITLE="..." BODY_FILE=path [FILES="a b"] [MSG="..." | MSG_FILE=path] [PR=N] [REPLACE_BODY=1]`

Ships a lane's work from its worktree with `factory/ship.py`: commit, private host values, public-text and golden checks, push, PR. A full change opens a draft that GitHub's check gates; the other unit tests run there. It stops for a change that feeds a private-reads check. It never merges (`make land` does).

- `FILES`: default every changed file.
- `MSG` or `MSG_FILE`: default `TITLE`.
- `PR=N`: push to open PR N's branch, after `make sync-main PR=N`.

### sync-main

`make sync-main [PR=N] [CONTINUE=1 [KEEP="path ..."] | ABORT=1]`

Merges origin/main (or open PR N's branch) into this worktree with `factory/ship.py`. It refuses uncommitted changes and never pushes.

### triage

`make triage PR=N FINDINGS=<json> [OUT=dir]`

Verifies `/code-review` findings (lane or lead): one headless `finding-verifier` each, and `fix-brief.md` in `~/.cache/hart/triage/<N>/`.

### land

`make land PR=N`

The lead arms GitHub's auto-merge on one PR and returns, with origin/main's `factory/ship.py` (`factory/land/ship.py` fetches it). It refuses a red main (unless `Fixes main red:`), a mixed PR, and a draft whose check has not passed. It never uses `--admin` or `--squash`. `make land-wait` waits for the merge.

### land-wait

`make land-wait PR=N`

Waits for the merge `make land PR=N` armed and for main's push run. Exit codes:

- 0: merged and main green (main checkout fast-forwarded, job done, website deployed)
- 1: nothing merged
- 4: main red
- 5: not watched to the end
- 6: as 0, but merged with a head or a hold label `make land` did not pass

### wt-submodules

`make wt-submodules`

Checks out the submodules the checks need (`external/model-railroad-skills`) in the current worktree, borrowing objects from the main checkout, and links the mirrors, with `factory/ship.py`. It is for a worktree the Agent tool made, which starts with them empty.

### wt-rm

`make wt-rm WT=<path or folder under .claude/worktrees>`

Removes one worktree with `factory/ship.py`. It refuses an open PR, changes, a live session's lock, a process in it and the current folder. Unpushed commits are saved under `refs/rescue/` first. `make land-wait` removes the merged PR's worktree itself; run inside that worktree, its last line names the `make wt-rm` command instead.

### wt-sweep

`make wt-sweep`

Runs the worktree sweep now, the one session start and `make housekeeping` run, with `factory/ship.py`. A merged or idle, clean, unlocked worktree goes; one with changes is moved to `~/.cache/hart/held-worktrees` a day after its merge. It says why each other merged one is kept.

## Sessions and projects

### tab

`make tab TITLE="..."`

Names this session: sets the iTerm tab title (OSC 1 to the session's tty; a tab the owner renamed by hand keeps its name) and records it in `~/.cache/hart/titles`. It refuses a title another running session holds. A session started before `CLAUDE_CODE_DISABLE_TERMINAL_TITLE` was set needs `/exit` and a restart (`/clear` is not enough).

### takeover

`make takeover PROJECT=<slug> [PART="<words>"] [NAME=<session>]`

Makes this session a project's lead, from any checkout. `PART` is for a project whose parts several sessions lead; `NAME` must match this session's name when the registry knows it. It writes the lead's record beside the job records in place of the same part's older one, sets the tab title to the session's name (to "<project> lead" only for a session with no name), and prints the page's Next list and the lane PRs still open.

### close-project

`make close-project PROJECT=<slug> [RETRO=miss|incident|owner]`

Closes a finished project, in a worktree. It sets the page's Status to done, ends its lead records, rewrites the Active projects line of `wiki/home.md` (`make home-projects`; ships with the worktree's PR) and ends its ETAs on the portal and in orient.

A retro is asked only with `RETRO=` (a missed definition of done, an incident or the owner's ask; owner D1213-8412) or when the page has one. Its `## Retro` (What worked; What to fix, at most 3, each naming a lane, a PR or none) is checked, and the agent outcomes and a template print without one. Other lessons go in `wiki/lessons.md`.

### home-projects

`make home-projects`

Writes the Active projects line of `wiki/home.md` from the `wiki/projects` pages whose Status is active (oldest title date first). `make static` fails when it is out of date; `make close-project` runs it.

### clear-self

`make clear-self HANDOVER=<file> TASKS=closed [DRY=1]`

A session clears itself, as the last action of a turn at a milestone. It runs the `clear-ready` checks, then a detached waiter types `/clear` into this session's own iTerm2 tab once it is idle with an empty input line, waits for the recap and types the continue prompt. It gives up and types nothing if the session is not idle within 2 minutes or takes new work (log in `~/.cache/hart/clear/<pid>-self.log`). `DRY=1` starts no waiter.

### clear-ready

`make clear-ready HANDOVER=<file> TASKS=closed`

The checks of `make clear-self` without the waiter, for the fallback. It checks the handover (`## Goal`, `## Decisions`, `## Open PRs`, `## Next step`; written in the last 10 minutes) and that nothing of this session runs, then marks it ready for 10 minutes.

### clear-session

`make clear-session NAME=<tab title> [DRY=1]`

Fallback for a stuck session, run from another session. It types `/clear` and Return into that idle, ready session's iTerm2 tab and waits for its cleared line and recap, then types `/rename <tab title>` and a one-line continue prompt. `DRY=1` runs every check and types nothing.

### clear-engineer

`make clear-engineer NAME="Cloud Engineer 2" IDLE=yes`

Clears a cloud or Windows Engineer between jobs, for the Dispatcher and project leads. `IDLE=yes`, for a cloud Engineer only, is your word that no order was sent to it since its last result. It refuses on an open job in its notes, a newest comment for it on PR 2780 that is not its result, a busy pane or a set operating flag. The proof after it is in the `cloud-engineer` skill.

## Owner decisions

### decided

`make decided PROJECT=<slug> Q="..." D="..."`

Records a decision the owner made in chat, on this machine only, never published.

### decisions

`make decisions FIND=<word>`

Searches every recorded decision and the standing rulings, with no date limit.

### decisions-waiting

`make decisions-waiting`

Lists the owner questions that still wait, with their options (the Superintendent brings them in batches).

### ask

`make ask PROJECT=<slug or unowned> Q="..." OPTIONS="recommended|other" [LANE=<id> SESSION=<tab title> WHY="why A" CONTEXT="..." | CONTEXT_FILE=<file> BLOCKS="what waits" LINKS="pr:N|project:slug|https://..." CONFIDENCE=high|medium|low|<percent> MOCKUP=<claude.ai artifact link>]`

Asks the owner a decision. The session the owner talks to asks it; the portal lists it and the GM tray at `/admin/#decisions` shows its card. The context holds at most 1500 characters. The card fields pass a filter for personal info, addresses, paths and keys. With no context it warns, and the owner may ask for more info.

### ask-context

`make ask-context ID=<id> CONTEXT="..." | CONTEXT_FILE=<file> [SESSION=<tab title>]`

Adds or replaces the context of a waiting owner decision, as asked by an owner info ticket. The card then shows "Added HH:MM by <session>".

### answer

`make answer ID=<id> PICK=<letter> [NOTE="..."]`

Records the owner's pick from a pasted answer block. With no `ID` it lists the recent answers (`PICK` or `NOTE` without `ID` is refused).

### answer-status

`make answer-status ID=<id>`

One line for an owner decision before re-asking it or acting on a reply: waiting, answered `<pick>` or none.

### ticket-done

`make ticket-done ID=<T-id> [NOTE="..."]`

Closes an owner ticket once handled, so orient, the session-start bulletin and the status page stop listing it. An unknown id is an error.

## Status and capacity

### orient

`make orient [VERBOSE=1]`

Who works on what: worktrees in progress, the Leads line, operating flag, last deploys, open PRs, what waits to be pulled in, launches by pool from the launch log. It refreshes the in-flight list the edit guard reads. The hosts' detail lines and overlap past 5 files go to the full report (`~/.cache/hart/logs/orient-<folder>.log`); `VERBOSE=1` prints it all.

### jobs

`make jobs`

Jobs in progress, one record each (`factory/repo/job_record.py`, `~/.cache/hart/jobs/<id>.json`): state, lost or no lander, due, title and PR, then the waiting jobs in their order (`make job-add`). A bad record is named and skipped.

### inflight

`make inflight [OFFLINE=1]`

What other open PRs and live worktrees change, with their owners (R6). Lane briefs run it before the first edit. `OFFLINE=1` prints the last list.

### capacity

`make capacity [CAN=light|edit|heavy [HOST=mac] [WAIT=1 [TIMEOUT=20m]]] [FOR=edit|review|heavy|measure]`

One line per pool (Mac, Windows, the Claude plan, API, Codex, Grok, cloud): free, busy, blocked or no reading, why, and the age of the reading (`factory/agent/pool_lines.py`). The Mac's line has the free agent slots now from cores and load, and heavy-job slots from our own held slot locks weighted by their cores (`check.sh`, panels, tests 4; golden 1, 2 slots), with the load only an overload guard.

- `CAN=light|edit|heavy` exits 1 on hold. `CAN=heavy` says which host a job that may run remotely goes to: Windows when the Mac is busy and a Windows slot is free.
- `HOST=mac` with `CAN=heavy` counts the Mac slot only.
- `WAIT=1` checks every 30 s until go; `TIMEOUT` defaults to 30m.
- `FOR=...` names the pool that should take that kind of job, why, and the next best (advice only, exits 0, goes without `CAN`).

### launch-log

`make launch-log POOL=plan|api|cloud|codex|grok NAME=<agent or job> [CAP=<dollars, required for api>] [BRIEF=<brief id>]`

Records one launch in the launch log (`~/.cache/hart/launch-log.tsv`; `archive/history/wiki/projects/budget-controls.md`, L1). With no `POOL`, it prints launches and caps by pool for the last `DAYS` (7).

### api-pace

`make api-pace [TICK=1] [BALANCE=<dollars> [AT=<ISO local time>]] [HOLD=<name>] [RELEASE=<name>]`

API pace guard (`archive/history/wiki/projects/budget-controls.md`, L4): the API balance against the target line (to the $15 reserve at `RESERVE_UNTIL`, then 0 by `USE_ALL_BY`; both times are in `factory/agent/budget_forecast.py`). Under it, hold. Over it, launch the first job in `~/.cache/hart/api-jobs/queue/` that is not held, has its after PRs merged and `make capacity CAN=edit` says go for. It also holds when today's spend plus the job's cap would pass today's budget. The plan pool is untouched.

- `TICK=1` (the desk's 30-minute brief) logs one pace line in the launch log and acts.
- `BALANCE` with `AT` sets the reading in `~/.config/hart/api-balance.toml`.
- `HOLD` and `RELEASE` hold or release a queued job.

### codex-review

`make codex-review NAME=<job> PR=<n> HEAD=<sha> BRIEF=<file> [LANE=<lane brief>] [OLD=<last reviewed sha> LAST=<last review>] [CHECKED=<file>]`

One Codex review of a PR (`factory/agent/codex_review.py`). Run it in the background; its end is the notice. It makes `~/.cache/hart/codex-jobs/NAME`, logs the launch, runs Codex there (at most 30 minutes) and prints the path of `findings.md`. `OLD` with `LAST` is a second round. It refuses from 70% of the Codex week.

### status-preview

`make status-preview BRANCHES="topic-or-branch-or-PR ..." [OUT=dir]`

The status portal as it will look once branches merge: origin/main with each merged, built to a temp folder (printed). Nothing is pushed.

### housekeeping

`make housekeeping [DRY=1]`

Runs the worktree sweep and the owner alarms (main red twice, portal stale, a worktree kept over 24 h). Notes over 30 days old are moved to `.claude/progress/archive` and kept for good. Logs, per-session context files and Codex job folders over 30 days old are deleted (`age_prune.py`), as are worktrees held for 30 days (`held_prune.py`) and merged local branches (`git branch -d`). `DRY=1` names them only. Cron runs it hourly.

### session-watch

`make session-watch [DRY=1] [TYPE=1]`

One pass of the session watch (launchd runs it every few minutes; plist: `session_watch.py plist`; not installed by a target). It writes to `~/.cache/hart/inbox`: context alerts at 50% and at each 10 points more (firmer from 70%), a red or unlanded agent PR and a stale `desk-state.md`. `DRY=1` prints the alerts and writes nothing. `TYPE=1` types a pointer into the tab of a role with no `inbox-wait`.

### inbox-wait

`make inbox-wait ROLE=<role>`

Blocks (a sleep-loop, no tokens) until the inbox of `ROLE` (desk, superintendent or a session name) holds unread alerts, prints them and exits. Run it as a background shell and start it again after handling the alert.

### ux-measure

`make ux-measure [COMMIT=HEAD] [BASE=url] [PAGES="/a/ /b/"] [FRESH=1] [JSON=1] [RUBRIC=ux-1] [LOCAL=1]`

Scores the website UX areas by fixed rules on the slices' pages of the live site, in headless Chrome. Chrome measurements are cached by commit and the served pages kept in `~/.cache/hart/ux-measure`; links are checked each run. The last line names the result file.

| Rubric | Rules | Written to |
|---|---|---|
| ux-6 (default) | `factory/agent/ux_rubric_6.toml`: the eight measured areas and Facts sourced, weighted by source tier, and Value to readers from the facts register, `factory/agent/ux_facts.py` | `ux6-*.json` |
| ux-5 | `factory/agent/ux_rubric_5.toml`: Facts sourced not weighted | `ux5-*.json` |
| ux-2 | `factory/agent/ux_rubric_2.toml` | `ux2-*.json` |
| ux-1 | the earlier rules of `factory/agent/ux_rubric.toml` | `ux-*.json` |

Without `BASE`, when the Mac is busy (its heavy slot is taken, or the load is over `HART_BUSY_LOAD`, default the core count) and a Windows slot is free, a checkout with no uncommitted or untracked files runs it on the Windows box, pushed or not, and the result JSON is written into the Mac's cache under the same name (`factory/agent/ux_remote.py`). `LOCAL=1` or `BASE` keeps it on the Mac.

## Checks

### check

`make check`

Runs every repo check.

### static

`make static`

Quick local checks before a push or `make remote`: `check.sh`'s static group, less the `panels-*` jobs (about 20 s warm). Each run adds one row to the local timings log, the static series of the Build times page.

### test

`make test TESTS="tools/hosts/tests factory/audit/tests/test_x.py" [LOCAL=1]`

Unit tests folders or files in a heavy slot. When the Mac is busy (its heavy slot is taken, or the load is over `HART_BUSY_LOAD`, default the core count) and a Windows slot is free, a checkout with no uncommitted or untracked files runs them on the Windows box, pushed or not (`make remote`'s path); else they run on the Mac. `LOCAL=1` keeps them on the Mac.

### pr-kind

`make pr-kind`

Says whether this branch needs `make remote`: prints docs or full, with the reason.

### remote

`make remote CMD="./factory/check.sh"`

Runs a command on the Windows box's WSL, at this commit. A commit origin lacks goes as a git bundle, and is refused while files here are uncommitted or untracked.

### cost

`make cost [CI=<n>] [DAYS=<n>]`

Where the time goes: the step-timings log ranked by total seconds (waits, ready phases, check jobs, unit modules). `CI=<n>` adds GitHub's job times of the last n passed check runs; `DAYS=<n>` is the window (default 7).

### snapshot

`make snapshot DIR=<empty folder> [REV=<commit>] [PACKAGE=1]`, or `make snapshot A=<folder> B=<folder>`

Rebuilds a commit's generated outputs, all but the panels, in a temporary clone and keeps them in a folder: publications, site data and the builds of `factory/pipeline/golden.toml` (the full site, wiring deck, LCOS plan, card template). `make panels CHECK=1` checks the panels. `PACKAGE=1` adds the stage-only host packages; nothing is sent. It holds a heavy slot, about 4 minutes. It is the before-and-after proof of ADR-044's moves.

With `A` and `B` it compares two snapshots instead, and exits 0 only when every file, step and deletion matches, each file by its kind in `factory/pipeline/golden.toml`: bytes, photos by name, Office files by zip contents, the LE panel by structure.

### venv

`make venv`

Builds or updates the repo's Python: `HART_VENV` (default `~/.cache/hart/venv-<version>`) at the version in `.python-version`, with `requirements.txt` and the ruff and mypy pins (PyMuPDF is installed with `--no-deps`). `make ready`, `make land` and `make check` refuse a Python that does not match.

### submodules

`make submodules`

Checks out every `external/` submodule at the commit hart records.

## Builds

### panels

`make panels [CHECK=1] [BG=1]`

Rebuilds every panel drawn from the schematic, in order. `CHECK=1` only checks, on Windows when the Mac is busy, as `make test` does. It holds a heavy slot. `BG=1` runs it in the background (`make panels-wait` for the result).

### panels-wait

`make panels-wait`

Waits for this checkout's `make panels BG=1` job, prints its log's end and exits with its code.

### wiring-freeze

`make wiring-freeze CP="CP 107"`

Freezes a main or upper control point's wiring into `wiring.csv` once it is wired.

### desks

`make desks`

Rebuilds the CATS desks (generated from the schematic).

### panelpro-test

`make panelpro-test`

Loads `tables.xml` in real PanelPro on this Mac. It holds a heavy slot.

### twin

`make twin [SMOKE=1]`

The signal twin's scenario run, by hand only (a twin PanelPro window on the Mac; never in CI or `make ready`). The full run takes about 10 minutes, `SMOKE=1` about 3 (every clear and conflict case, one occupied case per occupancy sensor; run it before handing over a twin-touching PR). It refuses while operating or while any JMRI or CATS runs, and exits 1 when a case fails. The report is in `.cache/hart/twin/<date-time>/` ([signal twin](../../wiki/pipelines/signal-twin.md)).

### sml-snapshot

`make sml-snapshot RUN=.cache/hart/twin/<date-time>`

Stores a twin run's resolved SML in `jmri/layouts/hart/data/schematic/sml_resolved.json`, the LCOS mast sheets' source.

### site-data

`make site-data`

Builds every file the site build makes instead of committing (ADR-036) for the local preview: the generated JSON and the build-times feed in `www/` (`serve_portal.py` does it at start).

### publications

`make publications`

Regenerates `docs/ops` from hart-ops.

## Operations data

### ops-pull

`make ops-pull`

Brings Pi Operations Pro session state into the repo.

### roster-pull

`make roster-pull`

Brings the Pi's DecoderPro roster into the repo master (`jmri/layouts/hart/roster`).

### sts-pull

`make sts-pull`

Copies the live STS backups and a database dump off the Pi.

### sts-snapshot

`make sts-snapshot`

Reads the live STS (GET only) into `ops/hart-ops/data/sts_snapshot/`. `STS_API_URL` overrides the Pi; `HART_STS_HELPERS` names sts-helpers.

### sts-review

`make sts-review`

After a session: a fresh snapshot of the live STS (GET only), then what differs from the masters `sts_locations.csv`, `sts_shipments.csv`, `sts_stations.csv` and `sts_jobs.csv` and what the push tool would change (`ops/hart-ops/sts/sts_push.py`).

### drift

`make drift [LIVE=1] [JSON=- | JSON=<file>] [ALL=1]`

The masters (locos, cars, trains, industries, spots, STS masters) against their copies in the repo, read only. `LIVE=1` compares with copies fetched read only from the Pi and the STS now (`STS_API_URL` overrides the Pi; refused while operating). Detail: `ops/hart-ops/docs/drift.md`.

### waybills

`make waybills [ARGS="--list-only" | ARGS="--record" | ARGS="--session N"]`

Waybills to print for the session: open STS car orders (Pi) less the pairs on hand, as HART-CCWB-001 labels.

### speedmatch

`make speedmatch ARGS="pom proposal.json"`

Speed-matching tools in one command. `ARGS="--help"` lists them.

## Hosts and deploys

### deploy-layout

`make deploy-layout`

Deploys to the Pi and Windows (kept on the same commit).

### deploy-status

`make deploy-status [HOSTS="--pi --win"]`

Shows which commit each layout host last got.

### redeploy

`make redeploy COMMIT=<sha> HOSTS="--pi --win"`

Redeploys an older commit (rollback).

### deploy-site

`make deploy-site`

Deploys www.hartrailroad.com.

### mac-launch

`make mac-launch [DRY=1]`

Owner only: quits the Mac's PanelPro, brings the main checkout to origin/main, installs its Mac files and starts PanelPro. `DRY=1` runs the checks only.

### tables-pull

`make tables-pull`

Keeps a Mac PanelPro Store in `media/pulled-stores` in the main checkout for `jmri/build/schematic/split_store.py` (`tables.xml` is generated).

### tables-pull-pi

`make tables-pull-pi`

Keeps a Pi PanelPro Store in `media/pulled-stores` in the main checkout for `jmri/build/schematic/split_store.py` (`tables.xml` is generated).

### data-backups

`make data-backups`

Backup report, read-only (ADR-035): when the Pi and Windows backups last ran in full (OVERDUE after 2 days Pi, 9 days Windows), then the size, newest file and newest local backup of each gitignored data set.

### mqtt-clean

`make mqtt-clean [ARGS="--clear"]`

Lists the retained MQTT junk topics `clear_mqtt_cmd_sensor_retain.py` finds on the layout broker. `ARGS="--clear"` removes them.

### mqtt-watch

`make mqtt-watch`

Watches `_discard` writes on the layout broker with timestamps, read-only (Ctrl-C stops). Run it while testing.
