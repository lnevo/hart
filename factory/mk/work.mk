# Start, ship and land a lane: worktrees, make ready, make land and triage.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: wt tab takeover close-project home-projects ask ask-context answer answer-status wt-rm wt-submodules ready sync-main

wt:  ## Start a task in its own worktree: TOPIC=<topic>
	@$(if $(value PATHS),echo 'make wt: PATHS is ignored' >&2;)
	@$(PY) factory/ship.py wt $(call sh_arg,TOPIC) --agent $(if $(value AGENT),$(call sh_arg,AGENT),claude) --project=$(call sh_arg,PROJECT) --lane=$(call sh_arg,LANE) --what=$(call sh_arg,WHAT) --job=$(call sh_arg,JOB)

.PHONY: job-start job-add job-move job-close blocked
job-start:  ## Write a job's record: PROJECT= LANE= WHAT="..."
	@$(PY) factory/repo/job_record.py start --project=$(call sh_arg,PROJECT) --lane=$(call sh_arg,LANE) --what=$(call sh_arg,WHAT) --job=$(call sh_arg,JOB) $(if $(value WHERE),--where=$(call sh_arg,WHERE))

job-add:  ## Queue a job: WHAT="..."
	@$(PY) factory/repo/job_record.py add --what=$(call sh_arg,WHAT) --project=$(call sh_arg,PROJECT) --lane=$(call sh_arg,LANE) --next=$(call sh_arg,NEXT) --to=$(call sh_arg,TO) $(if $(value REMOTE),--remote=$(call sh_arg,REMOTE)) $(if $(value AT),--at=$(call sh_arg,AT))

job-move:  ## Move a waiting job in the queue: JOB=<id> AT=<place>
	@$(PY) factory/repo/job_record.py move --job=$(call sh_arg,JOB) --at=$(call sh_arg,AT)

job-close:  ## End a waiting job, or a remote one with no PR: JOB=<id>
	@$(PY) factory/repo/job_record.py close --job=$(call sh_arg,JOB)

blocked:  ## Say what a stuck job waits on: WHY="..." KIND=owner|ci|review|other
	@$(PY) factory/repo/job_record.py blocked --why=$(call sh_arg,WHY) $(if $(value KIND),--kind=$(call sh_arg,KIND))

tab:  ## Name this session: TITLE="..."
	@$(PY) factory/agent/tab_title.py "$$TITLE"

takeover:  ## Become a project's lead: PROJECT=<slug>
	@$(PY) factory/agent/lanes.py takeover "$$PROJECT" $${NAME:+--name "$$NAME"} $${PART:+--part "$$PART"}

close-project:  ## Close a finished project: PROJECT=<slug>
	@$(PY) factory/agent/project_close.py "$$PROJECT" $${RETRO:+--retro "$$RETRO"}

home-projects:  ## Write wiki/home.md's Active projects line
	@$(PY) factory/agent/home_projects.py

clear-self:  ## A session clears itself: HANDOVER=<file> TASKS=closed
	@$(PY) factory/agent/clear_self.py start --handover "$$HANDOVER" --tasks "$$TASKS" --dry="$$DRY"

clear-ready:  ## The clear-self checks only: HANDOVER=<file> TASKS=closed
	@$(PY) factory/agent/clear_session.py ready --handover "$$HANDOVER" --tasks "$$TASKS"

clear-session:  ## Clear another, stuck session: NAME=<tab title>
	@$(PY) factory/agent/clear_session.py clear --name "$$NAME" --dry="$$DRY"

clear-engineer:  ## Clear a cloud Engineer between jobs: NAME="..." IDLE=yes
	@$(PY) factory/agent/clear_engineer.py --name "$$NAME" --idle "$$IDLE"

decided:  ## Record an owner decision made in chat: PROJECT= Q= D=
	@$(PY) factory/agent/decisions_pick.py --project "$$PROJECT" --question "$$Q" --decision "$$D"

decisions:  ## Search the decisions and rulings: FIND=<word>
	@$(PY) factory/agent/decisions.py find --word "$$FIND"

decisions-waiting:  ## The owner questions that still wait
	@$(PY) factory/agent/decisions.py waiting

