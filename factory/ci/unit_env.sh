# Sourced by factory/check.sh and factory/ci/docs_checks.sh, so both read factory/ci/unit_env.py the same way.
# unit_env_load WHAT: sets the strings unit_cleared, unit_defaults and unit_forced (needs $PY); each NAME=value line is
# checked. On a problem prints STOP, ending "no WHAT ran", and returns 2.
unit_env_load() {
  local what=$1 v kind lines
  if ! unit_cleared="$("$PY" factory/ci/unit_env.py)" || [[ -z "${unit_cleared//[[:space:]]/}" ]]; then
    echo "STOP: factory/ci/unit_env.py listed no variable (its error is above); no $what ran"
    return 2
  fi
  if ! unit_defaults="$("$PY" factory/ci/unit_env.py --defaults)" || [[ -z "${unit_defaults//[[:space:]]/}" ]]; then
    echo "STOP: factory/ci/unit_env.py --defaults listed no variable (its error is above); no $what ran"
    return 2
  fi
  if ! unit_forced="$("$PY" factory/ci/unit_env.py --forced)" || [[ "$unit_forced" != *=* ]]; then
    echo "STOP: factory/ci/unit_env.py --forced listed no NAME=value; no $what ran"
    return 2
  fi
  for kind in defaults forced; do
    lines=unit_$kind
    while IFS= read -r v; do
      if [[ "$v" != *=* || ! "${v%%=*}" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
        echo "STOP: factory/ci/unit_env.py --$kind printed '$v', not NAME=value; no $what ran"
        return 2
      fi
    done <<<"${!lines}"
  done
}
