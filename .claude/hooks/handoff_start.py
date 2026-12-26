#!/usr/bin/env hart-python

import json
import os
import subprocess
import sys
from pathlib import Path

TIMEOUT = 10


def run() -> int:
    sys.stdin.read()
    tool = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()) / "factory/agent/handoff.py"
    try:
        done = subprocess.run(
            [sys.executable, str(tool), "take"], capture_output=True, text=True, timeout=TIMEOUT, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return 0
    if done.returncode == 0 and done.stdout.strip():
        print(
            json.dumps(
                {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": done.stdout.strip()}}
            )
        )
    return 0


def main() -> int:
    try:
        run()
        import block_log  # why: the log is trimmed once per session start, never on a tool call

        block_log.prune()
    except Exception:  # noqa: BLE001  # why: a start-up hook never stops a session and prints nothing on failure
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
