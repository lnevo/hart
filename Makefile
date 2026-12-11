# The commands agents and people use most. Each target runs the real script, so
# these stay short. `make` lists them.
.DEFAULT_GOAL := help
# The repo's Python (tools/AGENTS.md): HART_VENV, the venv make venv builds at the version in .python-version, else
# python<version> on PATH. PY=<python> on the command line or in the environment overrides it (CI gives python3).
# why: $(file) runs no shell; GNU make 4.4+ hands $(shell) every exported variable, command-line ones such as MSG
# included, so a $(shell) here would expand a caller's MSG=$(shell ...). make 3.81 (macOS) has no $(file) and exports
# nothing to $(shell), so it falls back to cat.
PY_VERSION := $(strip $(file <.python-version))
ifeq ($(PY_VERSION),)
PY_VERSION := $(shell cat .python-version 2>/dev/null)
endif
HART_VENV ?= $(HOME)/.cache/hart/venv-$(PY_VERSION)
PY ?= $(if $(wildcard $(HART_VENV)/bin/python),$(HART_VENV)/bin/python,python$(PY_VERSION))
export PY
# py_guard: the first step of make ready, make land and make check (factory/agent/repo_python.py check).
py_guard = command -v '$(PY)' >/dev/null 2>&1 || { echo 'repo python is $(PY), not found, want $(PY_VERSION): run make venv' >&2; exit 1; }; '$(PY)' factory/agent/repo_python.py check
.PHONY: help venv status-preview capacity mqtt-clean mqtt-watch wt note takeover close-project lanes ask answer wt-sweep wt-rm orient inflight whois skill-usage check static pr-kind ready sync-main remote portal-check panels desks panelpro-test timings docs-index map site-data publications waybills submodules tables-pull tables-pull-pi ops-pull roster-pull sts-pull sts-snapshot sts-compare sts-review drift shot deploy-layout deploy-all deploy-status backup-status data-backups redeploy deploy-site speedmatch claim unclaim

help:  ## List the commands
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 16

venv:  ## Build or update the repo's Python: HART_VENV (default ~/.cache/hart/venv-<version>) at the version in .python-version, with requirements.txt and the ruff and mypy pins; make ready, land and check refuse a Python that does not match
	@command -v 'python$(PY_VERSION)' >/dev/null 2>&1 || { echo 'make venv: python$(PY_VERSION) (the version in .python-version) is not on PATH: install it' >&2; exit 1; }
	@'python$(PY_VERSION)' factory/agent/repo_python.py venv --venv '$(HART_VENV)'

wt:  ## Start a task in its own worktree: make wt TOPIC=short-topic [PROJECT=<wiki/projects slug> LANE=<id> WHAT="<one line>"] [PATHS="a b"]; refuses inside a subagent's own worktree, a PROJECT with no page and a LANE with no Lanes table row and no WHAT=; PATHS= first prints the live work on those paths and who owns it
	@$(if $(PATHS),$(PY) factory/agent/inflight.py paths "$$PATHS";)
	@$(PY) factory/agent/wt_place.py && $(if $(PROJECT),$(PY) factory/agent/lanes.py known "$$PROJECT" &&) $(if $(and $(PROJECT),$(LANE)),$(PY) factory/agent/lane_row.py "$$PROJECT" "$$LANE" --what="$$WHAT" &&) $(PY) factory/agent/worktrees.py new $(TOPIC) --agent $(or $(AGENT),claude) $(if $(PROJECT),--project $(PROJECT)) $(if $(LANE),--lane $(LANE)) $(if $(WHAT),--what="$$WHAT")
	@$(if $(PROJECT),$(PY) factory/audit/check_goal_lines.py --form $(PROJECT))

note:  ## Put an ETA, blocker or ruling on the status portal: make note TEXT="..." [PROJECT=<page> LANE=<id> ETA=HH:MM|+Nm BLOCKED="waits on ..." WHAT="<the lane's one line>"]
	@$(PY) factory/agent/lanes.py note "$$TEXT" --project "$$PROJECT" --lane "$$LANE" --eta "$$ETA" --blocker "$$BLOCKED" --what="$$WHAT"  # values reach the shell through the environment, never re-parsed

