# Sourced by factory/ci/guards.sh and factory/check.sh: a passing job's "NOTICE: " lines (check_mypy.py: a ratchet's rise) are
# warnings in GitHub Actions and never a failure.
#   notice_warnings NAME LOG   in GitHub Actions, one ::warning per "NOTICE: " line of LOG, at most 10. Each message is
#                              escaped, so no line of the log becomes a workflow command
NOTICE_MAX=10
notice_warnings() {
  [[ "${GITHUB_ACTIONS:-}" == true ]] || return 0
  local name=$1 log=$2 line n=0
  while IFS= read -r line || [[ -n "$line" ]]; do
    [[ "$line" == "NOTICE: "* ]] || continue
    line="${line//%/%25}"
    line="${line//$'\r'/%0D}"
    echo "::warning title=$name (notice, does not block)::$line"
    n=$((n + 1))
    (( n < NOTICE_MAX )) || break
  done <"$log"
}
