#!/usr/bin/env bash
# The guards: the cheap static checks of factory/pipeline/checks.toml (the ratchets, which only give notices, the
# name and data-file rules, the agent docs, the rulings), each a few seconds on a bare Python. One list for the
# places they run: CI's `guards` job (.github/workflows/check.yml), which cancels the run when one fails,
# factory/check.sh, which runs them before its job pool and stops on a failure (CHECK_GUARDS, there), and make land
# on the merged tree when no guards run passed on that tree (factory/agent/land_conflict.py). Seconds, habits
# being the longest: the Mac (M-series, warm) habits 9, the rest 0-2, 11 wall side by side; the WSL box (make remote)
# habits 23; one 4-CPU GitHub runner (factory/ci/shard_weights.tsv) habits 13, the rest 0-2. mypy (13 s on the runner,
# 17 s cold on the Mac) and public-text (16 s) stay check.sh pool jobs.
# Off CI a guard that passed on this same tree is not run again ("<name>: current, skipped"). Its key: HEAD, the
# ratchets' base (CHECK_BASE, else the merge base with origin/main), HART_PR_BODY (agent-docs reads it), the
# uncommitted and untracked files' bytes, the submodule pins, PY's version, this file and the guard's line. Passes are files under HART_CACHE_DIR, else
# <main checkout>/.cache/hart, in guards/. CI (CI set) and GUARD_STAMPS=0 run every guard.
#   bash factory/ci/guards.sh           run every guard side by side; print each one's log in list order
#   bash factory/ci/guards.sh --names [HOW]
#                                     the guards' names, one per line, for check.sh's CHECK_GUARDS=HOW: first (the
#                                     default), go-on and elsewhere print them; pool prints none (they are its jobs);
#                                     any other HOW exits 2
# Each name must be a step of the manifest (factory/pipeline/manifest.py jobs check --group static or --ungrouped);
# one that is not stops the run with exit 2 before any guard runs. The exit is 1 when any guard failed.
# A guard's heading is check.sh's: "--- <name> (Ns)" or "--- <name> FAILED (Ns)", or "--- <name> NOTICE (Ns)" for a
# notice step (a ratchet, `manifest.py notices`) that exited 1: its findings print, in CI as warnings, and it does not
# fail the run (owner 12-20 Q5; factory/ci/notices.sh).
set -uo pipefail
GUARDS=(ruff py-sizes habits name-copies data-readers boundaries agent-docs rulings tracked-policy retired-paths docs-index hand-tables colour-literals action-pins)
# CHECK_ONLY=<regex> (check.sh's, the light path's) keeps the guards whose name it matches, for both modes.
if [[ -n "${CHECK_ONLY:-}" ]]; then
  only=()
  for name in "${GUARDS[@]}"; do [[ ! "$name" =~ $CHECK_ONLY ]] || only+=("$name"); done
  GUARDS=(${only[@]+"${only[@]}"})