takeover:  ## Become a project's lead: make takeover PROJECT=<slug> [NAME=<session>]; sets the page's Lead line (replacing an old Coordinator line); in a worktree it edits the page directly; from the main checkout a background job ships it in its own PR and lands it (log path printed), logs it for the portal, prints the page's Next list and the lane PRs still open
	@$(PY) factory/agent/lanes.py takeover "$$PROJECT" $${NAME:+--name "$$NAME"}

close-project:  ## Close a finished project, in a worktree: make close-project PROJECT=<slug>; needs the page's ## Retro (What worked; What to fix, each naming a lane, a PR or none) and prints the agent outcomes and a template without one; sets the page's Status to done, removes its Lead or Coordinator line and its link on wiki/home.md's Active projects line (ships with the worktree's PR) and ends its ETAs on the portal and in orient
	@$(PY) factory/agent/project_close.py "$$PROJECT"

lanes:  ## Post one ETA for several lanes: make lanes PROJECT=<slug> LANES="P-L1 P-L2" ETA=HH:MM|+Nm
	@$(PY) factory/agent/lanes.py eta "$$PROJECT" --lanes "$$LANES" --eta "$$ETA"

lane-end:  ## End a lane that has no PR (a measure, a decision, a host job), so its ETA leaves orient and the portal: make lane-end PROJECT=<slug> LANE=<id> [NOTE="..."]; PROJECT=unowned takes LANE=U-<worktree folder>
	@python3 factory/agent/lane_end.py "$$PROJECT" "$$LANE" --note="$$NOTE"

ask:  ## Ask the owner a decision (the session the owner talks to asks it; the portal lists it): make ask PROJECT=<slug or unowned> Q="..." OPTIONS="recommended|other" [LANE=<id> SESSION=hart-xx]
	@$(PY) factory/agent/decisions.py ask --project "$$PROJECT" --question "$$Q" --options "$$OPTIONS" --lane "$$LANE" --session "$$SESSION"

answer:  ## Record the owner's pick from a pasted answer block: make answer ID=<id> PICK=<letter> [NOTE="..."]; no ID: list the recent answers (PICK or NOTE without ID is refused)
	@$(PY) factory/agent/decisions.py answer --id "$$ID" --pick "$$PICK" --note "$$NOTE"

wt-sweep:  ## Remove agent worktrees whose PR is merged
	$(PY) factory/agent/worktrees.py sweep

wt-rm:  ## Remove one worktree as the sweep would: make wt-rm WT=<path or folder under .claude/worktrees> [FORCE_LOCK=1]; refuses the main checkout, the current one, changes, a stopped rebase, a process in it, a live session's lock (FORCE_LOCK=1 lifts it) and a submodule with unpushed work or a stash; deletes the branch only when nothing is lost
	@$(PY) factory/agent/worktrees.py remove "$$WT" $(if $(filter 1 yes true,$(FORCE_LOCK)),--force-lock)

.PHONY: housekeeping housekeeping-install housekeeping-uninstall reconcile
housekeeping:  ## Worktree sweep, progress prune and merged local branches deleted (git branch -d), then make reconcile (its failure does not change the exit code); DRY=1 names them only. The launchd agent runs it hourly
	@rc=0; $(PY) factory/agent/housekeeping.py run $(if $(filter 1 yes true,$(DRY)),--dry-run) || rc=$$?; \
	$(PY) factory/agent/reconcile.py $(if $(filter 1 yes true,$(DRY)),--dry-run) || echo 'make housekeeping: reconcile failed; run make reconcile' >&2; exit $$rc

reconcile:  ## Close lane rows, passed ETAs and the unowned project from ground truth (PRs, worktrees, live sessions) with lane-end, ETA-clear and project events; DRY=1 prints what it would write and the stale_rows and passed_etas counts. Closes nothing when GitHub cannot be read
	@$(PY) factory/agent/reconcile.py $(if $(filter 1 yes true,$(DRY)),--dry-run)

.PHONY: dependabot-batch
dependabot-batch:  ## The weekly Dependabot batch lane: lists each open Dependabot PR, make land for the green ones, the rest to report; LOG=1 logs it on the status portal
	@$(PY) factory/agent/dependabot_batch.py $(if $(filter 1 yes true,$(LOG)),--log)

