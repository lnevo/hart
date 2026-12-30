#!/usr/bin/env bash
# The remote dispatcher's Mumble server on the Pi and desk bridge on the Mac (wiki/projects/remote-dispatch.md).
# The server is the Pi's mumble-server service: up and down start and stop it over ssh, until the Pi's next boot.
# Usage: mumble.sh up | down | status | password | setup | bridge [args] | mute | unmute
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
env_file="${HOME}/.config/hart/mumble.env"
venv="${HOME}/.local/share/hart/mumble-bridge/.venv"
mute_file="${HOME}/.config/hart/mumble-mute"
source "${here}/../../../env/load_env.sh"
on_pi=(ssh -o BatchMode=yes -o ConnectTimeout=10 "${HART_PI_SSH}")

case "${1:-status}" in
  up)
    "${here}/../../operating.sh" guard "starting Mumble on the Pi" || exit $?
    "${on_pi[@]}" sudo -n systemctl start mumble-server
    ;;
  down)
    "${here}/../../operating.sh" guard "stopping Mumble on the Pi" || exit $?
    "${on_pi[@]}" sudo -n systemctl stop mumble-server
    ;;
  status)
    echo "mumble-server on the Pi: $("${on_pi[@]}" systemctl is-active mumble-server || true)"
    if nc -z -w 2 "${HART_PI_WEB_HOST}" 64738; then echo "port 64738/tcp: open"; else echo "port 64738/tcp: closed"; fi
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
    exec "${venv}/bin/python" -I "${here}/desk_bridge.py" --server "${HART_PI_WEB_HOST}" "$@"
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
