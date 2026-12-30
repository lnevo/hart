# The repo's Python, the checks and tests, and make remote on the Windows box.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: venv check static pr-kind remote

# why: Homebrew installs python@<version> without linking python<version> onto PATH when another version is linked
venv:  ## Build or update the repo's Python
	@boot=$$(command -v 'python$(PY_VERSION)' || command -v '/opt/homebrew/opt/python@$(PY_VERSION)/bin/python$(PY_VERSION)') || { echo 'make venv: python$(PY_VERSION) (the version in .python-version) is not on PATH or in /opt/homebrew/opt/python@$(PY_VERSION)/bin: brew install python@$(PY_VERSION)' >&2; exit 1; }; "$$boot" factory/repo/repo_python.py venv --venv $(call sh_quote,$(HART_VENV))

check:  ## Run every repo check
	@$(py_guard)
	./factory/check.sh

static:  ## Quick local checks before a push
	CHECK_VIA=static CHECK_ONLY="^($$($(PY) factory/pipeline/manifest.py jobs check --group static | awk '{print $$1}' | grep -v '^panels-' | paste -sd'|' -))$$" $(PY) factory/agent/timed_run.py static run -- ./factory/check.sh

.PHONY: test
test:  ## Run unit tests: TESTS="<folder or file> ..."
	@$(if $(strip $(value TESTS)),:,echo 'make test: set TESTS="<tests folder or file> ..."' >&2; exit 2)
	@$(PY) factory/agent/run_tests.py $(if $(filter 1 yes true,$(value LOCAL)),--local) $(call sh_args,TESTS)

pr-kind:  ## Does this branch need make remote? docs or full
	@$(PY) factory/ci/changed_kind.py --git

remote:  ## Run a command on the Windows box's WSL: CMD="..."
	@test -n $(call sh_arg,CMD) || { echo 'make remote: set CMD="..."' >&2; exit 2; }
	@rc=0; ./tools/hosts/win_run.sh -- bash -c $(call sh_arg,CMD) || rc=$$?; \
	  $(PY) factory/agent/events.py remote "make remote exit $$rc" "branch=$$(git branch --show-current)" "exit=$$rc" || true; exit $$rc


cost:  ## Where the time goes: step timings ranked
	$(PY) factory/repo/cost_report.py --days $(or $(DAYS),7) --ci $(or $(CI),0)

.PHONY: snapshot
snapshot:  ## Keep a commit's generated outputs: DIR=<empty folder>, or compare: A= B=
	@if test -n $(call sh_arg,A) -o -n $(call sh_arg,B); then \
	  test -n $(call sh_arg,A) -a -n $(call sh_arg,B) || { echo "make snapshot compares with A=<folder> B=<folder>"; exit 2; }; \
	  $(PY) factory/pipeline/snapshot_outputs.py compare $(call sh_arg,A) $(call sh_arg,B); \
	else \
	  test -n $(call sh_arg,DIR) || { echo "make snapshot needs DIR=<empty folder>, or A=<folder> B=<folder> to compare"; exit 2; }; \
	  $(PY) factory/agent/capacity.py heavy -- $(PY) factory/pipeline/snapshot_outputs.py snapshot $(call sh_arg,DIR) $(if $(value REV),--rev $(call sh_arg,REV)) $(if $(value PACKAGE),--package); \
	fi
