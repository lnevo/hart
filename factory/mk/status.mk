# Who works on what and how the repo is doing: orient, inflight, capacity, housekeeping, measures.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: job jobs status-preview capacity orient inflight whois skill-usage launch-log budget-forecast usage api-pace

.PHONY: housekeeping session-watch inbox-wait handoff-send handoff-status
housekeeping:  ## Worktree sweep, progress prune and merged local branches deleted (git branch -d), then the lane-row reconcile (its failure does not change the exit code) and the owner alarms (main red twice, portal stale, a worktree kept over 24 h); DRY=1 names them only. The launchd agent runs it hourly
	@rc=0; $(PY) factory/agent/housekeeping.py run $(if $(filter 1 yes true,$(value DRY)),--dry-run) || rc=$$?; \
	$(PY) factory/agent/reconcile.py $(if $(filter 1 yes true,$(value DRY)),--dry-run) || echo 'make housekeeping: reconcile failed; run make housekeeping again' >&2; exit $$rc

session-watch:  ## One pass of the session watch (launchd runs it every few minutes; plist: session_watch.py plist; not installed by a target): context alerts at 50% and 60%, PR, API job, budget and desk-state alerts into ~/.cache/hart/inbox, one usage line; DRY=1 prints the alerts and writes nothing; TYPE=1 types a pointer into the tab of a role with no inbox-wait; make session-watch USAGE=1 [SINCE=YYYY-MM-DD] prints the usage summary
	@$(PY) factory/agent/session_watch.py $(if $(filter 1 yes true,$(value USAGE)),usage $(if $(value SINCE),--since "$$SINCE"),run $(if $(filter 1 yes true,$(value DRY)),--dry-run) $(if $(filter 1 yes true,$(value TYPE)),--type-into-tabs))

inbox-wait:  ## Block (a sleep-loop, no tokens) until the inbox of ROLE (desk, superintendent or a session name) holds unread alerts, print them and exit; run it as a background shell and start it again after handling the alert: make inbox-wait ROLE=<role>
	@$(PY) factory/agent/session_inbox.py --role "$$ROLE"

handoff-send:  ## File the hand-off text for the successor session (the SessionStart hook gives it to the session of that name and marks it read); then SendMessage to it with notify_when_idle: make handoff-send TO=<session name> FROM=<your name> FILE=<text file>
	@$(PY) factory/agent/handoff.py send --to "$$TO" --from "$$FROM" --file "$$FILE"

handoff-status:  ## Whether the hand-off for session TO is waiting or read, and whether that session is live: make handoff-status TO=<session name>
	@$(PY) factory/agent/handoff.py status --to "$$TO"

skill-usage:  ## How often each repo skill was loaded in the last 30 days, from the session transcripts: make skill-usage [DAYS=90]
	@$(PY) factory/agent/skill_usage.py --days $${DAYS:-30}


ux-measure:  ## Website UX areas scored by fixed rules (rubric ux-5, factory/agent/ux_rubric_5.toml, written to ux5-*.json: the eight measured areas and Facts sourced and Value to readers from the facts register, factory/agent/ux_facts.py) on the slices' pages of the live site, headless Chrome; Chrome measurements cached by commit and the served pages in ~/.cache/hart/ux-measure, links checked each run (the last line names the file): make ux-measure [COMMIT=HEAD] [BASE=url] [PAGES="/a/ /b/"] [FRESH=1] [JSON=1] [RUBRIC=ux-1] (ux-6: factory/agent/ux_rubric_6.toml, Facts sourced weighted by source tier, written to ux6-*.json; ux-2: factory/agent/ux_rubric_2.toml, written to ux2-*.json; ux-1: the earlier rules of factory/agent/ux_rubric.toml, written to ux-*.json); [LOCAL=1]; without BASE, when the Mac is busy (its heavy slot is taken, or the load is over HART_BUSY_LOAD, default the core count) and a Windows slot is free, a checkout with no uncommitted or untracked files runs it on the Windows box, pushed or not, and the result JSON is written into the Mac's cache under the same name (factory/agent/ux_remote.py); LOCAL=1 or BASE keeps it on the Mac
	@$(PY) factory/agent/ux_remote.py $(if $(filter 1 yes true,$(value LOCAL)),--local) -- --commit $(if $(value COMMIT),$(call sh_arg,COMMIT),HEAD) $(if $(value BASE),--base $(call sh_arg,BASE)) $(if $(value PAGES),--pages $(call sh_args,PAGES)) $(if $(filter 1 yes true,$(value FRESH)),--fresh) $(if $(filter 1 yes true,$(value JSON)),--json) $(if $(value RUBRIC),--rubric $(call sh_arg,RUBRIC))

job:  ## The job list (~/.cache/hart/jobs.tsv, factory/jobs.py): add a row with make job TITLE="..." [DEPT=...] [OWNER=...] [ETA=...] (prints the id), change one with make job ID=J-12 [STATE=queued|building|review|owner|done|dropped] [ETA=...] [OWNER=...] [PR=...] [DEPT=...]
	@$(PY) factory/jobs.py $(if $(value ID),set $(call sh_arg,ID) $(if $(value STATE),--state $(call sh_arg,STATE)) $(if $(value PR),--pr $(call sh_arg,PR)),add $(call sh_arg,TITLE)) $(if $(value DEPT),--dept $(call sh_arg,DEPT)) $(if $(value OWNER),--owner $(call sh_arg,OWNER)) $(if $(value ETA),--eta $(call sh_arg,ETA))

jobs:  ## Jobs in progress by department, done and dropped as a count (the job list, factory/jobs.py)
	@$(PY) factory/jobs.py list

