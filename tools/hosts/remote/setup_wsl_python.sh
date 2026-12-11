#!/usr/bin/env bash
# Put the repo's Python (the version in .python-version) and its venv into the Windows box's WSL, the Python
# that make remote and win_run.sh runs find there (tools/AGENTS.md). Run it in a WSL checkout, as the user, no sudo:
#
#   tools/hosts/win_run.sh -- tools/hosts/remote/setup_wsl_python.sh        # from the Mac
#   tools/hosts/remote/setup_wsl_python.sh [VERSION]                         # inside WSL
#
# VERSION defaults to the checkout's .python-version. Safe to run again: it installs the interpreter only when
# missing, then runs make venv, which brings ~/.cache/hart/venv-<version> up to requirements.txt and the ruff and
# mypy pins. ~/hart/.venv (the old Python) is not touched.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
version="${1:-$(tr -d '[:space:]' <"$ROOT/.python-version")}"
[[ "$version" =~ ^3\.[0-9]+$ ]] || { echo "setup_wsl_python.sh: '$version' is not a version such as 3.15" >&2; exit 2; }
# why: a non-interactive ssh shell reads no profile, so uv's folder is put on PATH here
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null 2>&1 || { echo "setup_wsl_python.sh: uv is not installed in WSL" >&2; exit 1; }
if ! command -v "python$version" >/dev/null 2>&1; then
  # why: uv links python<version> into ~/.local/bin, which win_run.sh puts on PATH
  uv python install "$version"
  command -v "python$version" >/dev/null 2>&1 || { echo "setup_wsl_python.sh: uv did not put python$version on PATH ($HOME/.local/bin)" >&2; exit 1; }
fi
"python$version" --version
cd "$ROOT"
make venv
