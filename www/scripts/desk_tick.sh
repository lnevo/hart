#!/bin/bash
# Optional desk snapshot for the portal's minute cron (D1215-10cf). The desk's own script, tick.sh, is private and
# untracked; this helper only runs it when it exists, at most every 15 minutes, and files its output in changes.txt.
# deploy_hartrailroad.sh --portal starts this detached and ignores its exit. HART_DESK_DIR overrides the desk folder.
# bash 3.2 compatible (macOS /bin/bash).
DESK="${HART_DESK_DIR:-$HOME/.cache/hart/desk}"
TICK="$DESK/tick.sh"
OUT="$DESK/changes.txt"
LOCK="$DESK/.tick.lock"

[ -x "$TICK" ] || exit 0
# Gate: a changes.txt touched in the last 15 minutes means nothing to do this minute.
if [ -f "$OUT" ] && [ -n "$(find "$OUT" -mmin -15 2>/dev/null)" ]; then exit 0; fi

# No-clobber lock: mkdir wins once. A lock whose PID is gone, or older than 30 minutes, is stale and cleared.
if ! mkdir "$LOCK" 2>/dev/null; then
  holder="$(cat "$LOCK/pid" 2>/dev/null)"
  if [ -n "$holder" ] && kill -0 "$holder" 2>/dev/null && [ -z "$(find "$LOCK" -mmin +30 2>/dev/null)" ]; then exit 0; fi
  rm -rf "$LOCK"
  mkdir "$LOCK" 2>/dev/null || exit 0
fi
echo $$ >"$LOCK/pid"
trap 'rm -rf "$LOCK"' EXIT

text="$("$TICK" 2>/dev/null </dev/null)" || true
# NO CHANGE (trimmed) appends nothing; any other output gets an HH:MM header line first.
trimmed="$(printf '%s' "$text" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
if [ -n "$trimmed" ] && [ "$trimmed" != "NO CHANGE" ]; then
  { date +%H:%M; printf '%s\n' "$text"; } >>"$OUT"
fi
# Touch either way, after the run, so the gate holds.
touch "$OUT"
exit 0
