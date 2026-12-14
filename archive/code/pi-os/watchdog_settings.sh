#!/usr/bin/env bash
# Write the Pi's /etc/default/wifi-watchdog from tools/env/hart.env (ruling R26 keeps LAN addresses out of the repo).
#
#   archive/code/pi-os/watchdog_settings.sh OUT    (build_image.sh runs it into the stage's rootfs)
#
# HART_PI_WIFI_GW is the house router, HART_PI_WIFI_ALT the hosts tried when it does not answer (space separated).
# A value that is unset or not an IPv4 address is left out with a warning; wifi-watchdog then falls back to the
# default route's gateway and skips the alternate checks.
set -euo pipefail
[[ $# -eq 1 ]] || { echo "usage: watchdog_settings.sh OUT" >&2; exit 64; }
out="$1"
# shellcheck disable=SC1091
source "$(cd "$(dirname "$0")" && pwd)/../../env/load_env.sh"

ipv4() { [[ "$1" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; }
gw="${HART_PI_WIFI_GW:-}"
if [[ -n "$gw" ]] && ! ipv4 "$gw"; then
  echo "watchdog_settings.sh: HART_PI_WIFI_GW is not an IPv4 address; left out" >&2
  gw=""
fi
[[ -n "$gw" ]] || echo "watchdog_settings.sh: no HART_PI_WIFI_GW in tools/env/hart.env: the watchdog uses the default route" >&2
alt=()
for h in ${HART_PI_WIFI_ALT:-}; do
  if ipv4 "$h"; then alt+=("$h"); else echo "watchdog_settings.sh: HART_PI_WIFI_ALT entry is not an IPv4 address; left out" >&2; fi
done
[[ ${#alt[@]} -gt 0 ]] || echo "watchdog_settings.sh: no HART_PI_WIFI_ALT in tools/env/hart.env: the watchdog checks only the router" >&2

mkdir -p "$(dirname "$out")"
{
  echo "# wifi-watchdog settings, written by archive/code/pi-os/watchdog_settings.sh from tools/env/hart.env"
  [[ -z "$gw" ]] || echo "GW=$gw"
  [[ ${#alt[@]} -eq 0 ]] || echo "ALT=\"${alt[*]}\""
} > "$out"
