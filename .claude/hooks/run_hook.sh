#!/bin/sh
# Runs a hook of .claude/hooks with Python 3.11 or newer: run_hook.sh <hook>.py [args].
#
# Claude Code treats a hook that cannot load (exit 1) as non-blocking, and the hooks do not load on
# Python 3.9 (macOS's /usr/bin/python3), so a guard run there would let every command through. This file
# is POSIX sh so that it runs whatever Python is installed. It tries, in order: python3 on PATH, then
# /opt/homebrew/bin/python3 (HART_HOOK_BREW_PYTHON names another path, for the tests), then python3.13,
# python3.12 and python3.11 on PATH, and runs the hook with the first that is 3.11 or newer.
# With none found a guard (GUARDS) exits 2, which blocks the call; any other hook reports it and exits 0.

GUARDS="main_guard.py edit_guard.py subagent_guard.py"
hook=$1
case $0 in
*/*) here=${0%/*} ;;
*) here=. ;;
esac
here=$(CDPATH= cd -- "$here" && pwd) || exit 2

case $hook in
"" | */* | .*)
    echo "run_hook.sh: no hook named (got '$hook'); give a file name in .claude/hooks" >&2
    exit 2
    ;;
esac
if [ ! -f "$here/$hook" ]; then
    echo "run_hook.sh: $here/$hook does not exist" >&2
    exit 2
fi
shift

new_enough() {
    "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1
}

for py in python3 "${HART_HOOK_BREW_PYTHON:-/opt/homebrew/bin/python3}" python3.13 python3.12 python3.11; do
    if command -v "$py" >/dev/null 2>&1 && new_enough "$py"; then
        exec "$py" "$here/$hook" "$@"
    fi
done

why="$hook needs Python 3.11 or newer: install it or put it first on PATH"
for guard in $GUARDS; do
    if [ "$hook" = "$guard" ]; then
        echo "BLOCKED: $why. The guard does not run on an older Python, so every call it checks is blocked." >&2
        exit 2
    fi
done
echo "$why. The hook did not run." >&2
printf '{"systemMessage": "%s. The hook did not run."}\n' "$why"
exit 0
