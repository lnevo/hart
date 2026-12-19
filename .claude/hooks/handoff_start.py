#!/usr/bin/env hart-python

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
        done = subprocess.run(
            [sys.executable, str(tool), "take"], capture_output=True, text=True, timeout=TIMEOUT, check=False
        )
    except (OSError, subprocess.SubprocessError) as err:
        print(f"handoff_start: {err}", file=sys.stderr)
        return 0
    if done.returncode != 0:
        print(f"handoff_start: {done.stderr.strip()[-200:]}", file=sys.stderr)
    elif done.stdout.strip():
        print(
            json.dumps(
                {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": done.stdout.strip()}}
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
