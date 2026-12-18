#!/usr/bin/env bash
# Exit 0 when FILE is a finished STS database dump: a regular file, a whole gzip stream, and the
# "-- Dump completed" trailer that pi_sts_pull_backups.sh requires. Used by that script, by
# pi_sts_update.sh and by ops/hart-ops/sts/sts_push.py.
# Usage: sts_dump_ok.sh FILE
set -euo pipefail
f="${1:?usage: sts_dump_ok.sh FILE}"
[[ -f "$f" ]] || exit 1
gzip -t "$f" 2>/dev/null || exit 1
last="$(gzip -dc "$f" 2>/dev/null | tail -n 1)" || exit 1
grep -q '^-- Dump completed' <<<"$last"
