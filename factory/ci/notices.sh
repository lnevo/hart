# Sourced by factory/ci/guards.sh and factory/check.sh: a ratchet's findings are notices, not failures (owner 12-20 Q5).
# A notice step is a step of factory/pipeline/checks.toml with notice = true (`manifest.py notices` lists them).
#   is_notice NAMES NAME RC LOG   true when NAME is in NAMES (" a b "), RC is 1 and LOG holds no Python traceback
#                                 and no failed hartlib start; exit 2 or more, or a crash, still fails (a guard fails
#                                 closed). The notice steps exit 2 on their own errors
#   notice_warnings NAME LOG ALL  in GitHub Actions, one ::warning per finding: ALL=1 the log's first lines (a notice
#                                 step), else its "NOTICE: " lines (check_mypy.py, check_boundaries.py); at most 10.
#                                 Each message is escaped, so no line of the log becomes a workflow command
NOTICE_MAX=10
is_notice() {
  [[ "$1" == *" $2 "* && "$3" == 1 ]] || return 1
  [[ -r "$4" ]] || return 1
  ! grep -qE '^Traceback \(most recent call last\):|^no tools/hartlib/src above ' "$4"
}
notice_warnings() {
  [[ "${GITHUB_ACTIONS:-}" == true ]] || return 0
  local name=$1 log=$2 all=$3 line n=0
  while IFS= read -r line || [[ -n "$line" ]]; do
    [[ -n "${line//[[:space:]]/}" ]] || continue
    [[ "$all" == 1 || "$line" == "NOTICE: "* ]] || continue
    line="${line//%/%25}"
    line="${line//$'\r'/%0D}"
    echo "::warning title=$name (notice, does not block)::$line"
    n=$((n + 1))
    (( n < NOTICE_MAX )) || break
  done <"$log"
}
