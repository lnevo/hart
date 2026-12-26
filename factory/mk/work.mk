# Start, ship and land a lane: worktrees, notes, make ready, make land, triage and shared-file claims.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: wt note tab takeover close-project home-projects ask ask-context answer answer-status wt-rm wt-submodules ready sync-main claim unclaim

wt:  ## Start a task in its own worktree with factory/ship.py: make wt TOPIC=short-topic [AGENT=claude] [PROJECT=<slug> LANE=<id> WHAT="<one line>"]; writes the job record (make jobs) and prints the path; refuses inside a subagent's own worktree; PATHS is ignored
	@$(if $(value PATHS),echo 'make wt: PATHS is ignored' >&2;)
	@$(PY) factory/ship.py wt $(call sh_arg,TOPIC) --agent $(if $(value AGENT),$(call sh_arg,AGENT),claude) --project=$(call sh_arg,PROJECT) --lane=$(call sh_arg,LANE) --what=$(call sh_arg,WHAT)

.PHONY: job-start blocked
job-start:  ## Write a job's record: make job-start PROJECT=<slug> LANE=<id> WHAT="<one line>" in the job's worktree, or with WHERE=cloud|windows by the lead at dispatch (GitHub then fills the PR and its end); make wt and an agent launch with a Lane line write it themselves
	@$(PY) factory/repo/job_record.py start --project=$(call sh_arg,PROJECT) --lane=$(call sh_arg,LANE) --what=$(call sh_arg,WHAT) $(if $(value WHERE),--where=$(call sh_arg,WHERE))

blocked:  ## Say what a stuck job waits on, in its worktree: make blocked WHY="..." KIND=owner|ci|review|other; WHY= (empty) clears it, and so does make ready
	@$(PY) factory/repo/job_record.py blocked --why=$(call sh_arg,WHY) $(if $(value KIND),--kind=$(call sh_arg,KIND))

note:  ## Put an ETA, blocker or ruling on the status portal: make note TEXT="..." [PROJECT=<page> LANE=<id, or "P-L1 P-L2" with ETA= only: one ETA for several lanes> ETA=HH:MM|+Nm BLOCKED="waits on ..." WHAT="<the lane's one line>" CONTEXT=<0-100, the lead's own context %> PRIO=<1 = first; the desk ranks a lane for the GM page's Up next, with PROJECT= and one LANE=>]
	@$(PY) factory/agent/lanes.py note "$$TEXT" --project "$$PROJECT" --lane "$$LANE" --eta "$$ETA" --blocker "$$BLOCKED" --what="$$WHAT" --context "$$CONTEXT" --prio "$$PRIO"  # values reach the shell through the environment, never re-parsed

tab:  ## Name this session: make tab TITLE="..." sets the iTerm tab title (OSC 1 to the session's tty; a tab the owner renamed by hand keeps its name) and records it in ~/.cache/hart/titles; refuses a title another running session holds. A session started before CLAUDE_CODE_DISABLE_TERMINAL_TITLE was set needs /exit and a restart (/clear is not enough)
	@$(PY) factory/agent/tab_title.py "$$TITLE"

takeover:  ## Become a project's lead: make takeover PROJECT=<slug> [NAME=<session>] (NAME must match this session's name when the registry knows it); sets the page's Lead line (replacing an old Coordinator line); in a worktree it edits the page directly; from the main checkout it refuses before logging anything (run make wt first), logs it for the portal, sets the tab title to the session's name (to "<project> lead" only for a session with no name), prints the page's Next list and the lane PRs still open
	@$(PY) factory/agent/lanes.py takeover "$$PROJECT" $${NAME:+--name "$$NAME"}

close-project:  ## Close a finished project, in a worktree: make close-project PROJECT=<slug> [RETRO=miss|incident|owner]; a retro is asked only with RETRO= (a missed definition of done, an incident or the owner's ask; owner D1213-8412) or when the page has one: its ## Retro (What worked; What to fix, at most 3, each naming a lane, a PR or none) is checked, and the agent outcomes and a template print without one; other lessons go in wiki/lessons.md; sets the page's Status to done, removes its Lead or Coordinator line, rewrites wiki/home.md's Active projects line (make home-projects; ships with the worktree's PR) and ends its ETAs on the portal and in orient
	@$(PY) factory/agent/project_close.py "$$PROJECT" $${RETRO:+--retro "$$RETRO"}

home-projects:  ## Write wiki/home.md's Active projects line from the wiki/projects pages whose Status is active (oldest title date first); make static fails when it is out of date; make takeover and make close-project run it
	@$(PY) factory/agent/home_projects.py

lane-end:  ## End a lane that has no PR (a measure, a decision, a host job), so its ETA leaves the portal: make lane-end PROJECT=<slug> LANE=<id> [NOTE="..."]; PROJECT=unowned takes LANE=U-<worktree folder> or a logged lane's id
	@$(PY) factory/agent/lane_end.py "$$PROJECT" "$$LANE" --note="$$NOTE"

