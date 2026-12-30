# Who works on what and how the repo is doing: orient, inflight, capacity, housekeeping, measures.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: jobs status-preview capacity orient inflight launch-log codex-review api-pace

.PHONY: housekeeping session-watch inbox-wait
housekeeping:  ## Worktree sweep, notes over 30 days old moved to .claude/progress/archive and kept for good, logs, per-session context files and Codex job folders over 30 days old deleted (age_prune.py), worktrees held for 30 days deleted (held_prune.py) and merged local branches deleted (git branch -d) and the owner alarms (main red twice, portal stale, a worktree kept over 24 h); DRY=1 names them only. Cron runs it hourly
	@$(PY) factory/agent/housekeeping.py run $(if $(filter 1 yes true,$(value DRY)),--dry-run)

session-watch:  ## One pass of the session watch (launchd runs it every few minutes; plist: session_watch.py plist; not installed by a target): context alerts at 50% and at each 10 points more (firmer from 70%), a red or unlanded agent PR and a stale desk-state.md into ~/.cache/hart/inbox; DRY=1 prints the alerts and writes nothing; TYPE=1 types a pointer into the tab of a role with no inbox-wait
	@$(PY) factory/agent/session_watch.py run $(if $(filter 1 yes true,$(value DRY)),--dry-run) $(if $(filter 1 yes true,$(value TYPE)),--type-into-tabs)

inbox-wait:  ## Block (a sleep-loop, no tokens) until the inbox of ROLE (desk, superintendent or a session name) holds unread alerts, print them and exit; run it as a background shell and start it again after handling the alert: make inbox-wait ROLE=<role>
	@$(PY) factory/agent/session_inbox.py --role "$$ROLE"

ux-measure:  ## Website UX areas scored by fixed rules (rubric ux-6, factory/agent/ux_rubric_6.toml, written to ux6-*.json: the eight measured areas and Facts sourced, weighted by source tier, and Value to readers from the facts register, factory/agent/ux_facts.py) on the slices' pages of the live site, headless Chrome; Chrome measurements cached by commit and the served pages in ~/.cache/hart/ux-measure, links checked each run (the last line names the file): make ux-measure [COMMIT=HEAD] [BASE=url] [PAGES="/a/ /b/"] [FRESH=1] [JSON=1] [RUBRIC=ux-1] (ux-5: factory/agent/ux_rubric_5.toml, Facts sourced not weighted, written to ux5-*.json; ux-2: factory/agent/ux_rubric_2.toml, written to ux2-*.json; ux-1: the earlier rules of factory/agent/ux_rubric.toml, written to ux-*.json); [LOCAL=1]; without BASE, when the Mac is busy (its heavy slot is taken, or the load is over HART_BUSY_LOAD, default the core count) and a Windows slot is free, a checkout with no uncommitted or untracked files runs it on the Windows box, pushed or not, and the result JSON is written into the Mac's cache under the same name (factory/agent/ux_remote.py); LOCAL=1 or BASE keeps it on the Mac
	@$(PY) factory/agent/ux_remote.py $(if $(filter 1 yes true,$(value LOCAL)),--local) -- --commit $(if $(value COMMIT),$(call sh_arg,COMMIT),HEAD) $(if $(value BASE),--base $(call sh_arg,BASE)) $(if $(value PAGES),--pages $(call sh_args,PAGES)) $(if $(filter 1 yes true,$(value FRESH)),--fresh) $(if $(filter 1 yes true,$(value JSON)),--json) $(if $(value RUBRIC),--rubric $(call sh_arg,RUBRIC))

jobs:  ## Jobs in progress, one record each (factory/repo/job_record.py, ~/.cache/hart/jobs/<id>.json): state, lost or no lander, due, title and PR, then the waiting jobs in their order (make job-add); a bad record is named and skipped
	@$(PY) factory/repo/job_record.py show

orient:  ## Who works on what: worktrees in progress, the Leads line, operating flag, last deploys, open PRs, what waits to be pulled in, launches by pool from the launch log; refreshes the in-flight list the edit guard reads. Owner answers, idle worktrees, the hosts' detail lines and overlap past 3 files are counts here and go to the full report (~/.cache/hart/logs/orient-<folder>.log); VERBOSE=1 prints it all
	@$(PY) factory/repo/orient.py $(verbose_flag)
	@$(PY) factory/agent/inflight.py refresh --quiet || true
	@$(PY) factory/agent/launch_log.py totals --quiet || true