fi
if [[ "${1:-}" == --names ]]; then
  case "${2:-first}" in
    first|go-on|elsewhere) (( ${#GUARDS[@]} == 0 )) || printf '%s\n' "${GUARDS[@]}" ;;
    pool) ;;
    *) echo "CHECK_GUARDS=$2: it is first, go-on, elsewhere or pool" >&2; exit 2 ;;
  esac
  exit 0
fi
(( ${#GUARDS[@]} > 0 )) || exit 0     # CHECK_ONLY matches none: nothing to run
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT" || exit 2
HOPS_PY="${HOPS_PY:-python3}"
source "$ROOT/tools/env/repo_python.sh"   # why: sets PY, the Python repo scripts run on (python3 on PATH can be another)
source "$ROOT/factory/ci/notices.sh" || { echo "STOP: factory/ci/notices.sh did not load; no guard ran"; exit 2; }
if ! NOTICES=" $("$PY" factory/pipeline/manifest.py notices | paste -sd' ' -) "; then
  echo "STOP: factory/pipeline/manifest.py notices failed (its error is above); no guard ran"
  exit 2
fi
lines=""
for which in "--group static" --ungrouped; do
  # shellcheck disable=SC2086  # two words on purpose
  if ! out="$("$PY" factory/pipeline/manifest.py jobs check $which)"; then
    echo "STOP: factory/pipeline/manifest.py jobs check $which failed (its error is above); no guard ran"
    exit 2
  fi
  lines+="$out"$'\n'
done
picked=()
for name in "${GUARDS[@]}"; do
  line="$(grep -m 1 "^$name " <<<"$lines")"
  if [[ -z "$line" ]]; then
    echo "STOP: guard $name is no step of factory/pipeline/checks.toml (manifest.py jobs check); no guard ran"
    exit 2
  fi
  # parsed in a subshell first: a line that will not parse, eval'd here, leaves bash 3.2 unable to read the rest
  if ! ( eval "set -- $line" ); then
    echo "STOP: the manifest line of guard $name will not parse: $line; no guard ran"
    exit 2
  fi
  picked+=("$line")
done
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
STAMPS="" tree=""
if [[ -z "${CI:-}" && "${GUARD_STAMPS:-1}" == 1 ]] && common="$(git rev-parse --path-format=absolute --git-common-dir)" \
    && base="$(git rev-parse -q --verify "${CHECK_BASE:-$(git merge-base HEAD origin/main)}^{commit}")" \
    && tree="$( { git rev-parse HEAD; echo "$base"; printf '%s\n' "${HART_PR_BODY:-}" | shasum
                  git diff HEAD --binary; git submodule status; "$PY" --version
                  git ls-files -z -o --exclude-standard | xargs -0 shasum --; cat "$0"; } | shasum | cut -c1-40)"; then
  STAMPS="${HART_CACHE_DIR:-$(dirname "$common")/.cache/hart}/guards"
  mkdir -p "$STAMPS" 2>/dev/null && find "$STAMPS" -type f -mtime +7 -delete 2>/dev/null || STAMPS=""
fi
stamp() { printf '%s\n%s\n' "$tree" "$1" | shasum | cut -c1-40; }   # stamp LINE: the guard's key on this tree
run_guard() {   # run_guard I NAME WORD...: guard I's command, its log, exit code and seconds into $OUT
  local i=$1 start=$SECONDS rc=0
  shift 2
  [[ "$1" != python3 ]] || set -- "$PY" "${@:2}"   # a line's python3 runs on PY, as check.sh's run_check does
  "$@" >"$OUT/$i.log" 2>&1 </dev/null || rc=$?
  echo "$((SECONDS - start))" >"$OUT/$i.time"
  echo "$rc" >"$OUT/$i.rc"
}
# Off CI the guards' rows go to the local timings log (below); their mode is the schematic cache's state before any
# guard runs (step_timings_cache_mode), or the one check.sh passes in (make static's own mode).
TIMED=0
if [[ -z "${CI:-}" ]] && source factory/pipeline/step_timings.sh 2>/dev/null; then
  TIMED=1
  mode="${STEP_TIMINGS_START_MODE:-$(step_timings_cache_mode "$ROOT")}"
fi
skipped=0
for i in "${!picked[@]}"; do
  if [[ -n "$STAMPS" && -e "$STAMPS/$(stamp "${picked[$i]}")" ]]; then
    echo "${GUARDS[$i]}: current, skipped (it passed on this same tree; GUARD_STAMPS=0 runs it)" >"$OUT/$i.log"
    echo 0 >"$OUT/$i.time"
    echo 0 >"$OUT/$i.rc"
    skipped=$((skipped + 1))
    continue
  fi
  eval "run_guard $i ${picked[$i]}" &
done
wait
# In GitHub Actions a log is printed between ::stop-commands:: and its resume line, so no line of it is a command.
stop=""
if [[ "${GITHUB_ACTIONS:-}" == true ]]; then
  stop="$("$PY" -c 'import secrets; print(secrets.token_hex(16))' 2>/dev/null)" || stop="hart$RANDOM$RANDOM$$"
fi
failed=() noticed=()
for i in "${!picked[@]}"; do
  name="${GUARDS[$i]}"
  t="$(cat "$OUT/$i.time" 2>/dev/null)" || t="?"
  rc="$(cat "$OUT/$i.rc" 2>/dev/null)" || rc=missing  # why: a killed guard wrote no rc; is_notice takes only 1, so it fails closed
  whole=0
  if [[ "$rc" == 0 ]]; then
    echo "--- $name (${t}s)"
    [[ -z "$STAMPS" ]] || : >"$STAMPS/$(stamp "${picked[$i]}")"
  elif is_notice "$NOTICES" "$name" "$rc" "$OUT/$i.log"; then
    echo "--- $name NOTICE (${t}s)"   # no stamp: the notice shows again on the next run
    noticed+=("$name")
    whole=1 rc=0
  else
    echo "--- $name FAILED (${t}s)"
    failed+=("$name")
  fi
  [[ -z "$stop" ]] || echo "::stop-commands::$stop"
  cat "$OUT/$i.log" 2>/dev/null
  [[ -z "$(tail -c 1 "$OUT/$i.log" 2>/dev/null)" ]] || echo
  [[ -z "$stop" ]] || echo "::$stop::"
  [[ -z "$stop" || "$rc" != 0 ]] || notice_warnings "$name" "$OUT/$i.log" "$whole"
  [[ -z "$stop" || "$rc" == 0 ]] || echo "::error title=guard $name failed::its log is under \"--- $name FAILED\""
done
# Off CI each guard's run goes to the local timings log (factory/pipeline/step_timings.sh), as check.sh's jobs do: ok,
# failed, or skipped when its stamp held. Nothing here changes the run.
if (( TIMED )); then
  step_timings_open "$ROOT" check
  for i in "${!picked[@]}"; do
    res=failed
    [[ "$(cat "$OUT/$i.rc" 2>/dev/null)" == 0 || " ${noticed[*]-} " == *" ${GUARDS[$i]} "* ]] && res=ok
    [[ "$res" == ok ]] && grep -q "^${GUARDS[$i]}: current, skipped" "$OUT/$i.log" 2>/dev/null && res=skipped
    step_timing check "${GUARDS[$i]}" "$(cat "$OUT/$i.time" 2>/dev/null)" "$res" "$mode"
  done
fi
if (( ${#failed[@]} > 0 )); then
  echo "guards FAILED: ${failed[*]}"
  exit 1
fi
echo "guards passed: ${GUARDS[*]}${STAMPS:+ ($skipped current, skipped)}${noticed[*]:+; notices (do not block): ${noticed[*]}}"