clear-self:  ## A session clears itself, as the last action of a turn at a milestone: make clear-self HANDOVER=<file> TASKS=closed [DRY=1] runs the clear-ready checks, then a detached waiter types /clear into this session's own iTerm2 tab once it is idle with an empty input line, waits for the recap and types the continue prompt; it gives up and types nothing if the session is not idle within 2 minutes or takes new work (log in ~/.cache/hart/clear/<pid>-self.log); DRY=1 starts no waiter
	@$(PY) factory/agent/clear_self.py start --handover "$$HANDOVER" --tasks "$$TASKS" --dry="$$DRY"

clear-ready:  ## The checks of make clear-self without the waiter, for the fallback: make clear-ready HANDOVER=<file> TASKS=closed checks the handover (## Goal, ## Decisions, ## Open PRs, ## Next step; written in the last 10 minutes) and that nothing of this session runs, then marks it ready for 10 minutes
	@$(PY) factory/agent/clear_session.py ready --handover "$$HANDOVER" --tasks "$$TASKS"

clear-session:  ## Fallback for a stuck session, run from another session: make clear-session NAME=<tab title> [DRY=1] types /clear and Return into that idle, ready session's iTerm2 tab and waits for its cleared line and recap, then types /rename <tab title> and a one-line continue prompt; DRY=1 runs every check and types nothing
	@$(PY) factory/agent/clear_session.py clear --name "$$NAME" --dry="$$DRY"

decided:  ## Record a decision the owner made in chat, on this machine only, never published: make decided PROJECT=<slug> Q="..." D="..."
	@$(PY) factory/agent/decisions_pick.py --project "$$PROJECT" --question "$$Q" --decision "$$D"

decisions:  ## Search every recorded decision and the standing rulings, no date limit: make decisions FIND=<word>
	@$(PY) factory/agent/decisions.py find --word "$$FIND"

decisions-waiting:  ## The owner questions that still wait, with their options (the Superintendent brings them in batches)
	@$(PY) factory/agent/decisions.py waiting

ask:  ## Ask the owner a decision (the session the owner talks to asks it; the portal lists it and the GM tray at /admin/#decisions shows its card): make ask PROJECT=<slug or unowned> Q="..." OPTIONS="recommended|other" [LANE=<id> SESSION=<tab title> WHY="why A" CONTEXT="..." | CONTEXT_FILE=<file> (1500 characters) BLOCKS="what waits" LINKS="pr:N|project:slug|https://..." CONFIDENCE=high|medium|low|<percent> MOCKUP=<claude.ai artifact link>]; the card fields pass a filter for personal info, addresses, paths and keys; no context: a warning, and the owner may ask for more info
	@$(PY) factory/agent/decisions_ask.py ask --project "$$PROJECT" --question "$$Q" --options "$$OPTIONS" --lane "$$LANE" --session "$$SESSION" --why "$$WHY" --context "$$CONTEXT" --context-file "$$CONTEXT_FILE" --blocks "$$BLOCKS" --links "$$LINKS" --confidence "$$CONFIDENCE" --mockup "$$MOCKUP"

ask-context:  ## Add or replace the context of a waiting owner decision, as asked by an owner info ticket: make ask-context ID=<id> CONTEXT="..." | CONTEXT_FILE=<file> [SESSION=<tab title>]; the card then shows "Added HH:MM by <session>"
	@$(PY) factory/agent/decisions_ask.py context --id "$$ID" --context "$$CONTEXT" --context-file "$$CONTEXT_FILE" --session "$$SESSION"

answer:  ## Record the owner's pick from a pasted answer block: make answer ID=<id> PICK=<letter> [NOTE="..."]; no ID: list the recent answers (PICK or NOTE without ID is refused)
	@$(PY) factory/agent/decisions.py answer --id "$$ID" --pick "$$PICK" --note "$$NOTE"

answer-status:  ## One line for an owner decision before re-asking it or acting on a reply: make answer-status ID=<id> prints waiting, answered <pick> or none
	@$(PY) factory/agent/decisions.py status --id "$$ID"

ticket-done:  ## Close an owner ticket once handled, so orient, the session-start bulletin and the status page stop listing it: make ticket-done ID=<T-id> [NOTE="..."]; an unknown id is an error
	@$(PY) factory/agent/decisions_side.py --id "$$ID" --note "$$NOTE"

wt-submodules:  ## Check out the submodules the checks need (external/model-railroad-skills) in the current worktree, borrowing objects from the main checkout, and link the mirrors, with factory/ship.py; for a worktree the Agent tool made, which starts with them empty
	@$(PY) factory/ship.py submodules

