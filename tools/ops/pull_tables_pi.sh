#!/usr/bin/env bash
# Moved to jmri/scripts/pull_tables_pi.sh (W4, wiki/decisions/ADR-044-platform-domains.md); this wrapper keeps the old path working for one release.
exec "$(cd "$(dirname "$0")/../.." && pwd)/jmri/scripts/pull_tables_pi.sh" "$@"