.PHONY: notify
notify:  ## Raise the owner alarms (main red twice, portal stale, a worktree kept over 24 h); the session the owner talks to shows each once; DRY=1 names them only. make housekeeping runs it hourly
	@$(PY) factory/agent/owner_notify.py check $(if $(filter 1 yes true,$(DRY)),--dry-run)

housekeeping-install:  ## Install the per-user launchd agent that runs make housekeeping in the main checkout every hour (log in ~/.cache/hart/housekeeping/)
	@$(PY) factory/agent/housekeeping.py install

housekeeping-uninstall:  ## Unload and remove the hourly housekeeping launchd agent
	@$(PY) factory/agent/housekeeping.py uninstall

.PHONY: land
land:  ## The lead arms GitHub's auto-merge on one PR and returns (0 = started; make land-wait for the result): make land PR=N [WATCH=1] [SQUASH=1] [ETA=HH:MM|+Nm (posted for the PR's lane; needed when its ETA passed)] [VERBOSE=1 (every sweep line in the land log; else they go to ~/.cache/hart/land/N.sweep.log)]; never deploys
	@$(py_guard)
	@test -n "$(PR)" || { echo 'make land: set PR=N' >&2; exit 2; }
	@$(PY) factory/agent/land.py $(PR) $(if $(filter 1 yes true,$(WATCH)),--watch) $(if $(filter 1 yes true,$(SQUASH)),--squash) $(if $(ETA),--eta $(call ready_arg,ETA)) $(verbose_flag)

.PHONY: triage
triage:  ## Verify /code-review findings (lane or lead): make triage PR=N FINDINGS=<json> [OUT=dir]; one headless finding-verifier each, fix-brief.md in ~/.cache/hart/triage/<N>/
	@test -n '$(subst ','"'"',$(value PR))' -a -n '$(subst ','"'"',$(value FINDINGS))' || { echo 'make triage: set PR=N FINDINGS=<file>' >&2; exit 2; }
	@$(PY) factory/agent/triage.py '$(subst ','"'"',$(value PR))' --findings '$(subst ','"'"',$(value FINDINGS))' $(if $(value OUT),--out '$(subst ','"'"',$(value OUT))')

.PHONY: land-wait
land-wait:  ## Wait for make land PR=N's job to end; exits with its code (0 merged and main green, 1 refused, 4 main red, 5 unwatched). On 0 it sweeps the landed worktree unless this shell is inside it, then starts make reconcile in the background (log in ~/.cache/hart/housekeeping/reconcile-land-N.log; it never changes the exit code). The sweep's waiting and kept lines of other worktrees go to ~/.cache/hart/logs/landed-sweep-N.log; VERBOSE=1 prints them
	@test -n "$(PR)" || { echo 'make land-wait: set PR=N' >&2; exit 2; }
	@$(PY) factory/agent/land.py $(PR) --wait && { $(PY) factory/agent/housekeeping.py landed $(PR) $(verbose_flag); rc=$$?; \
	$(PY) factory/agent/reconcile.py --detach "$$HOME/.cache/hart/housekeeping/reconcile-land-$(PR).log" || echo 'make land-wait: reconcile not started; run make reconcile' >&2; exit $$rc; }

skill-usage:  ## How often each repo skill was loaded in the last 30 days, from the session transcripts: make skill-usage [DAYS=90]
	@$(PY) factory/agent/skill_usage.py --days $${DAYS:-30}

skill-evals:  ## By hand only, costs model calls: ask Claude which skill or agent each sample prompt in factory/audit/skill_triggers.toml picks: make skill-evals [ONLY="skill:deploy agent:tool-fixer"] [MODEL=sonnet] [DRY=1 (print the calls)]
	@$(PY) factory/audit/check_skill_triggers.py --live $(if $(ONLY),--only $(ONLY)) $(if $(MODEL),--model $(MODEL)) $(if $(DRY),--dry-run)

report-cards:  ## The report cards measured from code with proposed scores (factory/agent/report_cards_rubric.toml), written to ~/.cache/hart/report-cards/proposed-<commit>.json (the run's last line names it) for the rescore workflow; never writes scores.json: make report-cards [COMMIT=origin/main] [CALIBRATE=1]
	@$(PY) factory/agent/report_cards.py $(if $(CALIBRATE),calibrate,--commit $(if $(COMMIT),$(COMMIT),HEAD))