launch-log:  ## The launch log (archive/history/wiki/projects/budget-controls.md, L1; ~/.cache/hart/launch-log.tsv): make launch-log POOL=plan|api|cloud|codex|grok NAME=<agent or job> [CAP=<dollars, required for api>] [BRIEF=<brief id>] records one launch; with no POOL, launches and caps by pool for the last DAYS (7)
	@$(PY) factory/agent/launch_log.py $(if $(value POOL),add --pool $(call sh_arg,POOL) --name $(call sh_arg,NAME) --cap $(call sh_arg,CAP) --brief $(call sh_arg,BRIEF),totals $(if $(value DAYS),--days $(call sh_arg,DAYS)))

codex-review:  ## One Codex review of a PR (factory/agent/codex_review.py), run it in the background, its end is the notice: make codex-review NAME=<job> PR=<n> HEAD=<sha> BRIEF=<file> [LANE=<lane brief>] [OLD=<last reviewed sha> LAST=<last review>] [CHECKED=<file>]; makes ~/.cache/hart/codex-jobs/NAME, logs the launch, runs Codex there (at most 30 minutes) and prints the path of findings.md; OLD with LAST is a second round; refuses from 70% of the Codex week
	@$(PY) factory/agent/codex_review.py --name=$(call sh_arg,NAME) --pr=$(call sh_arg,PR) --head=$(call sh_arg,HEAD) --brief=$(call sh_arg,BRIEF) --lane=$(call sh_arg,LANE) --old=$(call sh_arg,OLD) --last=$(call sh_arg,LAST) --checked=$(call sh_arg,CHECKED)

api-pace:  ## API pace guard (archive/history/wiki/projects/budget-controls.md, L4): the API balance against the target line (to the $15 reserve at RESERVE_UNTIL, then 0 by USE_ALL_BY; both times are in factory/agent/budget_forecast.py); under it hold, over it launch the first job in ~/.cache/hart/api-jobs/queue/ that is not held, has its after PRs merged and make capacity CAN=edit says go for; TICK=1 (the desk's 30-minute brief) logs one pace line in the launch log and acts; it also holds when today's spend plus the job's cap would pass today's budget; BALANCE=<dollars> [AT=<ISO local time>] sets the reading in ~/.config/hart/api-balance.toml; HOLD=<name> and RELEASE=<name> hold or release a queued job; plan pool untouched
	@$(PY) factory/agent/api_pace.py $(if $(filter 1 yes true,$(value TICK)),--tick) $(if $(value BALANCE),--balance $(call sh_arg,BALANCE)) $(if $(value AT),--at $(call sh_arg,AT)) $(if $(value HOLD),--hold $(call sh_arg,HOLD)) $(if $(value RELEASE),--release $(call sh_arg,RELEASE))

inflight:  ## What other open PRs and live worktrees change, with their owners (R6; lane briefs run it before the first edit); OFFLINE=1 prints the last list
	@$(PY) factory/agent/inflight.py show $(if $(value OFFLINE),--offline)

status-preview:  ## The status portal as it will look once branches merge: make status-preview BRANCHES="topic-or-branch-or-PR ..." [OUT=dir]; origin/main with each merged, built to a temp folder (printed); nothing pushed
	@$(if $(strip $(value BRANCHES)),:,echo 'make status-preview: set BRANCHES="a b"' >&2; exit 2)
	@$(PY) factory/status/preview.py $(call sh_args,BRANCHES) $(if $(value OUT),--out $(call sh_arg,OUT))

capacity:  ## One line per pool (Mac, Windows, the Claude plan, API, Codex, Grok, cloud): free, busy, blocked or no reading, why, and the age of the reading (factory/agent/pool_lines.py); the Mac's line has the free agent slots now from cores and load, and heavy-job slots from our own held slot locks weighted by their cores (check.sh, panels, tests 4; golden 1, 2 slots), with the load only an overload guard (CAN=light|edit|heavy exits 1 on hold; HOST=mac with CAN=heavy counts the Mac slot only; WAIT=1 [TIMEOUT=20m] checks every 30 s until go, default 30m); CAN=heavy says which host a job that may run remotely goes to: Windows when the Mac is busy and a Windows slot is free; FOR=edit|review|heavy|measure names the pool that should take that kind of job, why, and the next best (advice only, exits 0, goes without CAN)
	@$(PY) factory/agent/capacity.py $(if $(value FOR),--for $(call sh_arg,FOR) )$(if $(value CAN),--can $(call sh_arg,CAN)) $(if $(filter 1 yes true,$(value WAIT)),--wait $(if $(value TIMEOUT),--timeout $(call sh_arg,TIMEOUT))) $(if $(value HOST),--host $(call sh_arg,HOST))
