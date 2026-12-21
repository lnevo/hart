# The repo's Python, the checks and tests, and make remote on the Windows box.
# The top-level Makefile includes this file and holds the shared variables (PY, sh_arg, ready_arg).
.PHONY: venv check static pr-kind remote timings

# why: Homebrew installs python@<version> without linking python<version> onto PATH when another version is linked
venv:  ## Build or update the repo's Python: HART_VENV (default ~/.cache/hart/venv-<version>) at the version in .python-version, with requirements.txt and the ruff and mypy pins (PyMuPDF is installed with --no-deps); make ready, land and check refuse a Python that does not match
	@boot=$$(command -v 'python$(PY_VERSION)' || command -v '/opt/homebrew/opt/python@$(PY_VERSION)/bin/python$(PY_VERSION)') || { echo 'make venv: python$(PY_VERSION) (the version in .python-version) is not on PATH or in /opt/homebrew/opt/python@$(PY_VERSION)/bin: brew install python@$(PY_VERSION)' >&2; exit 1; }; "$$boot" factory/agent/repo_python.py venv --venv $(call sh_quote,$(HART_VENV))

check:  ## Run every repo check
	@$(py_guard)
	./factory/check.sh

static:  ## Quick local checks before a push or make remote: check.sh's static group, less the panels-* jobs (about 20 s warm; each run adds one row to the local timings log, the static series of the Build times page); TESTS=changed adds the unit tests that import or name a changed file
	CHECK_VIA=static CHECK_ONLY="^($$($(PY) factory/pipeline/manifest.py jobs check --group static | awk '{print $$1}' | grep -v '^panels-' | paste -sd'|' -))$$" $(PY) factory/agent/timed_run.py static run -- ./factory/check.sh
	$(if $(filter changed,$(value TESTS)),$(PY) factory/ci/changed_tests.py)

.PHONY: test
test:  ## Unit test folders or files in a heavy slot: make test TESTS="tools/hosts/tests factory/audit/tests/test_x.py" [LOCAL=1]; when the Mac is busy (its heavy slot is taken, or the load is over HART_BUSY_LOAD, default the core count) and a Windows slot is free, a checkout with no uncommitted or untracked files runs them on the Windows box, pushed or not (make remote's path), else they run on the Mac; LOCAL=1 keeps them on the Mac
	@$(if $(strip $(value TESTS)),:,echo 'make test: set TESTS="<tests folder or file> ..."' >&2; exit 2)
	@$(PY) factory/agent/run_tests.py $(if $(filter 1 yes true,$(value LOCAL)),--local) $(call sh_args,TESTS)

pr-kind:  ## Does this branch need make remote? Prints docs, light (make static and the light checks, no make remote) or full, with the reason
	@$(PY) factory/ci/changed_kind.py --git

remote:  ## Run a command on the Windows box's WSL (this commit; one origin lacks goes as a git bundle and is refused while files here are uncommitted or untracked): make remote CMD="./factory/check.sh"
	@test -n $(call sh_arg,CMD) || { echo 'make remote: set CMD="..."' >&2; exit 2; }
	@rc=0; ./tools/hosts/win_run.sh -- bash -c $(call sh_arg,CMD) || rc=$$?; \
	  $(PY) factory/agent/events.py remote "make remote exit $$rc" "branch=$$(git branch --show-current)" "exit=$$rc" || true; exit $$rc


timings:  ## Summarize the local step-timings log (make panels, check.sh) into docs/pipeline-map/timings.json
	$(PY) factory/pipeline/timings.py summarize

cost:  ## Where the time goes: the step-timings log ranked by total seconds (waits, ready phases, check jobs, unit modules); CI=<n> adds GitHub's job times of the last n passed check runs, DAYS=<n> the window (default 7)
	$(PY) factory/repo/cost_report.py --days $(or $(DAYS),7) --ci $(or $(CI),0)

.PHONY: snapshot
snapshot:  ## Rebuild every generated output of a commit in a temporary clone and keep it in a folder (panels, publications, site data and factory/pipeline/golden.toml's builds: the full site, wiring deck, LCOS plan, card template): make snapshot DIR=<empty folder> [REV=<commit>] [PACKAGE=1]; make snapshot A=<folder> B=<folder> compares two snapshots instead (exit 0 only when every file, step and deletion matches, each file by its kind in factory/pipeline/golden.toml: bytes, photos by name, Office files by zip contents, the LE panel by structure) (PACKAGE=1 adds the stage-only host packages; nothing is sent); holds a heavy slot, about 4 minutes; the before-and-after proof of ADR-044's moves
	@if test -n $(call sh_arg,A) -o -n $(call sh_arg,B); then \
	  test -n $(call sh_arg,A) -a -n $(call sh_arg,B) || { echo "make snapshot compares with A=<folder> B=<folder>"; exit 2; }; \
	  $(PY) factory/pipeline/snapshot_outputs.py compare $(call sh_arg,A) $(call sh_arg,B); \
	else \
	  test -n $(call sh_arg,DIR) || { echo "make snapshot needs DIR=<empty folder>, or A=<folder> B=<folder> to compare"; exit 2; }; \
	  $(PY) factory/agent/capacity.py heavy -- $(PY) factory/pipeline/snapshot_outputs.py snapshot $(call sh_arg,DIR) $(if $(value REV),--rev $(call sh_arg,REV)) $(if $(value PACKAGE),--package); \
	fi
