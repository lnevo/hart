#!/usr/bin/env bash
# The AI dispatcher on the desk radio (wiki/projects/ai-dispatcher.md). It reads the layout over MQTT and sends nothing.
# Usage: dispatcher.sh setup | run [args] | dry-run [args]
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
venv="${HOME}/.local/share/hart/dispatcher/.venv"

case "${1:-}" in
  setup)
    command -v mosquitto_sub >/dev/null || { echo "mosquitto_sub not found: brew install mosquitto" >&2; exit 1; }
    [[ -x "${venv}/bin/python" ]] || python3 -m venv "${venv}"
    "${venv}/bin/pip" install -q -r "${here}/requirements.txt"
    ;;
  run)
    shift
    exec "${venv}/bin/python" -I "${here}/dispatcher.py" "$@"
    ;;
  dry-run)
    shift
    exec "${venv}/bin/python" -I "${here}/dispatcher.py" --dry-run "$@"
    ;;
  *)
    echo "usage: $0 setup | run [args] | dry-run [args]" >&2
    exit 2
    ;;
esac