ux-measure:  ## Website UX areas scored by fixed rules (rubric ux-2, factory/agent/ux_rubric_2.toml, written to ux2-*.json) on the slices' pages of the live site, headless Chrome; Chrome measurements cached by commit and the served pages in ~/.cache/hart/ux-measure, links checked each run (the last line names the file): make ux-measure [COMMIT=HEAD] [BASE=url] [PAGES="/a/ /b/"] [FRESH=1] [JSON=1] [RUBRIC=ux-1] (ux-1: the earlier rules of factory/agent/ux_rubric.toml, written to ux-*.json); [LOCAL=1]; without BASE, when the Mac is busy (load over HART_BUSY_LOAD, default 3/8 of the cores) and a Windows slot is free, a checkout with no uncommitted or untracked files runs it on the Windows box, pushed or not, and the result JSON is written into the Mac's cache under the same name (factory/agent/ux_remote.py); LOCAL=1 or BASE keeps it on the Mac
	@$(PY) factory/agent/ux_remote.py $(if $(filter 1 yes true,$(LOCAL)),--local) -- --commit '$(or $(COMMIT),HEAD)' $(if $(BASE),--base '$(BASE)') $(if $(PAGES),--pages $(PAGES)) $(if $(filter 1 yes true,$(FRESH)),--fresh) $(if $(filter 1 yes true,$(JSON)),--json) $(if $(RUBRIC),--rubric '$(RUBRIC)')

orient:  ## Who works on what: claims, worktrees in progress, lanes from the PR bodies with lead and ETA warnings, the Leads line, operating flag, last deploys, open PRs, what waits to be pulled in; refreshes the in-flight list the edit guard reads. The hosts' detail lines and overlap past 5 files go to the full report (~/.cache/hart/logs/orient-<folder>.log); VERBOSE=1 prints it all
	@$(PY) factory/repo/orient.py $(verbose_flag)
	@$(PY) factory/agent/inflight.py refresh --quiet || true

inflight:  ## What other open PRs and live worktrees change, with their owners (R54; lane briefs run it before the first edit); OFFLINE=1 prints the last list
	@$(PY) factory/agent/inflight.py show $(if $(OFFLINE),--offline)

claim:  ## Claim a file every lane shares (factory/pipeline/checks.toml, factory/check.sh, factory/ci/unit_decls.py) for this session: make claim FILE=<path> [PID=<session pid>]; a live claim by another session stops it and names the holder
	@$(PY) factory/agent/holds.py claim "$$FILE" $(if $(PID),--pid $(PID))

unclaim:  ## Give a shared-file claim back: make unclaim FILE=<path> [PID=<session pid>]; a dead session's claim goes too
	@$(PY) factory/agent/holds.py unclaim "$$FILE" $(if $(PID),--pid $(PID))

# whois_quote: $(1) single-quoted for the shell, each ' written as '"'"'.
whois_quote = '$(subst ','"'"',$(1))'
whois:  ## Who owns or reads a path: claims, worktrees and open PRs on it, the pipeline steps that read or write it, its AGENTS.md and agent, where a new check on it goes: make whois FILE=<path> [OFFLINE=1]
	@$(if $(value FILE),:,echo 'make whois: set FILE=<path>' >&2; exit 2)
	@$(PY) factory/repo/whois.py $(call whois_quote,$(value FILE)) $(if $(OFFLINE),--offline)

rules: ; @python3 factory/agent/rules.py  ## The active rulings that apply (wiki/rulings.toml): make rules [FILE="<path> ..."] [DOMAIN=<id or name, e.g. layout, site>] [ALL=1 (dormant rows as ids)]; with neither, the global and session rows
trim-score:  ## The repo-trim definition of done (wiki/projects/repo-trim.md): each criterion's value today and its target, from the repo and ~/.cache/hart/trim/t0/
	@$(PY) factory/audit/trim_score.py

check:  ## Run every repo check
	@$(py_guard)
	./factory/check.sh

static:  ## Quick local checks before a push or make remote: check.sh's static group, less the panels-* jobs (about 20 s warm); TESTS=changed adds the unit tests that import or name a changed file
	CHECK_ONLY="^($$($(PY) factory/pipeline/manifest.py jobs check --group static | awk '{print $$1}' | grep -v '^panels-' | paste -sd'|' -))$$" ./factory/check.sh
	$(if $(filter changed,$(TESTS)),$(PY) factory/ci/changed_tests.py)

