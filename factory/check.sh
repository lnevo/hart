#!/usr/bin/env bash
# CI runs it on every pull request; run it by hand to reproduce a failure. Deploy gates run separately. HART_TABLES=<tables file> runs the
# table checks against that file instead of the checkout's own (the Layout Editor cut-over candidate, a sandbox copy;
# hartlib.layout.paths). The unit tests always run against the checkout's own file.
set -uo pipefail
# A relative HART_TABLES is the caller's (read before the cd below), and ~ is expanded as hartlib does.
if [[ -n "${HART_TABLES:-}" ]]; then
  case "$HART_TABLES" in "~"/*) HART_TABLES="$HOME/${HART_TABLES#"~/"}" ;; esac
  [[ -f "$HART_TABLES" ]] || { echo "HART_TABLES=$HART_TABLES: no such file"; exit 1; }
  HART_TABLES="$(cd "$(dirname "$HART_TABLES")" && pwd)/$(basename "$HART_TABLES")"
  export HART_TABLES
  echo "Table checks read $HART_TABLES (HART_TABLES), not the checkout's tables file"
fi
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export JMRI_LAYOUT=hart
# PY: the repo's Python, which make passes (the venv make venv builds, docs/agent/folder-rules-background.md); python3 on PATH when unset
# (CI's setup-python, make remote). The manifest's steps name python3 and run on PY (run_check).
PY="${PY:-python3}"
export PY
# In GitHub Actions the outer check.sh (not one a job's test runs, which HART_CHECK_SH_CI tells) folds each job's log
# in a ::group::, writes the run page's job table and annotates each failed job (collect, factory/ci/job_summary.py).
# CI_STOP: this run's ::stop-commands:: token (job_log), fresh each run and never in a job's environment.
CI_REPORT=0 CI_STOP=
if [[ "${GITHUB_ACTIONS:-}" == true && -z "${HART_CHECK_SH_CI:-}" ]]; then
  CI_REPORT=1
  export HART_CHECK_SH_CI=1
  CI_STOP="$("$PY" -c 'import secrets; print(secrets.token_hex(16))' 2>/dev/null)" || CI_STOP="hart$RANDOM$RANDOM$$"
  [[ -n "$CI_STOP" ]] || CI_STOP="hart$RANDOM$RANDOM$$"
fi
# ops/hart-ops/.venv's Python when there is one: it carries pypdf, for the public text check's PDF part.
HOPS_PY=$PY
[[ -x ops/hart-ops/.venv/bin/python ]] && HOPS_PY=ops/hart-ops/.venv/bin/python
# The docs-only path, the rule CI uses (factory/ci/changed_kind.py --git: the branch against its merge base with
# origin/main, plus uncommitted and untracked files). Markdown docs only: the quick docs checks (factory/ci/docs_checks.sh).
# It does not end "ALL PASSED": not a pass of check.sh (the rule: docs/pipeline-map/checks-and-remote.md, "Docs-only
# changes"). CI, FULL=1 and any run that asks for something particular (CHECK_ONLY, HART_TABLES, PORTAL_CHECK=1,
# CHECK_SHARD) take the normal path, as does one where git cannot say what changed.
DOCS_ONLY=0
if [[ -z "${CI:-}" && "${FULL:-}" != 1 && -z "${CHECK_ONLY:-}" && -z "${HART_TABLES:-}" \
      && "${PORTAL_CHECK:-}" != 1 && -z "${CHECK_SHARD:-}" ]]; then
  if verdict="$("$PY" factory/ci/changed_kind.py --git 2>&1)"; then
    case "$verdict" in
      docs:*) DOCS_ONLY=1
              echo "Docs-only change (${verdict#docs: }): quick docs checks only, not a full pass (FULL=1 runs everything)" ;;
      full:*) echo "Full checks: ${verdict#full: } (factory/ci/changed_kind.py; make pr-kind)" ;;
      unknown:*) echo "Full checks: cannot tell what changed, ${verdict#unknown: }" ;;
      *) echo "Full checks: factory/ci/changed_kind.py --git printed no verdict: $verdict" ;;
    esac
  else
    echo "Full checks: factory/ci/changed_kind.py --git failed: $verdict"
  fi
fi
# The schematic plugin's cache, the folder the builds use (publish_draft.CACHE: <main checkout>/.cache/hart/schematic,
# private to this user), for every job: the Layout Editor job solves the whole sheet without it (about 3 minutes).
# An empty SCHEMATIC_CACHE (the caller's) keeps it off, as does a folder that cannot be made. CI keeps the folder.
if [[ -z "${SCHEMATIC_CACHE+set}" ]]; then
  source "$ROOT/tools/hosts/profile_tables_guard.sh"
  cache="$(hart_cache_dir "$ROOT" schematic)"
  if mkdir -p "$cache" 2>/dev/null && chmod 700 "$cache"; then
    export SCHEMATIC_CACHE="$cache"
  else
    echo "schematic cache off: cannot make $cache"
  fi
fi
# The timings log's mode column (step_timings_jobs, at the end): timed_run's HART_RUN_MODE, else the schematic cache now.
STEP_TIMINGS_START_MODE=""
[[ -n "${CI:-}" ]] || STEP_TIMINGS_START_MODE="${HART_RUN_MODE:-$( { source factory/pipeline/step_timings.sh && step_timings_cache_mode "$ROOT"; } 2>/dev/null)}"
unset HART_RUN_MODE   # why: a job's test runs check.sh, which reads its own
# A worktree not made by make wt (a subagent's isolation worktree, an older one) may lack the submodules the checks
# import (SUBMODULES in factory/ship_tidy.py); check them out the way make wt does. Only in a worktree
# (.git is a file there): the main checkout is not changed, and CI checks them out itself (.github/workflows/check.yml).
if [[ -z "${CI:-}" && -f .git ]]; then
  "$PY" factory/ship.py submodules || echo "checks that need a missing submodule will fail (SCHEMATIC_REQUIRED=0 lets the schematic ones skip)"
fi
# A plugin on another commit than the branch pins makes checks fail as if the code were wrong: stop before any job.
source "$ROOT/tools/hosts/profile_tables_guard.sh"
pin_problem="$(hart_plugin_pin_problem "$ROOT")"
[[ -z "$pin_problem" ]] || { echo "STOP: $pin_problem" >&2; exit 2; }
if (( DOCS_ONLY )); then
  HOPS_PY="$HOPS_PY" bash factory/ci/docs_checks.sh && { echo "DOCS CHECKS PASSED (the docs-only path; FULL=1 runs check.sh in full)"; exit 0; }
  echo "FAILED"; exit 1
fi
# A schematic check that cannot load the plugin fails, as in CI: no ALL PASSED without the submodule. SCHEMATIC_REQUIRED=0 skips them.
export SCHEMATIC_REQUIRED="${SCHEMATIC_REQUIRED:-1}"
fail=0
# Every queued job runs each time, no state kept (ADR-037, amendments of 2026-12-04 and 2026-12-15). CHECK_ONLY=<regex>
# runs the jobs whose name matches. CHECK_PLAN_ONLY is CHECK_ONLY from check.yml's plan job (factory/ci/select_checks.py):
# its own name keeps CHECK_ONLY out of a full shard's environment, which tools/hosts/deploy/ci_pass.py reads.
[[ -n "${CHECK_ONLY:-}" ]] || CHECK_ONLY="${CHECK_PLAN_ONLY:-}"
unset CHECK_PLAN_ONLY
unit_folder() {
  unit "$1" "$PY" -m unittest discover -b -q -s "$2"
}
SHARD="${CHECK_SHARD:-}" GUARDS_HOW="${CHECK_GUARDS:-first}"   # both below; never in a job's environment (a job's test runs check.sh)
unset CHECK_SHARD CHECK_GUARDS
# CHECK_RESULTS_TO=<file>: once every job is done, "<name><TAB>passed|failed" per queued job, which
# .github/workflows/check.yml joins over the shards (factory/ci/shards.py merge-results). Emptied here, so a run that
# stops early leaves it empty (which the merge refuses); unset, so a job never inherits it.
RESULTS_TO="${CHECK_RESULTS_TO:-}" PLANNED_TO="${CHECK_PLANNED_TO:-}"
unset CHECK_RESULTS_TO CHECK_PLANNED_TO
for f in "$RESULTS_TO" "$PLANNED_TO"; do
  if [[ -n "$f" ]] && ! : >"$f"; then echo "CHECK_RESULTS_TO or CHECK_PLANNED_TO=$f: cannot write it" >&2; exit 2; fi
done
MANIFEST_JOBS=" "      # the step-manifest jobs' names, each between spaces, for the timings log at the end
# The read-only checks come from the step manifest, factory/pipeline/checks.toml (ADR-037): each step is a job of its own,
# named after it (stage 4b), the "static" group's queued ahead of the unit tests and the steps in no group after them. A
# manifest that does not load, or a list with no check in it, stops the run here, before any job: check.sh never passes
# having run nothing. The panels step is one job per step of factory/pipeline/panels.toml, panels-<step>, each running
# that step's check (stage 6; manifest.py prints their lines). Two conditions stay here, keyed on a step's name, so each
# must be in its list: the panels jobs are queued first, and the portal job runs only where its inputs are (below).
manifest_lines() {   # the lines of `manifest.py jobs check <args>` into MANIFEST_LINES; stops the run when there are none
  local out line
  MANIFEST_LINES=()
  if ! out="$("$PY" factory/pipeline/manifest.py jobs check "$@")"; then
    echo "STOP: factory/pipeline/manifest.py jobs check $* failed (its error is above); no check ran" >&2
    exit 2
  fi
  while IFS= read -r line; do
    [[ -z "$line" ]] && continue
    if [[ ! "$line" =~ ^[a-z0-9][a-z0-9-]*\  ]]; then
      echo "STOP: factory/pipeline/manifest.py jobs check $* printed \"$line\", not a step name and its command" >&2
      exit 2
    fi
    # each line is eval'd later; one that will not parse, eval'd in this shell, leaves bash 3.2 unable to read the
    # rest of this file, so it is parsed here in a subshell
    if ! ( eval "set -- $line" ); then
      echo "STOP: factory/pipeline/manifest.py jobs check $* printed a line the shell cannot parse: $line" >&2
      exit 2
    fi
    MANIFEST_LINES+=("$line")
  done <<<"$out"
  if (( ${#MANIFEST_LINES[@]} == 0 )); then
    echo "STOP: factory/pipeline/manifest.py jobs check $* listed no check; no check ran" >&2
    exit 2
  fi
}
has_step() {   # has_step NAME LINE...: whether one of the lines is step NAME's
  local name="$1" line
  shift
  for line in "$@"; do [[ "${line%% *}" == "$name" ]] && return 0; done
  return 1
}
manifest_lines --group static
STATIC_LINES=("${MANIFEST_LINES[@]}")
manifest_lines --ungrouped
OWN_LINES=("${MANIFEST_LINES[@]}")
for line in "${STATIC_LINES[@]}" "${OWN_LINES[@]}"; do MANIFEST_JOBS+="${line%% *} "; done
# A passing job's "NOTICE: " lines (check_mypy.py) are warnings in CI (factory/ci/notices.sh)
source factory/ci/notices.sh || { echo "STOP: factory/ci/notices.sh did not load; no check ran" >&2; exit 2; }
has_step panels-tables "${STATIC_LINES[@]}" || { echo "STOP: no panels-tables job in factory/pipeline/manifest.py jobs check --group static: the panels step of factory/pipeline/checks.toml lists the steps of factory/pipeline/panels.toml, and the deploy gate reads panels-tables" >&2; exit 2; }
has_step portal "${OWN_LINES[@]}" || { echo "STOP: no portal step in factory/pipeline/checks.toml; check.sh decides when it runs" >&2; exit 2; }
# The guards (factory/ci/guards.sh) run first and stop the run; CHECK_GUARDS: docs/pipeline-map/checks-and-remote.md.
GUARD_NAMES=" $(bash factory/ci/guards.sh --names "$GUARDS_HOW" | paste -sd' ' -) " || exit 2
grc=0; [[ "$GUARDS_HOW" != first && "$GUARDS_HOW" != go-on ]] || HOPS_PY="$HOPS_PY" STEP_TIMINGS_START_MODE="$STEP_TIMINGS_START_MODE" bash factory/ci/guards.sh || grc=$?
(( grc == 0 )) || { [[ "$GUARDS_HOW" == go-on && $grc == 1 ]] || { echo "FAILED (guards.sh exit $grc above; no job ran)"; exit $(( grc == 1 ? 1 : 2 )); }; fail=1; }
# The jobs run side by side, at most one per core, each in its own temp folders. `later` queues a job; `start_jobs`
# starts every queued job, output to files; `collect` prints each in queue order under its heading, and a failure
# sooner (early_failures). set -m gives each job
# its own process group with a terminal's signals, and Ctrl-C or TERM stops every group still running.
set -m
JOBS="$(mktemp -d)"
# win_run.sh sets CHECK_MAX_JOBS to its share of the box; the Mac's default is its cores less two.
MAX_JOBS="${CHECK_MAX_JOBS:-$(( $(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2) - $([[ "$(uname -s)" == Darwin ]] && echo 2 || echo 0) ))}"
(( MAX_JOBS >= 2 )) || MAX_JOBS=2; export CHECK_MAX_JOBS="$MAX_JOBS"
names=()
cmds=()          # each queued job's command line, quoted for eval
pids=()          # each job's process
stop_jobs() {
  local pid
  for pid in ${pids[@]+"${pids[@]}"}; do [[ -z "$pid" ]] || kill -TERM -- "-$pid" 2>/dev/null; done
}
trap 'rm -rf "$JOBS"' EXIT
trap 'stop_jobs; exit 130' INT
trap 'stop_jobs; exit 143' TERM
later() {
  local name="$1"
  shift
  if [[ -n "${CHECK_ONLY:-}" && ! "$name" =~ $CHECK_ONLY || "$GUARD_NAMES" == *" $name "* ]]; then return 0; fi
  names+=("$name")
  cmds+=("$(printf '%q ' "$@")")
}
# shellcheck disable=SC2120  # its "$@" is each job's own command, set from cmds by eval
start_jobs() {
  local n
  for n in "${!names[@]}"; do
    while (( $(jobs -rp | wc -l) >= MAX_JOBS )); do early_failures; sleep 0.2; done
    eval "set -- ${cmds[$n]}"
    (
      start=$SECONDS
      "$@" >"$JOBS/$n.log" 2>&1
      rc=$?
      echo "$((SECONDS - start))" >"$JOBS/$n.time"
      echo "$rc" >"$JOBS/$n.rc"   # collect reads this, not wait's status (job_status, below)
      exit "$rc"
    ) &
    pids[$n]=$!
  done
}
# job_status I: whether job I passed. The code the job wrote itself counts first; else wait's own status, unless wait
# answered 127 "pid N is not a child of this shell": bash 3.2 (macOS) can drop a background job from its table
# under load, finished or still running, and then wait returns at once. A job that is still alive then is waited
# for by polling until it writes its code or ends; one that ended without writing a code fails.
job_status() {
  local rc pid="${pids[$1]}" w=0
  wait "$pid" 2>/dev/null || w=$?
  if [[ ! -e "$JOBS/$1.rc" ]]; then
    (( w != 127 )) && return "$w"
    while [[ ! -e "$JOBS/$1.rc" ]] && kill -0 "$pid" 2>/dev/null; do sleep 0.2; done
  fi
  rc="$(cat "$JOBS/$1.rc" 2>/dev/null)" || return 1
  [[ "$rc" == 0 ]]
}
# A failed job queued after the one collect waits for (COLLECTED) is printed as soon as it ends, between EARLY FAILURE
# lines no parser takes for a heading (win_run.sh, deploy/ci_pass.py), and again in its place. bash 3.2 has no wait -n.
COLLECTED=-1 reported=()      # reported: each finished job's code, once early_failures has read it
early_failures() {
  local j rc
  for j in "${!pids[@]}"; do
    rc=; (( j > COLLECTED )) && [[ -n "${pids[$j]}" && -z "${reported[$j]:-}" ]] && { read -r rc <"$JOBS/$j.rc"; } 2>/dev/null; [[ -n "$rc" ]] || continue
    reported[$j]=$rc
    [[ "$rc" == 0 ]] || { echo "EARLY FAILURE: ${names[$j]} FAILED ($(cat "$JOBS/$j.time" 2>/dev/null)s), more jobs still running"
      job_log "$j"; echo "EARLY FAILURE: end of ${names[$j]}; every job is reported in queue order once all have ended"; }
  done
}
await_job() {   # await_job I: until job I writes its code or is no longer running, printing early failures meanwhile
  while [[ ! -s "$JOBS/$1.rc" && $'\n'"$(jobs -rp)"$'\n' == *$'\n'"${pids[$1]}"$'\n'* ]]; do early_failures; sleep 0.2; done
}
job_log() {     # job_log I: job I's output; in CI between ::stop-commands:: and the resume line, so no line of it is a command
  (( CI_REPORT )) || { cat "$JOBS/$1.log"; return; }
  echo "::stop-commands::$CI_STOP"
  cat "$JOBS/$1.log"
  [[ -z "$(tail -c 1 "$JOBS/$1.log" 2>/dev/null)" ]] || echo    # the resume line must be a line of its own
  echo "::$CI_STOP::"
}
ci_group() {    # ci_group I STATUS: in CI, open job I's fold ("<name> (Ns, STATUS)"); collect closes it after the log
  (( CI_REPORT )) || return 0
  local t title
  t="$(cat "$JOBS/$1.time" 2>/dev/null)" || t='?'
  title="${names[$1]} (${t}s, $2)"
  echo "::group::${title//%/%25}"
}
collect() {
  local i took ok results=()
  for i in "${!names[@]}"; do
    COLLECTED=$i
    await_job "$i"
    ok=
    if job_status "$i"; then
      ok=1
      ci_group "$i" passed
      echo "--- ${names[$i]} ($(cat "$JOBS/$i.time")s)"
      results+=("${names[$i]}"$'\tpassed')
    else
      fail=1
      ci_group "$i" failed
      took="$(cat "$JOBS/$i.time" 2>/dev/null)" || took="killed before it finished, no "
      echo "--- ${names[$i]} FAILED (${took}s)"
      results+=("${names[$i]}"$'\tfailed')
    fi
    job_log "$i"
    if (( CI_REPORT )); then echo "::endgroup::"; fi
    if (( CI_REPORT )) && [[ -n "$ok" ]]; then notice_warnings "${names[$i]}" "$JOBS/$i.log"; fi
  done
  # no job queued: the file stays empty (printf with no line would still write a newline), which the merge refuses
  if [[ -n "$RESULTS_TO" ]] && (( ${#results[@]} > 0 )) && ! printf '%s\n' "${results[@]}" >"$RESULTS_TO"; then
    echo "CHECK_RESULTS_TO=$RESULTS_TO: cannot write the jobs' results"
    fail=1
  fi
  # A job that printed SKIPPED did not really check (a unit job's output may quote the word).
  local i2 said=()
  for i2 in "${!names[@]}"; do
    [[ "${names[$i2]}" == unit-* ]] && continue
    grep -q SKIPPED "$JOBS/$i2.log" 2>/dev/null && said+=("${names[$i2]}")
  done
  if (( ${#said[@]} > 0 )); then
    echo "${#said[@]} job(s) printed SKIPPED and checked only part of their inputs: ${said[*]}"
  fi
  # the run page's job table and failure annotations; a helper that fails costs only those, never the run's verdict
  if (( CI_REPORT )); then
    local rc=0
    printf '%s\n' ${results[@]+"${results[@]}"} >"$JOBS/ci-results.tsv"
    "$PY" factory/ci/job_summary.py "$JOBS" "$JOBS/ci-results.tsv" --wall "$SECONDS" || rc=$?
    (( rc == 0 )) || echo "factory/ci/job_summary.py exited $rc: no job table or annotations on the run page" >&2
  fi
}
# A unit test never inherits the variables factory/ci/unit_env.py lists (GitHub's event variables,
# HART_PR_BODY, HART_TABLES): it runs with the same values on the Mac, a pull request's run and main's push run.
UNIT_UNSET=() UNIT_SET=()
source factory/ci/unit_env.sh || { echo "STOP: factory/ci/unit_env.sh did not load; no check ran"; exit 2; }
unit_env_load check || exit 2
while IFS= read -r v; do UNIT_UNSET+=(-u "$v"); done <<<"$unit_cleared"
# It gets the `unit_env.py --defaults` NAME=value lines (HART_EVENTS_DIR=off: no test writes the real event log) unless set.
while IFS= read -r v; do n="${v%%=*}"; [[ -n "${!n:-}" ]] || UNIT_SET+=("$v"); done <<<"$unit_defaults"
# `unit_env.py --forced` lines (HART_WIN_SSH) replace what this run exported.
while IFS= read -r v; do UNIT_SET+=("$v"); done <<<"$unit_forced"
# CHECK_TEST_SEED=<n> (check.yml sets it on a pull request): each unit job runs its unittest arguments through
# factory/ci/unit_order.py, its tests in the order of that seed, and prints the seed and a replay line.
TEST_SEED="${CHECK_TEST_SEED:-}"
unset CHECK_TEST_SEED
if [[ -n "$TEST_SEED" && ! "$TEST_SEED" =~ ^[0-9]+$ ]]; then
  echo "--- CHECK_TEST_SEED=$TEST_SEED is not a number: the unit tests run in their own order"
  TEST_SEED=""
fi
unit() {
  local name="$1" i
  shift
  local argv=("$@")
  if [[ -n "$TEST_SEED" ]]; then
    for (( i = 0; i + 1 < ${#argv[@]}; i++ )); do
      if [[ "${argv[i]}" == -m && "${argv[i+1]}" == unittest ]]; then
        argv=("${argv[@]:0:i}" factory/ci/unit_order.py --seed "$TEST_SEED" "${argv[@]:i+2}")
        break
      fi
    done
  fi
  # why: in CI each unittest run also names every test, its skip reason and its seconds, which the build times page reads
  # from the job log
  if (( ${CI_REPORT:-0} )) && [[ " ${argv[*]} " =~ \ (unittest|factory/ci/unit_order\.py|factory/ci/unit_batch\.py)\  ]]; then
    argv+=(-v --durations=0)
  fi
  later "$name" env "${UNIT_UNSET[@]}" ${UNIT_SET[@]+"${UNIT_SET[@]}"} "${argv[@]}"
}
# One step of the manifest as a job: run_line LINE [WORD...] evals the step's line (its name, then its command) inside
# the job, and adds the words. A step runs python3 (env VAR=... python3), which runs on PY, or bash; any other program
# is refused.
run_line() {
  local line=$1
  shift
  eval "run_check $line"' ${1+"$@"}'
}
run_check() {
  local name=$1
  shift
  local prog=$1 i
  if [[ "$prog" == env ]]; then
    for (( i = 2; i <= $#; i++ )); do [[ "${!i}" == *=* ]] || { prog="env ${!i}"; break; }; done
  fi
  local words=("$@")
  case "$prog" in
    python3) shift; "$PY" "$@" ;;
    "env python3") words[i-1]=$PY; "${words[@]}" ;;
    bash) "$@" ;;
    *) echo "$name: check.sh's run_check takes python3, env VAR=... python3 or bash, not $prog; not run"; return 1 ;;
  esac
}
# The read-only checks: the panels jobs first, panels-schematic and panels-cats (the slowest) ahead of the rest, then
# the others after the Layout Editor job below.
for pass in slow rest; do
  for line in "${STATIC_LINES[@]}"; do
    case "${line%% *}" in
      panels-schematic|panels-cats) [[ $pass == slow ]] || continue ;;
      panels-*) [[ $pass == rest ]] || continue ;;
      *) continue ;;
    esac
    later "${line%% *}" run_line "$line"
  done
done
# LOCAL_KINDS: the tests of how a script behaves. They are run by whoever changes the script, and by a check.sh run
# off CI, one job per file. CI runs none of them but the files `select_checks.py --kept` prints: the ones
# wiki/rulings.toml names as enforcers, and test_private_hosts.
LOCAL_KINDS=" unit-hosts unit-guards unit-jmri unit-jmri-scripts unit-mimic "
CI_KEPT=
if [[ -n "${CI:-}" ]]; then
  CI_KEPT=$'\n'"$("$PY" factory/ci/select_checks.py --kept)"$'\n' || { echo "STOP: factory/ci/select_checks.py --kept failed (its error is above); no check ran" >&2; exit 2; }
fi
# The longest jobs start first, none waiting behind the quick ones: the Layout Editor job, then the tiny jobs and the
# per-file jobs, the files in SLOW of each folder (10-20 s each) first.
SLOW=" test_panelpro_wrappers.py test_deploy_stage.py test_deploy_gates.py test_deploy_preflight.py test_redeploy_commit.py test_deploy_gates_ship.py test_main_panel_names_copies.py test_build_tables.py test_build_panels.py "
# The Layout Editor test files run as one job in one process: each builds the three-level candidate through
# test_build_layout_le.built(), cached per process, so three jobs solved the sheet three times side by side (5 minutes each).
LE_TESTS="test_build_layout_le test_le_cutover test_le_mast_parity"
slow_first() {
  local f
  for f in "$@"; do [[ "$SLOW" == *" ${f##*/} "* ]] && echo "$f"; done
  for f in "$@"; do [[ "$SLOW" == *" ${f##*/} "* ]] || echo "$f"; done
  return 0
}
# shellcheck disable=SC2086  # LE_TESTS is a list of module names, one word each
if [[ -z "${CI:-}" ]]; then
  unit "unit-guards layout-editor ($LE_TESTS)" env PYTHONPATH="factory/audit/tests${PYTHONPATH:+:$PYTHONPATH}" "$PY" -m unittest -b -q $LE_TESTS
