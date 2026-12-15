#!/bin/bash
# Shell test for www/scripts/desk_tick.sh (D1215-10cf): run it with `bash www/scripts/tests/desk_tick_test.sh`.
# Uses a scratch HART_DESK_DIR and fake tick.sh files; never touches the real desk folder.
HERE="$(cd "$(dirname "$0")" && pwd)"
TICK_HELPER="$HERE/../desk_tick.sh"
T="$(mktemp -d)"
export HART_DESK_DIR="$T/desk"
D="$HART_DESK_DIR"
fails=0
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: got '$2', want '$3'"; fails=$((fails+1)); fi; }
old() { touch -t 202001010000 "$D/changes.txt"; }
run() { bash "$TICK_HELPER"; }

run; check "no desk dir: nothing made" "$(ls -A "$T")" ""
mkdir -p "$D"
printf '#!/bin/bash\necho changed a\necho b\n' >"$D/tick.sh"
run; check "tick.sh not executable: nothing made" "$(ls -A "$D")" "tick.sh"
chmod +x "$D/tick.sh"
run
check "output appended after an HH:MM header" "$(sed -n 1p "$D/changes.txt" | grep -cE '^[0-9]{2}:[0-9]{2}$')/$(sed -n '2,$p' "$D/changes.txt" | tr '\n' ,)" "1/changed a,b,"
check "lock cleaned up" "$(ls -A "$D" | tr '\n' ,)" "changes.txt,tick.sh,"
run; check "15-minute gate: second run adds nothing" "$(wc -l <"$D/changes.txt" | tr -d ' ')" "3"
old; printf '#!/bin/bash\necho " NO CHANGE "\n' >"$D/tick.sh"
run
check "NO CHANGE appends nothing" "$(wc -l <"$D/changes.txt" | tr -d ' ')" "3"
check "NO CHANGE still touches the file" "$(find "$D/changes.txt" -mmin -1 | wc -l | tr -d ' ')" "1"
old; printf '#!/bin/bash\necho again\n' >"$D/tick.sh"
mkdir "$D/.tick.lock"; echo 99999 >"$D/.tick.lock/pid"
run; check "stale lock (dead PID) is cleared and the run goes" "$(tail -1 "$D/changes.txt")" "again"
old; mkdir "$D/.tick.lock"; echo $$ >"$D/.tick.lock/pid"
run; check "live lock: run skipped" "$(tail -1 "$D/changes.txt")" "again"
rm -rf "$D/.tick.lock" "$D/changes.txt"
run; check "missing changes.txt: runs and creates it" "$(tail -1 "$D/changes.txt")" "again"

rm -rf "$T"
[ "$fails" -eq 0 ] && echo "all passed" || { echo "$fails failed"; exit 1; }
