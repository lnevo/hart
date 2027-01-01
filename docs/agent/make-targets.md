# Make targets

The arguments, refusals and outputs of each `make` target.

`make` lists the targets with one short line each. `make help T=<target>` prints one section of this page. The recipes are in `factory/mk/`. Arguments in `[ ]` are optional.

## Start, ship and land

### wt

`make wt TOPIC=short-topic [PROJECT=<slug> LANE=<id> WHAT="<one line>"] [JOB=<id of a waiting job>]`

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

Takes a waiting job out of the queue, or ends a finished cloud or Windows job (`WHERE=cloud|windows`) that has no PR. Its record stays, ended. It refuses any other job.

### blocked

`make blocked WHY="..." KIND=owner|ci|review|other`

Says what a stuck job waits on, in its worktree. `WHY=` (empty) clears it, and so does `make ready`.

### ready

`make ready TITLE="..." BODY_FILE=path [FILES="a b"] [MSG="..." | MSG_FILE=path] [PR=N]`

Ships a lane's work from its worktree with `factory/ship.py`: commit, merge of origin/main, private host values, UX of changed pages, public text of the changed files, the unit tests that use what changed, golden check, push, PR. A change that feeds a check that reads the owner's plan also runs the plan checks on the Mac. A full change opens a draft that GitHub's check gates. A failed check stops it before the push; the golden check stops it only when a build fails, and lists the outputs that differ from main's in the PR body. It never merges (`make land` does).

- `FILES`: default every changed file, a moved submodule pin among them. An untracked `pr-body*.md` is left out, an untracked file given as `BODY_FILE` or `MSG_FILE` stays out of later runs too, and so does a submodule whose checkout lacks its pinned commit.
- `MSG` or `MSG_FILE`: default `TITLE`.
- `BODY_FILE`: any UTF-8 text file. On an open PR it replaces the description, and `TITLE` the title; the `Lane:` line stays when the file has none. For a new PR the default is the commit message (`MSG` or `MSG_FILE`), else the message of the branch's own latest commit: its first line is the default `TITLE` and the rest is the body (the first line again when there is no more).
- `PR=N`: push to open PR N's branch, after `make sync-main PR=N`.

### sync-main

`make sync-main [PR=N] [CONTINUE=1 [KEEP="path ..."] | ABORT=1]`

