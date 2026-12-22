# shellcheck shell=bash
# Sourced by the deploy scripts (tools/hosts/sync_hart_package.sh, gate.sh, ship_pi.sh and ship_win.sh in this folder,
# www/scripts/deploy_hartrailroad.sh): one step-timings row per deploy phase, written by step_timing
# (factory/pipeline/step_timings.sh) into the shared log, or the log HART_STEP_TIMINGS_LOG names.
#
# A phase row is "<runner> <phase> <seconds> ok|failed": runner deploy-layout (the Pi and Windows deploy) or deploy-site
# (the website), the names factory/ci/job_timings.toml gives the two jobs. The whole deploy's row is runner deploy, step
# pi, win, pi-win or site: factory/agent/flow_rows.py writes it from events.py once a copy to a host started, and
# deploy_whole below writes it for a run that stopped before that (always failed) or installed on the Mac alone (mac).
# Rows are written only in a run that took the deploy lock (the entry point exports HART_DEPLOY_TIMED=1, so the steps
# it runs write theirs too), never in a dry run, a check or a staging run, and never while HART_EVENTS_DIR=off (a unit
# run, where flow_rows.py writes no deploy rows either). Nothing here can fail a deploy or change its output.
#
# Use: deploy_timing_init ROOT RUNNER once; deploy_phase NAME as each phase starts (the phase before it ends ok); the
# EXIT trap calls deploy_phase_end with the exit code first, so the phase a failure stopped in is the failed row.

_DEPLOY_TIMING_SH="$(dirname "${BASH_SOURCE[0]}")/../../../factory/pipeline/step_timings.sh"
# why: step_timings.sh sources tools/hosts/profile_tables_guard.sh when hart_cache_dir is not defined, and bash 3.2
# why: ends the whole script when a sourced file is missing; without that file, hart_cache_dir finds no log (rows go
# why: only to a log HART_STEP_TIMINGS_LOG names)
if ! declare -F hart_cache_dir >/dev/null && [[ ! -f "$(dirname "${BASH_SOURCE[0]}")/../profile_tables_guard.sh" ]]; then
  hart_cache_dir() { return 1; }
fi
# shellcheck source=../../../factory/pipeline/step_timings.sh
[[ ! -f "$_DEPLOY_TIMING_SH" ]] || source "$_DEPLOY_TIMING_SH" 2>/dev/null || true
DEPLOY_TIMING_ROOT=""
DEPLOY_TIMING_RUNNER=""
DEPLOY_TIMING_OPEN=0
DEPLOY_PHASE=""
DEPLOY_PHASE_AT=0

# deploy_timing_init ROOT RUNNER: the checkout the rows are for and their runner (deploy-layout or deploy-site).
deploy_timing_init() {
  DEPLOY_TIMING_ROOT=$1 DEPLOY_TIMING_RUNNER=$2
}

# deploy_timing_on: 0 when this run writes rows; the log is opened at the first row.
deploy_timing_on() {
  [[ "${HART_DEPLOY_TIMED:-0}" == 1 && "${HART_EVENTS_DIR:-}" != off && -n "$DEPLOY_TIMING_RUNNER" ]] || return 1
  declare -F step_timing >/dev/null || return 1
  if [[ "$DEPLOY_TIMING_OPEN" -eq 0 ]]; then
    DEPLOY_TIMING_OPEN=1
    step_timings_open "$DEPLOY_TIMING_ROOT" "$DEPLOY_TIMING_RUNNER" 2>/dev/null || STEP_TIMINGS_LOG=""
  fi
  [[ -n "${STEP_TIMINGS_LOG:-}" ]]
}

# deploy_row RUNNER STEP SECONDS CODE: one row, ok when CODE is 0, else failed.
deploy_row() {
  deploy_timing_on || return 0
  local result=failed
  [[ "$4" != 0 ]] || result=ok
  step_timing "$1" "$2" "$3" "$result" "" 2>/dev/null || true
  return 0
}

# deploy_phase NAME: the phase running now ends ok, and NAME starts.
deploy_phase() {
  deploy_phase_end 0
  DEPLOY_PHASE=$1
  DEPLOY_PHASE_AT=$SECONDS
  return 0
}

# deploy_phase_end CODE: the phase running now, if any, ends: ok when CODE is 0, else failed.
deploy_phase_end() {
  [[ -n "$DEPLOY_PHASE" ]] || return 0
  local name=$DEPLOY_PHASE
  DEPLOY_PHASE=""
  deploy_row "$DEPLOY_TIMING_RUNNER" "$name" $((SECONDS - DEPLOY_PHASE_AT)) "${1:-1}"
}

# deploy_whole STEP CODE: the whole deploy's row (runner deploy) for a run flow_rows.py writes none for; its seconds
# are this script's own (bash's SECONDS), from before the deploy lock was taken.
deploy_whole() {
  deploy_row deploy "$1" "$SECONDS" "$2"
}
