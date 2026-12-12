#!/usr/bin/env bash
# The remote dispatcher's Mumble server on the Mac (wiki/projects/remote-dispatch.md).
# Usage: mumble.sh up | down | status | password | setup | bridge [args] | mute | unmute
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
env_file="${HOME}/.config/hart/mumble.env"
compose=(docker compose -f "${here}/compose.yml")
venv="${HOME}/.local/share/hart/mumble-bridge/.venv"
mute_file="${HOME}/.config/hart/mumble-mute"

make_env() {
  [[ -f "${env_file}" ]] && return
  mkdir -p "$(dirname "${env_file}")"
  umask 077
  {
    echo "MUMBLE_CONFIG_SERVERPASSWORD=$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-16)"
    echo "MUMBLE_SUPERUSER_PASSWORD=$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-24)"
  } >"${env_file}"
  echo "made ${env_file} (owner-only); the server password goes to dispatchers with their VPN invite"
}

case "${1:-status}" in
  up)
    make_env
    "${compose[@]}" up -d
    ;;
  down)
    "${compose[@]}" down
    ;;
  status)
    "${compose[@]}" ps
    if nc -z -w 2 127.0.0.1 64738; then echo "port 64738/tcp: open"; else echo "port 64738/tcp: closed"; fi
    ;;
  password)
    grep '^MUMBLE_CONFIG_SERVERPASSWORD=' "${env_file}" | cut -d= -f2-
    ;;
  setup)
    python3 -c 'import ctypes.util, sys; sys.exit(0 if ctypes.util.find_library("opus") else 1)' \
      || { echo "libopus not found: brew install opus" >&2; exit 1; }
    [[ -x "${venv}/bin/python" ]] || python3 -m venv "${venv}"
    "${venv}/bin/pip" install -q -r "${here}/requirements.txt"
    # pymumble pins protobuf==3.20.3; its dependencies are in requirements.txt
    "${venv}/bin/pip" install -q --no-deps "pymumble @ git+https://github.com/azlux/pymumble@8755c7d"
    ;;
  bridge)
    shift
    exec "${venv}/bin/python" -I "${here}/desk_bridge.py" "$@"
    ;;
  mute)
    mkdir -p "$(dirname "${mute_file}")" && touch "${mute_file}" && echo "muted: the desk radio does not transmit"
    ;;
  unmute)
    rm -f "${mute_file}" && echo "unmuted"
    ;;
  *)
    echo "usage: $0 up | down | status | password | setup | bridge [args] | mute | unmute" >&2
    exit 2
    ;;
esac