orient:  ## Who works on what: claims, worktrees in progress, lanes from the PR bodies with lead and ETA warnings, the Leads line, operating flag, last deploys, open PRs, what waits to be pulled in, launches by pool from the launch log; refreshes the in-flight list the edit guard reads. The hosts' detail lines and overlap past 5 files go to the full report (~/.cache/hart/logs/orient-<folder>.log); VERBOSE=1 prints it all
	@$(PY) factory/repo/orient.py $(verbose_flag)
	@$(PY) factory/agent/inflight.py refresh --quiet || true
	@$(PY) factory/agent/launch_log.py totals --quiet || true
	@$(PY) factory/agent/budget_forecast.py --quiet || true

launch-log:  ## The launch log (wiki/projects/budget-controls.md, L1; ~/.cache/hart/launch-log.tsv): make launch-log POOL=plan|api|cloud|codex|grok NAME=<agent or job> [CAP=<dollars, required for api>] [BRIEF=<brief id>] records one launch; with no POOL, launches and caps by pool for the last DAYS (7)
	@$(PY) factory/agent/launch_log.py $(if $(value POOL),add --pool $(call sh_arg,POOL) --name $(call sh_arg,NAME) --cap $(call sh_arg,CAP) --brief $(call sh_arg,BRIEF),totals $(if $(value DAYS),--days $(call sh_arg,DAYS)))

budget-forecast:  ## API spend rate against the $25 a day ceiling, the projected end balance and the day it runs out, plan-pool launches and caps (wiki/projects/budget-controls.md, L5); reads the launch log and the balance in ~/.config/hart/api-balance.toml; BALANCE=<dollars> AT=<ISO local time> try another reading without saving it
	@$(PY) factory/agent/budget_forecast.py $(if $(value BALANCE),--balance $(call sh_arg,BALANCE)) $(if $(value AT),--at $(call sh_arg,AT))

api-pace:  ## API pace guard (wiki/projects/budget-controls.md, L4): the API balance against the target line (to the $15 reserve at Thu 12:00, then 0 by 19:00); under it hold, over it launch the first job in ~/.cache/hart/api-jobs/queue/ that is not held, has its after PRs merged and make capacity CAN=edit says go for; TICK=1 (the desk's 30-minute brief) logs one pace line in the launch log and acts; it also holds when today's spend plus the job's cap would pass today's budget; BALANCE=<dollars> [AT=<ISO local time>] sets the reading in ~/.config/hart/api-balance.toml; HOLD=<name> and RELEASE=<name> hold or release a queued job; plan pool untouched
	@$(PY) factory/agent/api_pace.py $(if $(filter 1 yes true,$(value TICK)),--tick) $(if $(value BALANCE),--balance $(call sh_arg,BALANCE)) $(if $(value AT),--at $(call sh_arg,AT)) $(if $(value HOLD),--hold $(call sh_arg,HOLD)) $(if $(value RELEASE),--release $(call sh_arg,RELEASE))

usage:  ## The plan's 5-hour and weekly use as the last statusline refresh saw it, with the 12%-a-day pace line (wiki/projects/budget-controls.md, L3; ~/.cache/hart/statusline/plan-usage.json, private); says stale when older than 30 minutes or no session has reported; then the API line: today's spend of today's budget and what is left (L4)
	@$(PY) factory/agent/plan_usage.py
	@$(PY) factory/agent/api_pace.py --usage

inflight:  ## What other open PRs and live worktrees change, with their owners (R54; lane briefs run it before the first edit); OFFLINE=1 prints the last list
	@$(PY) factory/agent/inflight.py show $(if $(value OFFLINE),--offline)

whois:  ## Who owns or reads a path: claims, worktrees and open PRs on it, the pipeline steps that read or write it, its AGENTS.md and agent, where a new check on it goes: make whois FILE=<path> [OFFLINE=1]
	@$(if $(value FILE),:,echo 'make whois: set FILE=<path>' >&2; exit 2)
	@$(PY) factory/repo/whois.py $(call sh_arg,FILE) $(if $(value OFFLINE),--offline)

rules: ; @$(PY) factory/agent/rules.py  ## The active rulings that apply (wiki/rulings.toml): make rules [FILE="<path> ..."] [DOMAIN=<id or name, e.g. layout, site>] [ALL=1 (dormant rows as ids)]; with neither, the global and session rows
trim-score:  ## The repo-trim definition of done (wiki/projects/repo-trim.md): each criterion's value today and its target, from the repo and ~/.cache/hart/trim/t0/
	@$(PY) factory/audit/trim_score.py

status-preview:  ## The status portal as it will look once branches merge: make status-preview BRANCHES="topic-or-branch-or-PR ..." [OUT=dir]; origin/main with each merged, built to a temp folder (printed); nothing pushed
	@$(if $(strip $(value BRANCHES)),:,echo 'make status-preview: set BRANCHES="a b"' >&2; exit 2)
	@$(PY) factory/status/preview.py $(call sh_args,BRANCHES) $(if $(value OUT),--out $(call sh_arg,OUT))

capacity:  ## Free agent slots now from cores and load, and heavy-job slots from our own held slot locks weighted by their cores (check.sh, panels, tests 4; golden 1, 2 slots), with the load only an overload guard (CAN=light|edit|heavy exits 1 on hold; HOST=mac with CAN=heavy counts the Mac slot only; WAIT=1 [TIMEOUT=20m] checks every 30 s until go, default 30m); CAN=heavy says which host a job that may run remotely goes to: Windows when the Mac is busy and a Windows slot is free
	@$(PY) factory/agent/capacity.py $(if $(value CAN),--can $(call sh_arg,CAN)) $(if $(filter 1 yes true,$(value WAIT)),--wait $(if $(value TIMEOUT),--timeout $(call sh_arg,TIMEOUT))) $(if $(value HOST),--host $(call sh_arg,HOST))