wt-rm:  ## Remove one worktree with factory/ship.py: make wt-rm WT=<path or folder under .claude/worktrees>; refuses an open PR, changes, a lock, a process in it and the current folder; unpushed commits are saved under refs/rescue/ first; FORCE_LOCK and SAVE_PATCH are gone
	@$(PY) factory/ship.py refuse wt-rm $(foreach v,FORCE_LOCK SAVE_PATCH,$(if $(value $(v)),$(v)))
	@$(PY) factory/ship.py rm $(call sh_arg,WT)

.PHONY: triage
triage:  ## Verify /code-review findings (lane or lead): make triage PR=N FINDINGS=<json> [OUT=dir]; one headless finding-verifier each, fix-brief.md in ~/.cache/hart/triage/<N>/
	@test -n $(call sh_arg,PR) -a -n $(call sh_arg,FINDINGS) || { echo 'make triage: set PR=N FINDINGS=<file>' >&2; exit 2; }
	@$(PY) factory/agent/triage.py $(call sh_arg,PR) --findings $(call sh_arg,FINDINGS) $(if $(value OUT),--out $(call sh_arg,OUT))

claim:  ## Claim a file every lane shares (factory/pipeline/checks.toml, factory/check.sh, factory/ci/unit_decls.py) for this session: make claim FILE=<path> [PID=<session pid>]; a live claim by another session stops it and names the holder
	@$(PY) factory/agent/holds.py claim "$$FILE" $(if $(value PID),--pid $(call sh_arg,PID))

unclaim:  ## Give a shared-file claim back: make unclaim FILE=<path> [PID=<session pid>]; a dead session's claim goes too
	@$(PY) factory/agent/holds.py unclaim "$$FILE" $(if $(value PID),--pid $(call sh_arg,PID))

# $(value V): make does not expand $(shell ...) or other references inside the values; the guard refuses them too.
ready:  ## Ship a lane's work from its worktree with factory/ship.py: make ready TITLE="..." BODY_FILE=path [FILES="a b" (default: every changed file)] [MSG="..." | MSG_FILE=path (default: TITLE)] [PR=N (push to open PR N's branch, after make sync-main PR=N)] [REPLACE_BODY=1]; commit, public-text, golden and portal checks, push, PR (a full change opens a draft GitHub's check gates); stops for a change that feeds a private-reads check; REMOTE, BG, NEW_PR, ETA, BRANCH, TOPIC, ONEOFF and BODY are refused with a line each; never merges (make land does)
	@$(py_guard)
	@$(PY) factory/ship.py refuse ready $(foreach v,REMOTE BG NEW_PR ETA BRANCH TOPIC ONEOFF BODY,$(if $(value $(v)),$(v)))
	@$(PY) factory/ship.py ready --escaped --files $(call ready_arg,FILES) --msg $(call ready_arg,MSG) --msg-file $(call ready_arg,MSG_FILE) \
	  --title $(call ready_arg,TITLE) --body-file $(call ready_arg,BODY_FILE) $(if $(filter 1 yes true,$(value REPLACE_BODY)),--replace-body) \
	  $(if $(value PR),--pr $(call ready_arg,PR))

.PHONY: sync-main land land-wait
sync-main:  ## Merge origin/main (or open PR N's branch) into this worktree with factory/ship.py: make sync-main [PR=N] [CONTINUE=1 [KEEP="path ..."] | ABORT=1]; refuses uncommitted changes; never pushes
	@$(PY) factory/ship.py sync-main $(foreach k,$(value KEEP),--keep $(call sh_quote,$(k))) $(if $(filter 1 yes true,$(value CONTINUE)),--continue) $(if $(filter 1 yes true,$(value ABORT)),--abort) $(if $(value PR),--pr $(call ready_arg,PR))

wt-sweep2:  ## Remove every worktree that is merged, idle, clean and unlocked, with factory/ship.py; says why each other merged one is kept
	@$(PY) factory/ship.py sweep

land:  ## The lead arms GitHub's auto-merge on one PR and returns, with factory/ship.py: make land PR=N; refuses a red main (unless 'Fixes main red:'), a mixed PR, a draft whose check has not passed; never --admin or --squash; make land-wait waits for the merge
	@test -n $(call sh_arg,PR) || { echo 'make land: set PR=N' >&2; exit 2; }
	@$(PY) factory/ship.py land --pr $(call sh_arg,PR)

land-wait:  ## Wait for make land PR=N's merge and main's push run: 0 merged and main green (main checkout fast-forwarded, job done, website deployed), 1 nothing merged, 4 main red, 5 not watched to the end
	@test -n $(call sh_arg,PR) || { echo 'make land-wait: set PR=N' >&2; exit 2; }
	@$(PY) factory/ship.py land-wait --pr $(call sh_arg,PR)
