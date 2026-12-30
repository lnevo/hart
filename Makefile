# The commands agents and people use most. Each target runs the real script, so
# these stay short. `make` lists them; each target's detail is in docs/agent/make-targets.md.
.DEFAULT_GOAL := help
# why: make expands a recursive variable each time it exports it to a recipe's environment, so TEXT=$(shell ...),
# given on the command line or in the environment, would run before the recipe starts; each such variable holding a
# $ becomes a simple one with its text as given, still exported (factory/audit/tests/test_makefile_quoting.py).
# Values are literal: write $ once (CMD='echo $HOME'), not $$ as make would want.
$(foreach v,$(.VARIABLES),$(if $(and $(filter command line environment,$(origin $(v))),$(findstring $$,$(value $(v)))),$(eval override $(v) := $$(value $(v)))$(eval export $(v))))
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
# py_guard: the first step of make ready, make land and make check (factory/repo/repo_python.py check).
py_guard = command -v '$(PY)' >/dev/null 2>&1 || { echo 'repo python is $(PY), not found, want $(PY_VERSION): run make venv' >&2; exit 1; }; '$(PY)' factory/repo/repo_python.py check
# Caller values (NAME=value on the command line) reach a recipe's shell only through these helpers or the environment
# ("$$NAME"), never pasted as raw text (factory/audit/tests/test_makefile_quoting.py).
# why: $(value V) so make expands no $(shell ...) or other reference inside a value; a newline becomes a space, since
# make would end the recipe line there.
# sh_quote: $(1) as one single-quoted shell word, each ' written as '"'"'.
sh_quote = '$(subst ','"'"',$(subst $(ready_nl), ,$(1)))'
# sh_arg: the variable named $(1) as one shell word.
sh_arg = $(call sh_quote,$(value $(1)))
# sh_args: each whitespace-separated word of the variable named $(1) as its own shell word, for lists such as
# TESTS="a b" or HOSTS="--pi --win"; shell quoting inside the value is not read, so "a b" stays two words.
sh_args = $(foreach w,$(subst $(ready_nl), ,$(value $(1))),$(call sh_quote,$(w)))
.PHONY: help

help:  ## List the commands; T=<target> prints that target's detail
	@$(if $(value T),awk -v t=$(call sh_arg,T) '/^##/ {p = ($$2 == t)} p' docs/agent/make-targets.md,grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 16)

# verbose_flag: --verbose when VERBOSE=1 (the detail lines of make ready, make land, make land-wait, make orient).
verbose_flag = $(if $(filter 1 yes true,$(value VERBOSE)),--verbose)

# ready_arg: one ready.py argument from the variable named $(1), single-quoted. A newline would end the recipe line,
# so each backslash becomes \\ and each newline \n; ready.py --escaped reads them back.
define ready_nl


endef
ready_arg = '$(subst ','"'"',$(subst $(ready_nl),\n,$(subst \,\\,$(value $(1)))))'

# One file per domain; make lists their targets in this order.
include factory/mk/work.mk
include factory/mk/status.mk
include factory/mk/checks.mk
include factory/mk/build.mk
include factory/mk/ops.mk
include factory/mk/hosts.mk