.PHONY: test
test:  ## Unit test folders or files in a heavy slot: make test TESTS="tools/hosts/tests factory/audit/tests/test_x.py" [LOCAL=1]; when the Mac is busy (load over HART_BUSY_LOAD, default 3/8 of the cores) and a Windows slot is free, a checkout with no uncommitted or untracked files runs them on the Windows box, pushed or not (make remote's path), else they run on the Mac; LOCAL=1 keeps them on the Mac
	@test -n "$(TESTS)" || { echo 'make test: set TESTS="<tests folder or file> ..."' >&2; exit 2; }
	@$(PY) factory/agent/run_tests.py $(if $(filter 1 yes true,$(LOCAL)),--local) $(TESTS)

pr-kind:  ## Does this branch need make remote? Prints docs, light (make static and the light checks, no make remote) or full, with the reason
	@$(PY) factory/ci/changed_kind.py --git

# $(value V): make does not expand $(shell ...) or other references inside the values; the guard refuses them too.
ready:  ## Ship a lane's work from its worktree: make ready TITLE="..." BODY_FILE=path [FILES="a b" (default: every changed file)] [MSG="..." | MSG_FILE=path (default: TITLE)] [BRANCH=agent/claude/<topic> | TOPIC=<topic> (default: the worktree folder)] [REMOTE=1] [REPLACE_BODY=1] [NEW_PR=1 TOPIC=<topic> (another PR from this worktree, stacked on its open one)] [PR=N (push to open PR N's branch, after make sync-main PR=N)] [ETA=HH:MM|+Nm (posted for the PR's lane; needed when its ETA passed)]; commit, checks, push, make remote when a check reads private files (else a draft PR GitHub's check gates), PR; with the PR open, BODY or BODY_FILE goes under an Update heading in its description (REPLACE_BODY=1: replaces it); BG=1 runs it in the background (make ready-wait for the result); prints the result lines and the full log's path (~/.cache/hart/logs/ready-<worktree>.log), VERBOSE=1 every step (never merges)
	@$(py_guard)
	@$(if $(filter 1 yes true,$(BG)),$(PY) factory/agent/bgjob.py start ready,$(PY) factory/agent/ready.py) --escaped --files $(call ready_arg,FILES) --msg $(call ready_arg,MSG) \
	  --msg-file $(call ready_arg,MSG_FILE) --title $(call ready_arg,TITLE) \
	  --body $(call ready_arg,BODY) --body-file $(call ready_arg,BODY_FILE) \
	  --branch $(call ready_arg,BRANCH) --topic $(call ready_arg,TOPIC) $(if $(filter 1 yes true,$(REMOTE)),--remote) \
	  $(if $(filter 1 yes true,$(REPLACE_BODY)),--replace-body) $(if $(filter 1 yes true,$(NEW_PR)),--new-pr) \
	  $(if $(PR),--pr $(call ready_arg,PR)) $(if $(ETA),--eta $(call ready_arg,ETA)) $(verbose_flag)

# verbose_flag: --verbose when VERBOSE=1 (the detail lines of make ready, make land, make land-wait, make orient).
verbose_flag = $(if $(filter 1 yes true,$(VERBOSE)),--verbose)

# ready_arg: one ready.py argument from the variable named $(1), single-quoted. A newline would end the recipe line,
# so each backslash becomes \\ and each newline \n; ready.py --escaped reads them back.
define ready_nl


endef
ready_arg = '$(subst ','"'"',$(subst $(ready_nl),\n,$(subst \,\\,$(value $(1)))))'

.PHONY: ready-wait
ready-wait:  ## Wait for this worktree's make ready BG=1 job; prints its log's end (PR, head, gate) and exits with its code
	@$(PY) factory/agent/bgjob.py wait ready

