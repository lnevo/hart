#!/usr/bin/env bash
# Moved to jmri/build/schematic/build_panels.sh (W4, wiki/decisions/ADR-044-platform-domains.md); this wrapper keeps the old path working for one release.
# -h or --help prints the moved script's header and runs nothing.
NEW="$(cd "$(dirname "$0")/../.." && pwd)/jmri/build/schematic/build_panels.sh"
[[ "${1:-}" != -h && "${1:-}" != --help ]] || { awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "$NEW"; exit 0; }
exec "$NEW" "$@"
