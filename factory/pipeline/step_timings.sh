# shellcheck shell=bash
# Sourced by factory/check.sh, factory/ci/guards.sh, factory/ci/docs_checks.sh and jmri/build/schematic/build_panels.sh:
# one line per step run into the local timings log,
# step-timings.tsv in <main checkout>/.cache/hart (gitignored, so every worktree appends to one log; step_timings_home).
# HART_CACHE_DIR does not move the log: a run with a temporary cache folder still writes to the one log.
# Each line, tab-separated:
#   iso_time  runner  step  seconds  result  mode  worktree  [via  tests  load  detail  cpu]
# via (check lines only) is where the run came from: ready, static or check.sh (CHECK_VIA). tests and load are empty
# here (make ready's rows fill them, factory/pipeline/timing_rows.py), detail is host=mac, host=windows or host=cloud,
# the machine that ran the step (step_timings_host); when it is none of those the line ends at via, as before.
# cpu (panels lines only) is the CPU seconds of the step's commands, as timing_rows.py writes it (step_timings_cpu).
# runner is panels or check, step the manifest step's name (check.sh's job name: panels-<step> for the panels jobs),
# result ok, failed or skipped (a step that printed SKIPPED), mode cold (the schematic cache off, missing or
# empty when the run started; step_timings_cache_mode), warm or empty, worktree the checkout folder's name (hart for the main checkout, the topic for a worktree).
# HART_STEP_TIMINGS_LOG names another log (spaces trimmed, a leading ~ expanded); set and
# empty or spaces, nothing is written (tests that run a runner on stubs).
# Nothing here can fail a run or change its output: a log that cannot be made or written is left alone, and the
# failure goes as one line (iso_time  runner  what failed) into step-timings.err beside the default log,
# once per run; when even that cannot be written, nowhere. Each runner writes that line itself when this file
# does not source.

_STEP_TIMINGS_GUARD="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../tools/hosts" 2>/dev/null && pwd)/profile_tables_guard.sh"
# shellcheck source=../../tools/hosts/profile_tables_guard.sh
type hart_cache_dir >/dev/null 2>&1 || source "$_STEP_TIMINGS_GUARD" 2>/dev/null || true

# step_timings_home ROOT NAME: <main checkout of ROOT>/.cache/hart/NAME, the timings log's folder whatever HART_CACHE_DIR
# says (hart_cache_dir follows HART_CACHE_DIR, and a temporary one is deleted with the rows in it).
step_timings_home() {
  local main
  main="$(hart_main_checkout "$1" 2>/dev/null)" && [[ -n "$main" ]] || return 1
  echo "$main/.cache/hart/$2"
}

# step_timings_err WHAT: one line into step-timings.err beside the default log of STEP_TIMINGS_ROOT, the first time in a
# run; silent when it cannot be written.
step_timings_err() {
  [[ -z "${STEP_TIMINGS_ERRED:-}" ]] || return 0
  STEP_TIMINGS_ERRED=1
  local err
  err="$(step_timings_home "${STEP_TIMINGS_ROOT:-.}" step-timings.err)" || return 0
  { mkdir -p "$(dirname "$err")" && printf '%s\t%s\t%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
      "${STEP_TIMINGS_RUNNER:-}" "$1" >>"$err"; } 2>/dev/null
  return 0
}

# step_timings_host: mac, windows (WSL on the Windows box, or Windows itself) or cloud (a Claude Code cloud session,
# which sets CLAUDE_CODE_REMOTE=true); nothing when it is none of those. HART_TIMINGS_HOST, when set, names it instead
# (mac, windows or cloud; any other value is none). timing_rows.host() is the same rule.
step_timings_host() {
  if [[ -n "${HART_TIMINGS_HOST+set}" ]]; then
    case "$(printf '%s' "$HART_TIMINGS_HOST" | tr -d '[:space:]')" in
      mac | windows | cloud) printf '%s\n' "$HART_TIMINGS_HOST" | tr -d '[:space:]' ;;
    esac
    return 0
  fi
  case "$(printf '%s' "${CLAUDE_CODE_REMOTE:-}" | tr -d '[:space:]' | tr '[:upper:]' '[:lower:]')" in
    "" | 0 | false) ;;
    *) echo cloud; return 0 ;;
  esac
  if [[ -n "${WSL_DISTRO_NAME:-}" ]] || grep -qi microsoft /proc/sys/kernel/osrelease 2>/dev/null; then
    echo windows
    return 0
  fi
  case "$(uname -s 2>/dev/null)" in
    Darwin) echo mac ;;
    MINGW* | MSYS* | CYGWIN*) echo windows ;;
  esac
  return 0
}

