# Sourced by the shell tools that start repo Python: sets PY, the Python they run it on.
#   source "$ROOT/tools/env/repo_python.sh"
# PY set in the environment (make exports it, factory/check.sh sets it) is kept. Otherwise, with <v> from the
# checkout's .python-version (digits and dots only): the repo venv HART_VENV, default ~/.cache/hart/venv-<v>, the
# Makefile's first choice; then python<v> on PATH; then python3. Works in bash 3.2.

if [[ -z "${PY:-}" ]]; then
  _hart_py_root="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/../.." && pwd)"
  _hart_py_v=""
  if [[ -f "$_hart_py_root/.python-version" ]]; then
    IFS= read -r _hart_py_v <"$_hart_py_root/.python-version" || :
  fi
  [[ "$_hart_py_v" =~ ^3\.[0-9][0-9.]*$ ]] || _hart_py_v=""
  if [[ -n "$_hart_py_v" ]]; then
    _hart_py_venv="${HART_VENV:-${HOME:-/nonexistent}/.cache/hart/venv-$_hart_py_v}/bin/python"
    if [[ -x "$_hart_py_venv" ]]; then
      PY="$_hart_py_venv"
    elif command -v "python$_hart_py_v" >/dev/null 2>&1; then
      PY="python$_hart_py_v"
    fi
  fi
  PY="${PY:-python3}"
  unset _hart_py_root _hart_py_v _hart_py_venv
fi
