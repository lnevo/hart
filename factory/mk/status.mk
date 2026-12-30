# Who works on what and how the repo is doing: orient, inflight, capacity, housekeeping, measures.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: jobs status-preview capacity orient inflight launch-log codex-review api-pace

.PHONY: housekeeping session-watch inbox-wait
housekeeping:  ## Sweep worktrees, old notes, logs and merged branches
	@$(PY) factory/agent/housekeeping.py run $(if $(filter 1 yes true,$(value DRY)),--dry-run)

session-watch:  ## One pass of the session watch
	@$(PY) factory/agent/session_watch.py run $(if $(filter 1 yes true,$(value DRY)),--dry-run) $(if $(filter 1 yes true,$(value TYPE)),--type-into-tabs)

inbox-wait:  ## Block until an inbox has unread alerts: ROLE=<role>
	@$(PY) factory/agent/session_inbox.py --role "$$ROLE"

ux-measure:  ## Score the website UX areas by fixed rules
	@$(PY) factory/agent/ux_remote.py $(if $(filter 1 yes true,$(value LOCAL)),--local) -- --commit $(if $(value COMMIT),$(call sh_arg,COMMIT),HEAD) $(if $(value BASE),--base $(call sh_arg,BASE)) $(if $(value PAGES),--pages $(call sh_args,PAGES)) $(if $(filter 1 yes true,$(value FRESH)),--fresh) $(if $(filter 1 yes true,$(value JSON)),--json) $(if $(value RUBRIC),--rubric $(call sh_arg,RUBRIC))

jobs:  ## Jobs in progress, then the waiting jobs
	@$(PY) factory/repo/job_record.py show

orient:  ## Who works on what
	@$(PY) factory/repo/orient.py $(verbose_flag)
	@$(PY) factory/agent/inflight.py refresh --quiet || true
	@$(PY) factory/agent/launch_log.py totals --quiet || true

launch-log:  ## Record a launch: POOL= NAME=, or list launches by pool
	@$(PY) factory/agent/launch_log.py $(if $(value POOL),add --pool $(call sh_arg,POOL) --name $(call sh_arg,NAME) --cap $(call sh_arg,CAP) --brief $(call sh_arg,BRIEF),totals $(if $(value DAYS),--days $(call sh_arg,DAYS)))

codex-review:  ## One Codex review of a PR: NAME= PR= HEAD=<sha> BRIEF=<file>
	@$(PY) factory/agent/codex_review.py --name=$(call sh_arg,NAME) --pr=$(call sh_arg,PR) --head=$(call sh_arg,HEAD) --brief=$(call sh_arg,BRIEF) --lane=$(call sh_arg,LANE) --old=$(call sh_arg,OLD) --last=$(call sh_arg,LAST) --checked=$(call sh_arg,CHECKED)

api-pace:  ## API balance against the target line
	@$(PY) factory/agent/api_pace.py $(if $(filter 1 yes true,$(value TICK)),--tick) $(if $(value BALANCE),--balance $(call sh_arg,BALANCE)) $(if $(value AT),--at $(call sh_arg,AT)) $(if $(value HOLD),--hold $(call sh_arg,HOLD)) $(if $(value RELEASE),--release $(call sh_arg,RELEASE))

inflight:  ## What other open PRs and worktrees change
	@$(PY) factory/agent/inflight.py show $(if $(value OFFLINE),--offline)

status-preview:  ## The portal with branches merged: BRANCHES="..."
	@$(if $(strip $(value BRANCHES)),:,echo 'make status-preview: set BRANCHES="a b"' >&2; exit 2)
	@$(PY) factory/status/preview.py $(call sh_args,BRANCHES) $(if $(value OUT),--out $(call sh_arg,OUT))

capacity:  ## Free, busy or blocked, per pool; CAN=light|edit|heavy
	@$(PY) factory/agent/capacity.py $(if $(value FOR),--for $(call sh_arg,FOR) )$(if $(value CAN),--can $(call sh_arg,CAN)) $(if $(filter 1 yes true,$(value WAIT)),--wait $(if $(value TIMEOUT),--timeout $(call sh_arg,TIMEOUT))) $(if $(value HOST),--host $(call sh_arg,HOST))
