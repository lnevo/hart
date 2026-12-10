#!/usr/bin/env bash
# Moved to cats/scripts/install_into_jmri.sh (W4, wiki/decisions/ADR-044-platform-domains.md); this wrapper keeps the old path working for one release.
exec "$(cd "$(dirname "$0")/../.." && pwd)/cats/scripts/install_into_jmri.sh" "$@"