Merges origin/main (or open PR N's branch) into this worktree with `factory/ship.py`. It never pushes. Uncommitted work may stay in the tree, and `ABORT=1` keeps it, except edits made during the merge to files the merge itself changed. Git refuses the merge when it would overwrite an uncommitted file, or when a change is staged; the message names the files to commit or stash.

### land

`make land PR=N`

Lands one PR, start to end; run it as a background command. The lead's command arms GitHub's auto-merge with origin/main's `factory/ship.py` (`factory/land/ship.py` fetches it), then waits for the merge and for main's push run. A draft whose check still runs waits for it first, up to an hour. While main is red or has a serious CodeQL alert open, the first landing it stops gets the fix as a job (`main-red-<run>`, `codeql-<number>`), only that job's branch lands, and every other landing waits up to an hour and then lands by itself. It refuses a mixed PR, and a draft whose check failed. It never uses `--admin` or `--squash`. The wait ends with one of these codes (in the last line and `~/.cache/hart/land/N.result`):

- 0: merged and main green (main checkout fast-forwarded, job done, website deployed)
- 1: nothing merged
- 4: main red
- 5: not watched to the end
- 6: as 0, but merged with a head or a hold label `make land` did not pass

### land-wait

`make land-wait PR=N`

Takes up again a `make land` that was stopped after it armed the merge: the wait alone, with the same codes.

### wt-submodules

`make wt-submodules`

Checks out the submodules the checks need (`external/model-railroad-skills`) in the current worktree, borrowing objects from the main checkout, and links the mirrors, with `factory/ship.py`. No agent has to run it: the first Bash call in a worktree the Agent tool made starts it, and `make ready` waits for it or does an unfinished one again.

### wt-rm

`make wt-rm TOPIC=<topic>` or `make wt-rm WT=<path or folder under .claude/worktrees>`

Removes one worktree with `factory/ship.py`. It refuses an open PR, changes, a live session's lock, a process in it and the current folder. Unpushed commits are saved under `refs/rescue/` first. `make land` removes the merged PR's worktree itself; the hourly sweep takes one that `make land` ran inside.

### wt-sweep

`make wt-sweep`

Runs the worktree sweep now, the one `make housekeeping` runs hourly, with `factory/ship.py`. A merged or idle, clean, unlocked worktree goes; one with changes is moved to `~/.cache/hart/held-worktrees` a day after its merge. It says why each other merged one is kept.

## Sessions and projects

### tab

`make tab TITLE="..."`

Names this session, once: `make takeover` and `make clear-self` keep the name. It sets the iTerm tab title (OSC 1 to the session's tty; a tab the owner renamed by hand keeps its name) and records it in `~/.cache/hart/titles`. It refuses a title another running session holds. A session started before `CLAUDE_CODE_DISABLE_TERMINAL_TITLE` was set needs `/exit` and a restart (`/clear` is not enough).

### takeover

`make takeover PROJECT=<slug> [PART="<words>"] [NAME=<session>]`

Makes this session a project's lead, from any checkout. `PART` is for a project whose parts several sessions lead; `NAME` must match this session's name when the registry knows it. It writes the lead's record beside the job records in place of the same part's older one, sets the tab title to the session's name (to "<project> lead" only for a session with no name), and prints the page's Next list and the lane PRs still open.

### close-project

`make close-project PROJECT=<slug> [RETRO=miss|incident|owner]`

Closes a finished project, in a worktree. It sets the page's Status to done, ends its lead records, rewrites the Active projects line of `wiki/home.md` (`make home-projects`; ships with the worktree's PR) and ends its ETAs on the portal and in orient.

A retro is asked only with `RETRO=` (a missed definition of done, an incident or the owner's ask) or when the page has one. Its `## Retro` (What worked; What to fix, at most 3, each naming a lane, a PR or none) is checked, and the agent outcomes and a template print without one. Other lessons go in `wiki/lessons.md`.

### home-projects

`make home-projects`

Writes the Active projects line of `wiki/home.md` from the `wiki/projects` pages whose Status is active (oldest title date first). `make static` fails when it is out of date; `make close-project` runs it.

### clear-self

`make clear-self HANDOVER=<file> TASKS=closed [DRY=1]`

A session clears itself, as the last action of a turn. It runs the `clear-ready` checks, then a detached waiter types `/clear` into this session's own iTerm2 tab once it is idle with an empty input line, waits for the recap and types the continue prompt. It gives up and types nothing if the session is not idle within 2 minutes or takes new work (log in `~/.cache/hart/clear/<pid>-self.log`). `DRY=1` starts no waiter.

### clear-ready

`make clear-ready HANDOVER=<file> TASKS=closed`

The checks of `make clear-self` without the waiter, for the fallback. It checks the handover (`## Goal`, `## Decisions`, `## Open PRs`, `## Next step`; written in the last 10 minutes) and that nothing of this session runs, then marks it ready for 10 minutes.

### clear-session

`make clear-session NAME=<tab title> [DRY=1]`

Fallback for a stuck session, run from another session. It types `/clear` and Return into that idle, ready session's iTerm2 tab and waits for its cleared line and recap, then types `/rename <tab title>` and a one-line continue prompt. `DRY=1` runs every check and types nothing.

### clear-engineer

`make clear-engineer NAME="Cloud Engineer 2" IDLE=yes`

Clears a cloud Engineer between jobs, for project leads. `IDLE=yes`, always required, is your word that no order was sent to it since its last result. It refuses on an open job in its notes, or a newest comment for it on PR 2780 that is not its result. The proof after it is in the `cloud-engineer` skill.

## Owner decisions

### decided

`make decided PROJECT=<slug> Q="..." D="..."`

Records a decision the owner made in chat, on this machine only, never published. Dialog and tray picks record themselves.

### decisions

`make decisions FIND=<word>`

Searches every recorded decision and the standing rulings, with no date limit.

### decisions-waiting

`make decisions-waiting`

Lists the owner questions that still wait, with their options (the lead brings them in batches).

### ask

`make ask PROJECT=<slug or unowned> Q="..." OPTIONS="recommended|other" [LANE=<id> SESSION=<tab title> WHY="why A" CONTEXT="..." | CONTEXT_FILE=<file> BLOCKS="what waits" LINKS="pr:N|project:slug|https://..." CONFIDENCE=high|medium|low|<percent> MOCKUP=<claude.ai artifact link>]`

Asks the owner a decision. The session the owner talks to asks it; the portal lists it and the GM tray at `/admin/#decisions` shows its card. The context holds at most 1500 characters. The card fields pass a filter for personal info, public IP addresses, local host names, paths and keys. With no context it warns, and the owner may ask for more info. A note the owner saves with no pick is a comment, which `make orient` lists. `SESSION` is this session unless given.

### ask-context

`make ask-context ID=<id> CONTEXT="..." | CONTEXT_FILE=<file> [SESSION=<tab title>]`

Adds or replaces the context of a waiting owner decision. It answers an "Owner wants more info" line, which then stops showing. `SESSION` is this session unless given.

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

Who works on what: worktrees in progress, the Leads line, operating flag, last deploys, open PRs, what waits to be pulled in, launches by pool from the launch log. It refreshes the in-flight list the edit guard reads. Owner answers, idle worktrees, the hosts' detail lines and overlap past 3 files are counts here and go to the full report (`~/.cache/hart/logs/orient-<folder>.log`); `VERBOSE=1` prints it all.

### jobs

`make jobs`

Jobs in progress, one record each (`factory/repo/job_record.py`, `~/.cache/hart/jobs/<id>.json`): state, lost or no lander, due, title and PR, then the waiting jobs in their order (`make job-add`). A bad record is named and skipped.

### inflight

`make inflight [OFFLINE=1]`

What other open PRs and live worktrees change, with their owners (R6). The edit guard gives the same list as a warning at the edit, and refuses an edit of a file main has already changed until `make sync-main`. `OFFLINE=1` prints the last list.

### capacity

`make capacity [CAN=light|edit|heavy [HOST=mac] [WAIT=1 [TIMEOUT=20m]]] [FOR=edit|review|heavy|measure]`

One line per pool (Mac, Windows, the Claude plan, API, Codex, Grok, cloud): free, busy, blocked or no reading, why, and the age of the reading (`factory/agent/pool_lines.py`). The Mac's line has the free agent slots (the agent ceiling minus the busy Claude processes), and heavy-job slots from our own held slot locks weighted by their cores (`check.sh`, panels, tests 4; golden 1, 2 slots), with the load only an overload guard for both.

- `CAN=light|edit|heavy` exits 1 on hold. `CAN=heavy` says which host a job that may run remotely goes to: Windows when the Mac is busy and a Windows slot is free.
- `HOST=mac` with `CAN=heavy` counts the Mac slot only.
- `WAIT=1` checks every 30 s until go; `TIMEOUT` defaults to 30m.
- `FOR=...` names the pool that should take that kind of job, why, and the next best (advice only, exits 0, goes without `CAN`).

### launch-log

`make launch-log POOL=plan|api|cloud|codex|grok NAME=<agent or job> [CAP=<dollars, required for api>] [BRIEF=<brief id>]`

Records one launch in the launch log (`~/.cache/hart/launch-log.tsv`; `archive/history/wiki/projects/budget-controls.md`, L1). With no `POOL`, it prints launches and caps by pool for the last `DAYS` (7).

### api-pace

`make api-pace [BALANCE=<dollars> [AT=<ISO local time>]]`

The API balance left, today's spend and today's budget. `tools/api-jobs/claude-api-job` checks the same figures before each launch (the $15 reserve until `RESERVE_UNTIL`, 0 by `USE_ALL_BY`, both in `factory/agent/budget_forecast.py`). The plan pool is untouched.

`BALANCE` with `AT` sets the reading in `~/.config/hart/api-balance.toml`.

### codex-review

`make codex-review NAME=<job> PR=<n> HEAD=<sha> BRIEF=<file> [LANE=<lane brief>] [OLD=<last reviewed sha> LAST=<last review>] [CHECKED=<file>]`

One Codex review of a PR (`factory/agent/codex_review.py`). Run it in the background; its end is the notice. It makes `~/.cache/hart/codex-jobs/NAME`, logs the launch, runs Codex there (at most 30 minutes) and prints the path of `findings.md`. `OLD` with `LAST` is a second round. It refuses from 70% of the Codex week.

### status-preview

`make status-preview BRANCHES="topic-or-branch-or-PR ..." [OUT=dir]`

The status portal as it will look once branches merge: origin/main with each merged, built to a temp folder (printed). Nothing is pushed.

### housekeeping

`make housekeeping [DRY=1]`

Runs the worktree sweep and the owner alarms (main red twice, portal stale). Notes over 30 days old are moved to `.claude/progress/archive` and kept for good. Logs, per-session context files and Codex job folders over 30 days old are deleted (`age_prune.py`), as are worktrees held for 30 days (`held_prune.py`) and merged local branches (`git branch -d`). Comments on PR #2780 over 2 days old are moved to `~/.local/share/hart/crew-channel-archive/pr2780-comments.jsonl` and deleted on GitHub (`crew_archive.py`), except the newest for each Engineer and those of a job with no RESULT. It rebuilds the data of the Build Times and Code Size pages and sends that one file to the website. `DRY=1` only says what would go. Cron runs it hourly.

### ux-measure

`make ux-measure [COMMIT=HEAD] [BASE=url] [PAGES="/a/ /b/"] [FRESH=1] [JSON=1] [LOCAL=1]`

Scores the website UX areas by fixed rules on the slices' pages of the live site, in headless Chrome. Chrome measurements are cached by commit and the served pages kept in `~/.cache/hart/ux-measure`; links are checked each run. The last line names the result file.

The rubric is `factory/agent/ux_rubric.toml`, version `ux-6`: the eight measured areas, and Facts sourced (weighted by source tier) and Value to readers from the facts register (`factory/agent/ux_facts.py`). A run is written to `ux6-*.json`.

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

Says whether this branch is docs-only or needs the full checks, with the reason.

### remote

`make remote CMD="./factory/check.sh"`

Runs a command on the Windows box's WSL, at this commit. A commit origin lacks goes as a git bundle, and is refused while files here are uncommitted or untracked.

### snapshot

`make snapshot DIR=<empty folder> [REV=<commit>] [PACKAGE=1]`, or `make snapshot A=<folder> B=<folder>`

Rebuilds a commit's generated outputs, all but the panels, in a temporary clone and keeps them in a folder: publications, site data and the builds of `factory/pipeline/golden.toml` (the full site, wiring deck, LCOS plan). `make panels CHECK=1` checks the panels. `PACKAGE=1` adds the stage-only host packages; nothing is sent. It holds a heavy slot, about 4 minutes. It is the before-and-after proof of ADR-044's moves.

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

### plan-swap

`make plan-swap PLAN=<file.any> VERSION=5.6N`

Swaps the AnyRail plan the railroad is built from: names it in `plan.json`, reads its track graphs, carries the numbers of the switches that moved, runs `make panels`, and lists the hand edits and the owner's approvals that are left. Run it again after a hand step. It never approves, deploys or touches a host. Steps: [A new plan](../../wiki/pipelines/schematic-panels.md#a-new-plan).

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

Builds every file the site build makes instead of committing (ADR-036) into `www/`, for a plain web server: the generated JSON and the build-times feed. `serve_portal.py` builds its own copy at start.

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
