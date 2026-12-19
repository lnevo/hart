#!/usr/bin/env hart-python
"""SessionStart hook: give the session the hand-off filed for its name and mark it read.

Runs `factory/agent/handoff.py take`, which reads the session's registry name. The sender sees the read mark with
`make handoff-status`. No name or no hand-off prints nothing. Any error is one line on stderr and exit 0: the hook
never stops a session from starting.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

TIMEOUT = 10


def main() -> int:
    sys.stdin.read()
    tool = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()) / "factory/agent/handoff.py"
    try:
        done = subprocess.run([sys.executable, str(tool), "take"], capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError) as err:
        print(f"handoff_start: {err}", file=sys.stderr)
        return 0
    if done.returncode != 0:
        print(f"handoff_start: {done.stderr.strip()[-200:]}", file=sys.stderr)
    elif done.stdout.strip():
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": done.stdout.strip()}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