# step_timings_open ROOT RUNNER: set STEP_TIMINGS_LOG to the log for checkout ROOT, or to "" when it is off or its
# folder cannot be made (an .err line says which).
step_timings_open() {
  STEP_TIMINGS_ROOT=$1 STEP_TIMINGS_RUNNER=$2
  STEP_TIMINGS_WORKTREE="$(basename "$(cd "$1" 2>/dev/null && pwd)" 2>/dev/null)"
  STEP_TIMINGS_HOST="$(step_timings_host 2>/dev/null)"
  if [[ -n "${HART_STEP_TIMINGS_LOG+set}" ]]; then
    STEP_TIMINGS_LOG="${HART_STEP_TIMINGS_LOG#"${HART_STEP_TIMINGS_LOG%%[![:space:]]*}"}"
    STEP_TIMINGS_LOG="${STEP_TIMINGS_LOG%"${STEP_TIMINGS_LOG##*[![:space:]]}"}"
    case "$STEP_TIMINGS_LOG" in
      "~") STEP_TIMINGS_LOG="$HOME" ;;
      "~/"*) STEP_TIMINGS_LOG="$HOME/${STEP_TIMINGS_LOG#\~/}" ;;
    esac
  elif ! STEP_TIMINGS_LOG="$(step_timings_home "$1" step-timings.tsv)"; then
    STEP_TIMINGS_LOG=""
    step_timings_err "step_timings_home failed (tools/hosts/profile_tables_guard.sh not loaded?)"
  fi
  if [[ -n "$STEP_TIMINGS_LOG" ]] && ! mkdir -p "$(dirname "$STEP_TIMINGS_LOG")" 2>/dev/null; then
    step_timings_err "cannot make the log's folder $(dirname "$STEP_TIMINGS_LOG")"
    STEP_TIMINGS_LOG=""
  fi
  [[ -z "$STEP_TIMINGS_LOG" ]] || step_timings_rotate "$STEP_TIMINGS_LOG"
  return 0
}