fi
# One job per file of LOCAL_KINDS, and of the schematic and portal tests in SLOW or factory/ci/unit_solo.txt (over 1 s);
# the rest of a folder in its one "<kind> tiny" job, queued first. A BY_CLASS file
# runs one job per class (the deploy tests took 456 s per file in scratch repos, 94 s per class; unsharded CI keeps files).
BY_CLASS=" "
[[ -n "${CI:-}" && -z "$SHARD" ]] || BY_CLASS+=" test_deploy_gates.py test_deploy_gates_ship.py test_deploy_preflight.py "
SOLO=$'\n'"$(grep -v '^#' factory/ci/unit_solo.txt)"$'\n'
unit_files() {   # unit_files KIND DIR FILE...
  local kind=$1 d=$2 t f c own=() tiny=(); shift 2
  for t in "$@"; do
    f=${t##*/}
    [[ "$d" == factory/audit/tests && " $LE_TESTS " == *" ${f%.py} "* ]] && continue    # in the Layout Editor job above
    [[ -n "${CI:-}" && "$LOCAL_KINDS" == *" $kind "* && "$CI_KEPT" != *$'\n'"$t"$'\n'* ]] && continue
    if [[ "$BY_CLASS$SLOW" == *" $f "* || "$LOCAL_KINDS" == *" $kind "* || "$SOLO" == *$'\n'"$kind ${f%.py}"$'\n'* ]]; then own+=("$f"); else tiny+=("${f%.py}"); fi
  done
  if (( ${#tiny[@]} )); then
    unit "$kind tiny" "$PY" factory/ci/unit_batch.py ${TEST_SEED:+--seed "$TEST_SEED"} "$d" "${tiny[@]}"
  fi
  for f in ${own[@]+"${own[@]}"}; do
    if [[ "$BY_CLASS" == *" $f "* ]]; then
      classes="$("$PY" factory/audit/test_classes.py "$d/$f")" || { echo "--- $kind ${f%.py}: cannot list its test classes"; fail=1; continue; }
      for c in $classes; do
        unit "$kind $c" "$PY" -m unittest discover -b -q -s "$d" -p "$f" -k "$c."
      done
    else
      unit "$kind ${f%.py}" "$PY" -m unittest discover -b -q -s "$d" -p "$f"
    fi
  done
}
unit_files unit-portal www/scripts/tests $(slow_first www/scripts/tests/test*.py)
for line in "${STATIC_LINES[@]}"; do
  [[ "${line%% *}" == panels-* ]] && continue
  later "${line%% *}" run_line "$line"
done
JMRI_TESTS=jmri/layouts/hart/scripts/tests
unit_files unit-jmri "$JMRI_TESTS" $(slow_first "$JMRI_TESTS"/test*.py)
for d in "$JMRI_TESTS" tools/hosts/tests factory/audit/tests jmri/build/schematic/tests www/scripts/tests; do
  [[ -z "$(find "$d" -mindepth 2 -name 'test*.py' -print -quit)" ]] || { echo "--- $d: tests in a subfolder; give them their own job in check.sh"; fail=1; }
done
unit_files unit-hosts tools/hosts/tests $(slow_first tools/hosts/tests/test*.py)
unit_files unit-guards factory/audit/tests $(slow_first factory/audit/tests/test*.py)
unit_files unit-schematic jmri/build/schematic/tests $(slow_first jmri/build/schematic/tests/test*.py)
unit_files unit-guards factory/ci/tests factory/ci/tests/test*.py
unit_files unit-jmri-scripts jmri/scripts/tests jmri/scripts/tests/test*.py
unit_files unit-mimic tools/mqtt-mimic/tests tools/mqtt-mimic/tests/test*.py
unit_files unit-mimic tools/signal_twin/tests tools/signal_twin/tests/test*.py
unit_folder unit-cats cats/scripts/tests
unit_folder unit-wiring docs/wiring/scripts/tests
unit unit-hartlib "$PY" -m unittest discover -b -q -s tools/hartlib/tests
unit "unit-hartlib layout" "$PY" -m unittest discover -b -q -s tools/hartlib/src/hartlib/layout/tests
unit "unit-hartlib ops" "$PY" -m unittest discover -b -q -s ops/lib/hartops/tests
unit_folder unit-anyrail jmri/build/anyrail/tests
# Car cards, intake and publications. Uses ops/hart-ops/.venv when it exists; a checkout
# without it (a worktree) skips, CI installs ops/hart-ops/requirements-test.txt.
if [[ -n "${CI:-}" ]] || "$HOPS_PY" -c "import numpy, scipy, docx, pytesseract" 2>/dev/null; then
  unit unit-hart-ops "$HOPS_PY" -m unittest discover -b -q -s ops/hart-ops/tests
else
  later "unit-hart-ops skipped (no ops/hart-ops/.venv)" true
fi
# The portal build needs the gitignored photo mirrors (media/), which CI does not have. It is skipped only when
# factory/audit/portal_inputs.py exits 3 (this checkout changes no site input); a crash there runs it, and
# PORTAL_CHECK=1 runs it anyway. The website deploy always runs it, with its count comparison.
portal_why=""
if [[ -z "${CI:-}" && "${PORTAL_CHECK:-}" != 1 ]]; then
  portal_why="$("$PY" factory/audit/portal_inputs.py)"
  portal_rc=$?
fi
# The manifest's steps in no group (public-text, ruff, portal): each a job of its own. public-text runs on HOPS_PY
# (set at the top; it carries pypdf for the PDF part), which its line names as "$HOPS_PY".
for line in "${OWN_LINES[@]}"; do
  if [[ "${line%% *}" != portal ]]; then
    eval "later $line"
  elif [[ -n "${CI:-}" ]]; then
    later "portal skipped in CI" true
  elif [[ "${PORTAL_CHECK:-}" != 1 && "$portal_rc" -eq 3 ]]; then
    later "portal skipped: $portal_why (PORTAL_CHECK=1 runs it)" true
  else
    eval "later $line"
  fi
done
# CHECK_SHARD=I/N (.github/workflows/check.yml, one shard per runner): keep only shard I's share of the queued jobs,
# in queue order (factory/ci/shards.py pick: the panels jobs together on shard 1, the rest balanced by measured seconds; every
# job on exactly one shard). Unset, every queued job runs, as on the Mac, make remote and win_run.sh.
if [[ -n "$SHARD" ]] && (( ${#names[@]} > 0 )); then
  printf '%s\n' "${names[@]}" >"$JOBS/all-names"
  picked="$("$PY" factory/ci/shards.py pick "$SHARD" "$JOBS/all-names" --count "${#names[@]}")" ||
    { echo "STOP: factory/ci/shards.py pick $SHARD failed (its error is above); no check ran" >&2; exit 2; }
  keep_names=() keep_cmds=()
  for i in $picked; do
    if [[ ! "$i" =~ ^[0-9]+$ ]] || (( i >= ${#names[@]} )); then
      echo "STOP: factory/ci/shards.py pick printed \"$i\", not a queued job's place; no check ran" >&2; exit 2
    fi
    keep_names+=("${names[$i]}") keep_cmds+=("${cmds[$i]}")
  done
  echo "shard $SHARD: ${#keep_names[@]} of ${#names[@]} queued jobs"
  names=(${keep_names[@]+"${keep_names[@]}"})
  cmds=(${keep_cmds[@]+"${keep_cmds[@]}"})
fi
# CHECK_PLANNED_TO=<file>: the names this run keeps, one per line, which check.yml's `check` job holds the results against
if [[ -n "$PLANNED_TO" ]] && (( ${#names[@]} > 0 )) && ! printf '%s\n' "${names[@]}" >"$PLANNED_TO"; then
  echo "CHECK_PLANNED_TO=$PLANNED_TO: cannot write the planned names" >&2; exit 2
fi
if (( ${#names[@]} == 0 )); then
  echo "--- no job to run${CHECK_ONLY:+: CHECK_ONLY=$CHECK_ONLY matches none}"
  fail=1
fi
start_jobs
collect
# Each step-manifest job's run goes to the local timings log (factory/pipeline/step_timings.sh), not from CI;
# a helper that fails leaves one line in step-timings.err beside the log, and the run is unchanged.
[[ -n "${CI:-}" ]] || { if source factory/pipeline/step_timings.sh; then step_timings_jobs "$ROOT" "$JOBS" "$MANIFEST_JOBS" ${names[@]+"${names[@]}"}
  else printf '%s\tcheck\tsource factory/pipeline/step_timings.sh failed\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >>"$(hart_main_checkout "$ROOT")/.cache/hart/step-timings.err"; fi; } 2>/dev/null
if [[ "$fail" -eq 0 ]]; then echo "ALL PASSED"; else echo "FAILED"; fi
exit "$fail"
