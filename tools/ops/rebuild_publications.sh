#!/usr/bin/env bash
# Moved to ops/hart-ops/bin/rebuild_publications.sh (W4, wiki/decisions/ADR-044-platform-domains.md); this wrapper keeps the old path working for one release.
# -h or --help prints the moved script's header and runs nothing.
NEW="$(cd "$(dirname "$0")/../.." && pwd)/ops/hart-ops/bin/rebuild_publications.sh"
[[ "${1:-}" != -h && "${1:-}" != --help ]] || { awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "$NEW"; exit 0; }
exec "$NEW" "$@"