sync-main:  ## Merge origin/main into this agent worktree's branch (never main): make sync-main [PR=N] [CONTINUE=1 [KEEP="path ..."] | ABORT=1]; PR=N merges open PR N's branch instead, so a fix agent in its own worktree continues that PR (refused when the branch holds another PR's commits; the folder then ships only to PR N, by make ready PR=N, until N is on main); a clean merge commits, a conflict stays for you to edit, then CONTINUE=1 stages those files by name and commits; KEEP names a conflicted file without markers that is right as the merge left it (never pushes; make ready does)
	@$(PY) factory/agent/sync_main.py $(if $(filter 1 yes true,$(CONTINUE)),--continue) $(if $(filter 1 yes true,$(ABORT)),--abort) $(foreach k,$(KEEP),--keep '$(subst ','\'',$(k))') $(if $(PR),--pr $(call ready_arg,PR))

status-preview:  ## The status portal as it will look once branches merge: make status-preview BRANCHES="topic-or-branch-or-PR ..." [OUT=dir]; origin/main with each merged, built to a temp folder (printed); nothing pushed
	@test -n "$(BRANCHES)" || { echo 'make status-preview: set BRANCHES="a b"' >&2; exit 2; }
	@$(PY) factory/status/preview.py $(foreach b,$(BRANCHES),'$(subst ','\'',$(b))') $(if $(OUT),--out '$(subst ','\'',$(OUT))')