ask:  ## Ask the owner a decision: PROJECT= Q="..." OPTIONS="a|b"
	@$(PY) factory/agent/decisions_ask.py ask --project "$$PROJECT" --question "$$Q" --options "$$OPTIONS" --lane "$$LANE" --session "$$SESSION" --why "$$WHY" --context "$$CONTEXT" --context-file "$$CONTEXT_FILE" --blocks "$$BLOCKS" --links "$$LINKS" --confidence "$$CONFIDENCE" --mockup "$$MOCKUP"

ask-context:  ## Add context to a waiting decision: ID= CONTEXT= or CONTEXT_FILE=
	@$(PY) factory/agent/decisions_ask.py context --id "$$ID" --context "$$CONTEXT" --context-file "$$CONTEXT_FILE" --session "$$SESSION"

answer:  ## Record the owner's pick: ID=<id> PICK=<letter>
	@$(PY) factory/agent/decisions.py answer --id "$$ID" --pick "$$PICK" --note "$$NOTE"

answer-status:  ## Is an owner decision answered? ID=<id>
	@$(PY) factory/agent/decisions.py status --id "$$ID"

ticket-done:  ## Close an owner ticket: ID=<T-id>
	@$(PY) factory/agent/decisions_side.py --id "$$ID" --note "$$NOTE"

wt-submodules:  ## Fill this worktree's submodules and mirrors
	@$(PY) factory/ship.py submodules

wt-rm:  ## Remove one worktree: WT=<path or folder>
	@$(PY) factory/ship.py refuse wt-rm $(foreach v,FORCE_LOCK SAVE_PATCH,$(if $(value $(v)),$(v)))
	@$(PY) factory/ship.py rm $(call sh_arg,WT)

.PHONY: triage
triage:  ## Verify /code-review findings: PR=N FINDINGS=<json>
	@test -n $(call sh_arg,PR) -a -n $(call sh_arg,FINDINGS) || { echo 'make triage: set PR=N FINDINGS=<file>' >&2; exit 2; }
	@$(PY) factory/agent/triage.py $(call sh_arg,PR) --findings $(call sh_arg,FINDINGS) $(if $(value OUT),--out $(call sh_arg,OUT))

# $(value V): make does not expand $(shell ...) or other references inside the values; the guard refuses them too.
ready:  ## Commit, check, push and open the PR: TITLE="..." BODY_FILE=<file>
	@$(py_guard)
	@$(PY) factory/ship.py refuse ready $(foreach v,REMOTE BG NEW_PR ETA BRANCH TOPIC ONEOFF BODY,$(if $(value $(v)),$(v)))
	@$(PY) factory/ship.py ready --escaped --files $(call ready_arg,FILES) --msg $(call ready_arg,MSG) --msg-file $(call ready_arg,MSG_FILE) \
	  --title $(call ready_arg,TITLE) --body-file $(call ready_arg,BODY_FILE) $(if $(filter 1 yes true,$(value REPLACE_BODY)),--replace-body) \
	  $(if $(value PR),--pr $(call ready_arg,PR))

.PHONY: sync-main land land-wait
sync-main:  ## Merge origin/main into this worktree
	@$(PY) factory/ship.py sync-main $(foreach k,$(value KEEP),--keep $(call sh_quote,$(k))) $(if $(filter 1 yes true,$(value CONTINUE)),--continue) $(if $(filter 1 yes true,$(value ABORT)),--abort) $(if $(value PR),--pr $(call ready_arg,PR))

wt-sweep:  ## Run the worktree sweep now
	@$(PY) factory/ship.py sweep

land:  ## The lead arms auto-merge on one PR: PR=N
	@$(py_guard)
	@test -n $(call sh_arg,PR) || { echo 'make land: set PR=N' >&2; exit 2; }
	@$(PY) -I factory/land/ship.py land --pr $(call sh_arg,PR)

land-wait:  ## Wait for a landed PR's merge and main's run, remove its worktree: PR=N
	@test -n $(call sh_arg,PR) || { echo 'make land-wait: set PR=N' >&2; exit 2; }
	@$(PY) factory/ship.py land-wait --pr $(call sh_arg,PR)
