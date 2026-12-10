#!/usr/bin/env bash
# Moved to ops/hart-ops/bin/rebuild_publications.sh (W4, wiki/decisions/ADR-044-platform-domains.md); this wrapper keeps the old path working for one release.
exec "$(cd "$(dirname "$0")/../.." && pwd)/ops/hart-ops/bin/rebuild_publications.sh" "$@"