capacity:  ## Free agent and heavy-job slots now, from cores and load (CAN=light|edit|heavy exits 1 on hold; WAIT=1 [TIMEOUT=20m] checks every 30 s until go, default 30m); CAN=heavy says which host a job that may run remotely goes to: Windows when the Mac is busy and a Windows slot is free
	@$(PY) factory/agent/capacity.py $(if $(CAN),--can $(CAN)) $(if $(filter 1 yes true,$(WAIT)),--wait $(if $(TIMEOUT),--timeout '$(subst ','\'',$(TIMEOUT))'))

remote:  ## Run a command on the Windows box's WSL (this commit; one origin lacks goes as a git bundle and is refused while files here are uncommitted or untracked): make remote CMD="./factory/check.sh"
	@test -n "$(CMD)" || { echo 'make remote: set CMD="..."' >&2; exit 2; }
	@rc=0; ./tools/hosts/win_run.sh -- bash -c '$(subst ','"'"',$(CMD))' || rc=$$?; \
	  $(PY) factory/agent/events.py remote "make remote exit $$rc" "branch=$$(git branch --show-current)" "exit=$$rc" || true; exit $$rc

portal-check:  ## Build the website and test its links
	$(PY) www/scripts/check_portal_build.py

panels:  ## Rebuild every panel drawn from the schematic, in order (CHECK=1 only checks, on Windows when the Mac is busy, as make test); holds a heavy slot; BG=1 runs it in the background (make panels-wait for the result)
	$(PY) factory/agent/bgjob.py $(if $(filter 1 yes true,$(BG)),start,run) panels $(if $(filter 1 yes true,$(CHECK)),--check) $(if $(filter 1 yes true,$(FULL)),--full)

.PHONY: panels-wait
panels-wait:  ## Wait for this checkout's make panels BG=1 job; prints its log's end and exits with its code
	@$(PY) factory/agent/bgjob.py wait panels

timings:  ## Summarize the local step-timings log (make panels, check.sh) into docs/pipeline-map/timings.json
	$(PY) factory/pipeline/timings.py summarize

wiring-freeze:  ## Freeze a main or upper control point's wiring into wiring.csv once it is wired: make wiring-freeze CP="CP 107"
	$(PY) jmri/build/schematic/freeze_wiring.py --cp "$(CP)"
	$(PY) jmri/build/schematic/build_device_map.py --check

desks:  ## Rebuild the CATS desks (generated from the schematic)
	$(PY) jmri/build/schematic/build_cats_panel.py

panelpro-test:  ## Load tables.xml in real PanelPro on this Mac; holds a heavy slot
	$(PY) factory/agent/capacity.py heavy -- ./jmri/layouts/hart/scripts/run_panelpro_smoke_test.sh

.PHONY: snapshot snapshot-compare
snapshot:  ## Every generated output of a commit, rebuilt in a temporary clone, into a folder: make snapshot DIR=<empty folder> [REV=<commit>] [PACKAGE=1] (PACKAGE=1 adds the stage-only host packages; nothing is sent); holds a heavy slot, about 4 minutes; the before-and-after proof of ADR-044's moves
	@test -n "$(DIR)" || { echo "make snapshot needs DIR=<empty folder>"; exit 2; }
	$(PY) factory/agent/capacity.py heavy -- $(PY) factory/pipeline/snapshot_outputs.py snapshot "$(DIR)" $(if $(REV),--rev "$(REV)") $(if $(PACKAGE),--package)

snapshot-compare:  ## Compare two snapshots: make snapshot-compare A=<folder> B=<folder>; exit 0 only when every file, step and deletion matches (Office files by their zip contents)
	@test -n "$(A)" -a -n "$(B)" || { echo "make snapshot-compare needs A=<folder> B=<folder>"; exit 2; }
	$(PY) factory/pipeline/snapshot_outputs.py compare "$(A)" "$(B)"

.PHONY: twin twin-smoke
twin:  ## The signal twin's full scenario run, by hand only (about 10 minutes, a twin PanelPro window on the Mac; never in CI or make ready); refuses while operating or while any JMRI or CATS runs; exits 1 when a case fails; report in .cache/hart/twin/<date-time>/ (wiki/pipelines/signal-twin.md)
	@dir="$$(bash -c 'source tools/hosts/profile_tables_guard.sh && hart_cache_dir "$$PWD" twin')/$$(date +%Y-%m-%d-%H%M%S)"; \
	  echo "signal twin: run folder $$dir (about 10 minutes; leave the twin's PanelPro window open while it runs)"; \
	  $(PY) tools/signal_twin/scenarios.py --scratch "$$dir" --jmri gui; code=$$?; \
	  echo "signal twin: JMRI log $$dir/jmri.log (scenarios.py names the report when it wrote one)"; exit $$code

twin-smoke:  ## The signal twin's smoke run, by hand before handing over a twin-touching PR (about 3 minutes): every clear and conflict case, one occupied case per occupancy sensor; same refusals and exit as make twin
	@dir="$$(bash -c 'source tools/hosts/profile_tables_guard.sh && hart_cache_dir "$$PWD" twin')/$$(date +%Y-%m-%d-%H%M%S)-smoke"; \
	  echo "signal twin smoke: run folder $$dir (about 3 minutes; leave the twin's PanelPro window open while it runs)"; \
	  $(PY) tools/signal_twin/scenarios.py --scratch "$$dir" --jmri gui --smoke; code=$$?; \
	  echo "signal twin smoke: JMRI log $$dir/jmri.log (scenarios.py names the report when it wrote one)"; exit $$code

.PHONY: sml-snapshot
sml-snapshot:  ## Store a twin run's resolved SML in jmri/layouts/hart/data/schematic/sml_resolved.json, the LCOS mast sheets' source: make sml-snapshot RUN=.cache/hart/twin/<date-time>
	@test -n "$(RUN)" || { echo 'make sml-snapshot: set RUN=<twin run folder>' >&2; exit 2; }
	@$(PY) docs/wiring/scripts/sml_snapshot.py extract "$(RUN)"

docs-index:  ## Rebuild docs/INDEX.md
	$(PY) factory/repo/build_docs_index.py

map:  ## Build the pipeline map pages to view locally (not committed, ADR-036): docs/pipeline-map/index.html and www/library/pipeline-map.html
	$(PY) factory/repo/build_pipeline_map.py

site-data:  ## Build every file the site build makes instead of committing (ADR-036) into www/ for the local preview: the map page and the generated JSON (serve_portal.py does this at start)
	$(PY) www/scripts/site_views.py

tables-pull:  ## Keep a Mac PanelPro Store in media/pulled-stores in the main checkout for jmri/build/schematic/split_store.py (tables.xml is generated)
	./jmri/scripts/pull_tables.sh

tables-pull-pi:  ## Keep a Pi PanelPro Store in media/pulled-stores in the main checkout for jmri/build/schematic/split_store.py (tables.xml is generated)
	./jmri/scripts/pull_tables_pi.sh

ops-pull:  ## Bring Pi Operations Pro session state into the repo
	./ops/hart-ops/bin/pull_ops.sh

roster-pull:  ## Bring the Pi's DecoderPro roster into the repo master (jmri/layouts/hart/roster)
	./ops/hart-ops/bin/pull_roster.sh

sts-pull:  ## Copy the live STS backups and a database dump off the Pi
	./tools/hosts/pi_sts_pull_backups.sh

sts-snapshot:  ## Read the live STS (GET only) into ops/hart-ops/data/sts_snapshot/ (STS_API_URL overrides the Pi; HART_STS_HELPERS names sts-helpers)
	STS_API_URL="$${STS_API_URL:-http://RPi-JMRI.local:8980/sts/api/v1}" $(PY) ops/hart-ops/sts/sts_snapshot.py pull

sts-compare:  ## After a session: the STS snapshot against the masters sts_locations.csv, sts_shipments.csv, sts_stations.csv and sts_jobs.csv
	$(PY) ops/hart-ops/sts/sts_snapshot.py compare

sts-review:  ## After a session: a fresh snapshot of the live STS (GET only), then what the push tool would change (ops/hart-ops/sts/sts_push.py)
	STS_API_URL="$${STS_API_URL:-http://RPi-JMRI.local:8980/sts/api/v1}" $(PY) ops/hart-ops/sts/sts_push.py review

drift:  ## The masters (locos, cars, trains, industries, spots, STS masters) against their copies in the repo, read only; LIVE=1 against copies fetched read only from the Pi and the STS now (STS_API_URL overrides the Pi; refused while operating) (JSON=- or JSON=<file>, ALL=1; docs/data/drift.md)
	@$(if $(filter 1 yes true,$(LIVE)),STS_API_URL="$${STS_API_URL:-http://RPi-JMRI.local:8980/sts/api/v1}" )ops/hart-ops/.venv/bin/python ops/hart-ops/card_pipeline/drift.py $(if $(filter 1 yes true,$(LIVE)),--live) $(if $(value JSON),--json $(call whois_quote,$(value JSON))) $(if $(ALL),--all)

publications:  ## Regenerate docs/ops from hart-ops
	./ops/hart-ops/bin/rebuild_publications.sh

waybills:  ## Waybills to print for the session: open STS car orders (Pi) less the pairs on hand, as HART-CCWB-001 labels (ARGS="--list-only", "--record", "--session N")
	ops/hart-ops/.venv/bin/python ops/hart-ops/card_pipeline/generate_cc_waybill_labels.py --to-print $(ARGS)

submodules:  ## Check out every external/ submodule at the commit hart records
	git submodule update --init --recursive

speedmatch:  ## Speed-matching tools in one command: make speedmatch ARGS="pom proposal.json" (ARGS="--help" lists them)
	$(PY) jmri/layouts/hart/scripts/speedmatch/speedmatch.py $(ARGS)

shot:  ## Screenshot a page: make shot PAGE=www/index.html
	$(PY) factory/repo/screenshot.py $(PAGE)

mqtt-clean:  ## Clear the retained MQTT junk topics clear_mqtt_cmd_sensor_retain.py lists (_discard included) on the layout broker
	$(PY) tools/mqtt/clear_mqtt_cmd_sensor_retain.py

mqtt-watch:  ## Watch _discard writes on the layout broker with timestamps, read-only (Ctrl-C stops): run it while testing
	$(PY) tools/mqtt/watch_discard.py

deploy-layout:  ## Deploy to the Pi and Windows (kept on the same commit)
	./tools/hosts/sync_hart_package.sh --pi --win

deploy-all:  ## Deploy to every layout host
	./tools/hosts/sync_hart_package.sh --all

backup-status:  ## When the Pi and Windows backups last ran in full (ADR-035)
	@./tools/hosts/backup_launchagents.sh status

data-backups:  ## Size, newest file and newest local backup of each gitignored data set, read-only (ADR-035)
	@$(PY) tools/hosts/gitignored_data_status.py

deploy-status:  ## Show which commit each layout host last got: make deploy-status HOSTS="--pi --win"
	./tools/hosts/deploy_status.sh $(HOSTS)

redeploy:  ## Redeploy an older commit (rollback): make redeploy COMMIT=<sha> HOSTS="--pi --win"
	@test -n "$(COMMIT)" || { echo 'make redeploy COMMIT=<sha> HOSTS="--pi --win" (or --pi, --win, --all, --mac)'; exit 2; }
	./tools/hosts/redeploy_commit.sh $(COMMIT) $(HOSTS)

deploy-site:  ## Deploy www.hartrailroad.com
	./www/scripts/deploy_hartrailroad.sh