# step_timings_rotate LOG: drop the lines older than 30 days. Runs only when the first line is older than 31 days
# (lines are in time order), so a log is rewritten at most once a day. Any failure leaves the log as it was.
step_timings_rotate() {
  local first cutoff
  [[ -f "$1" ]] || return 0
  first="$(head -n 1 "$1" 2>/dev/null | cut -c1-10)"
  [[ "$first" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || return 0
  [[ "$first" < "$(date -u -v-31d +%Y-%m-%d 2>/dev/null || date -u -d '31 days ago' +%Y-%m-%d 2>/dev/null)" ]] || return 0
  cutoff="$(date -u -v-30d +%Y-%m-%d 2>/dev/null || date -u -d '30 days ago' +%Y-%m-%d 2>/dev/null)" || return 0
  [[ -n "$cutoff" ]] || return 0
  { awk -v c="$cutoff" 'substr($0, 1, 10) >= c' "$1" >"$1.tmp.$$" && mv "$1.tmp.$$" "$1"; } 2>/dev/null ||
    rm -f "$1.tmp.$$" 2>/dev/null
  return 0
}

# step_timings_mode CACHE: "cold" when the schematic cache folder CACHE is off (empty), missing or empty, else "warm".
step_timings_mode() {
  if [[ -z "$1" || ! -d "$1" || -z "$(find "$1" -mindepth 1 -print -quit 2>/dev/null)" ]]; then
    echo cold
  else
    echo warm
  fi
}

# step_timings_cache_mode ROOT: step_timings_mode of the schematic cache folder the builds of checkout ROOT use:
# SCHEMATIC_CACHE when set (set and empty is off, so cold), else hart_cache_dir ROOT schematic (build_panels.sh's
# rule). A runner calls it as it starts, before its steps can fill the folder.
step_timings_cache_mode() {
  if [[ -n "${SCHEMATIC_CACHE+set}" ]]; then
    step_timings_mode "$SCHEMATIC_CACHE"
  else
    step_timings_mode "$(hart_cache_dir "$1" schematic 2>/dev/null)"
  fi
}

# step_timings_cpu: set STEP_TIMINGS_CPU to the user plus system seconds of the commands this shell has run and waited for,
# or to "" when they cannot be read; a step's CPU is the difference. `times` goes through a file because a $(...) is a
# subshell with no children of its own.
step_timings_cpu() {
  local f
  STEP_TIMINGS_CPU=""
  [[ -n "${STEP_TIMINGS_LOG:-}" ]] && f="$(mktemp 2>/dev/null)" || return 0
  { times >"$f" && STEP_TIMINGS_CPU="$(LC_ALL=C awk 'NR == 2 { gsub(",", "."); split($1, u, /[ms]/); split($2, s, /[ms]/)
    printf "%.3f", (u[1] + s[1]) * 60 + u[2] + s[2] }' "$f")"; } 2>/dev/null
  rm -f "$f"
  return 0
}

# step_timings_cpu_since BEFORE: set STEP_TIMINGS_CPU to the CPU seconds since BEFORE, an earlier STEP_TIMINGS_CPU, to
# one decimal; "" when either is missing.
step_timings_cpu_since() {
  step_timings_cpu
  [[ -n "$1" && -n "$STEP_TIMINGS_CPU" ]] || { STEP_TIMINGS_CPU=""; return 0; }
  STEP_TIMINGS_CPU="$(LC_ALL=C awk -v a="$1" -v b="$STEP_TIMINGS_CPU" 'BEGIN { printf "%.1f", (b > a ? b - a : 0) }' 2>/dev/null)"
  return 0
}

# step_timing RUNNER STEP SECONDS RESULT MODE [VIA [CPU]]: append one line, stamped STEP_TIMINGS_NOW when set (one time for a
# batch), else now. Any failure is ignored.
step_timing() {
  [[ -n "${STEP_TIMINGS_LOG:-}" ]] || return 0
  local now="${STEP_TIMINGS_NOW:-}"
  [[ -n "$now" ]] || now="$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null)" || return 0
  local via="${6:+$'\t'$6}"   # an eighth column, set by step_timings_jobs only
  # columns 9 and 10 (tests, load) empty, then the detail host=...
  [[ -z "${STEP_TIMINGS_HOST:-}" ]] || via=$'\t'"${6:-}"$'\t\t\thost='"$STEP_TIMINGS_HOST"
  if [[ -n "${7:-}" ]]; then   # column 12, after an empty detail when there is no host
    [[ -n "${STEP_TIMINGS_HOST:-}" ]] || via=$'\t'"${6:-}"$'\t\t\t'
    via+=$'\t'"$7"
  fi
  { printf '%s\t%s\t%s\t%s\t%s\t%s\t%s%s\n' "$now" "$1" "$2" "$3" "$4" "$5" "${STEP_TIMINGS_WORKTREE:-}" "$via" \
      >>"$STEP_TIMINGS_LOG"; } 2>/dev/null ||
    step_timings_err "cannot append to $STEP_TIMINGS_LOG"
  return 0
}

# step_timings_jobs ROOT JOBS MANIFEST_JOBS NAME...: check.sh's lines, after its jobs are collected. NAME are its queued
# jobs in order; job i left $JOBS/i.rc, $JOBS/i.time and $JOBS/i.log (a job that printed SKIPPED, as collect counts
# it, is logged skipped). Only the jobs named in MANIFEST_JOBS (space-separated,
# with a space at each end) are logged, all with the time the run ends. mode is STEP_TIMINGS_START_MODE, which
# check.sh sets from step_timings_cache_mode as it starts; when that is empty, the cache's state now.
step_timings_jobs() {
  local root=$1 jobs=$2 manifest=$3 mode i=0 name res secs
  shift 3
  step_timings_open "$root" check
  [[ -n "$STEP_TIMINGS_LOG" ]] || return 0
  mode="${STEP_TIMINGS_START_MODE:-$(step_timings_cache_mode "$root")}"
  STEP_TIMINGS_NOW="$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null)" || return 0
  for name in "$@"; do
    if [[ "$manifest" == *" $name "* ]]; then
      res=failed
      [[ "$(cat "$jobs/$i.rc" 2>/dev/null)" == 0 ]] && res=ok
      [[ "$res" == ok ]] && grep -q SKIPPED "$jobs/$i.log" 2>/dev/null && res=skipped
      secs="$(cat "$jobs/$i.time" 2>/dev/null)" || secs=""
      step_timing check "$name" "$secs" "$res" "$mode" "${CHECK_VIA:-check.sh}"
    fi
    i=$((i + 1))
  done
  STEP_TIMINGS_NOW=""
  return 0
}
