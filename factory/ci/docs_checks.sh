#!/usr/bin/env bash
# The quick docs checks: what a change of Markdown docs only (factory/ci/changed_kind.py) is checked with, in CI
# (.github/workflows/check.yml, "Quick docs checks") and by factory/check.sh's docs-only path. One list for both, so
# they cannot drift. Each check runs, a failure does not stop the rest, and the exit is 1 when any failed.
# The checks are the steps marked docs_only in the step manifest, factory/pipeline/checks.toml (ADR-037), each also in
# check.sh's full run, then the unit tests that read Markdown docs or the wiki in the repo itself, listed by
# factory/ci/docs_unit_tests.py from the unit-job declarations (factory/ci/unit_decls.py) of what reads docs/ or wiki/:
# only the test or class that reads them, so a docs-only change cannot break them unseen. Both lists are made before
# any check runs; one that does not load, or holds no line, stops here with exit 2 and runs nothing.
# HOPS_PY is the Python for the public text check (factory/check.sh passes ops/hart-ops/.venv's, which has pypdf; CI
# installs it into python3).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT" || exit 2
HOPS_PY="${HOPS_PY:-python3}"
source "$ROOT/tools/env/repo_python.sh"   # why: sets PY, the Python repo scripts run on (python3 on PATH can be another)
# A notice step's exit 1 (a ratchet, agent-docs) is a NOTICE here as on the full path (owner 12-20 Q5)
source "$ROOT/factory/ci/notices.sh" || { echo "STOP: factory/ci/notices.sh did not load; no docs check ran"; exit 2; }
if ! NOTICES=" $("$PY" factory/pipeline/manifest.py notices | paste -sd' ' -) "; then
  echo "STOP: factory/pipeline/manifest.py notices failed (its error is above); no docs check ran"
  exit 2
fi
failed=()
# Off CI each manifest check's run goes to the local timings log (factory/pipeline/step_timings.sh) under runner docs,
# apart from check.sh's runs of the same steps; the unit tests are not steps and are not logged. Nothing here changes the run.
TIMED=""
if [[ -z "${CI:-}" ]] && source factory/pipeline/step_timings.sh 2>/dev/null; then
  step_timings_open "$ROOT" docs
  TIMED="$(step_timings_cache_mode "$ROOT")"
fi
LOG_STEPS=""
check() {   # check NAME WORD...: a line's python3 runs on PY, as check.sh's run_check does
  local name="$1" start=$SECONDS res=ok rc=0 log
  shift
  [[ "$1" != python3 ]] || set -- "$PY" "${@:2}"
  echo "--- $name"
  log="$(mktemp)" || { failed+=("$name"); return; }
  "$@" >"$log" 2>&1 || rc=$?
  cat "$log"
  if (( rc != 0 )) && is_notice "$NOTICES" "$name" "$rc" "$log"; then
    echo "--- $name NOTICE (a ratchet; it does not fail the run)"
    notice_warnings "$name" "$log" 1
  elif (( rc != 0 )); then
    res=failed; failed+=("$name")
  fi
  rm -f "$log"
  [[ -z "$TIMED" || -z "$LOG_STEPS" ]] || step_timing docs "$name" "$((SECONDS - start))" "$res" "$TIMED"
}
if ! lines="$("$PY" factory/pipeline/manifest.py jobs check --docs-only)"; then
  echo "STOP: factory/pipeline/manifest.py jobs check --docs-only failed (its error is above); no docs check ran"
  exit 2
fi
if ! units="$("$PY" factory/ci/docs_unit_tests.py)"; then
  echo "STOP: factory/ci/docs_unit_tests.py failed (its error is above); no docs check ran"
  exit 2
fi
source "$ROOT/factory/ci/unit_env.sh" || { echo "STOP: factory/ci/unit_env.sh did not load; no docs check ran"; exit 2; }
unit_env_load "docs check" || exit 2
if [[ -z "${lines//[[:space:]]/}" ]]; then
  echo "STOP: factory/pipeline/manifest.py jobs check --docs-only listed no check; no docs check ran"
  exit 2
fi
if [[ -z "${units//[[:space:]]/}" ]]; then
  echo "STOP: factory/ci/docs_unit_tests.py listed no unit test; no docs check ran"
  exit 2
fi
# A line is a check's name, then its command, shell-quoted ("$HOPS_PY" for the public text check's Python). It is
# parsed in a subshell first: a line that will not parse, eval'd here, leaves bash 3.2 unable to read the rest of
# this file.
check_line() { ( eval "set -- $1" ) || return 1; eval "check $1"; }
# The lines come in on fd 3 and each check gets no stdin, so a check that reads stdin cannot eat the lines after it.
# A unit test's -k that matches no test fails (unittest exits 5 when no test ran, Python 3.12 and later).
run_lines() {
  local line
  while IFS= read -r line <&3; do
    [[ -z "$line" ]] && continue
    check_line "$line" </dev/null || failed+=("${line%% *} (its line would not parse)")
  done 3<<<"$1"
}
# DOCS_SKIP: the step names the light path's check.sh and guards already ran (factory/ci/light_checks.sh), or, on
# CI's docs path, the guards the guards job runs (.github/workflows/check.yml, "Quick docs checks").
skip=" ${DOCS_SKIP:-} " kept=""
unset DOCS_SKIP
while IFS= read -r line; do [[ "$skip" == *" ${line%% *} "* ]] || kept+="$line"$'\n'; done <<<"$lines"
LOG_STEPS=1
run_lines "$kept"
LOG_STEPS=""
# The unit tests run last, without the variables factory/ci/unit_env.py lists, as check.sh's unit jobs do,
while IFS= read -r v; do unset "$v"; done <<<"$unit_cleared"
# and with the NAME=value lines of `unit_env.py --defaults` (HART_EVENTS_DIR=off) unless this run set that name.
while IFS= read -r v; do
  n="${v%%=*}"
  [[ -n "${!n:-}" ]] || export "$v"
done <<<"$unit_defaults"
# and the NAME=value lines of `unit_env.py --forced` (HART_WIN_SSH), replacing what this run exported.
while IFS= read -r v; do export "$v"; done <<<"$unit_forced"
# The map's drawing tests run only when factory/ci/map_draw_gate.py exits 0, as in check.sh: wiki and agent docs feed
# the graph, so a docs-only change can change the drawing.
draw_why="$("$PY" factory/ci/map_draw_gate.py)"
draw_rc=$?
if (( draw_rc == 3 )); then
  echo "--- unit-guards-test_pipeline_map_draw skipped: $draw_why (MAP_DRAW=1 runs it)"
  units="$(grep -v '^unit-guards-test_pipeline_map_draw ' <<<"$units")"
fi
run_lines "$units"
if (( ${#failed[@]} > 0 )); then
  echo "quick docs checks FAILED: ${failed[*]}"
  exit 1
fi
