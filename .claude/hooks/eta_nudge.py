"""UserPromptSubmit: the clock line (owner D1214-67c2); worktree_sweep.py imports clock_line for session start."""

from __future__ import annotations

import sys
from datetime import datetime


def clock_line(now: datetime | None = None) -> str:
    # why: a session has no clock of its own and stamped times hours off (owner D1214-67c2)
    return (now or datetime.now()).astimezone().strftime("Now: %a %Y-%m-%d %H:%M %Z")


def main() -> int:
    sys.stdin.read()
    print(clock_line(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
