"""UserPromptSubmit: the clock line, then eta.py's passed-ETA reminder (wiki/projects/process-reset.md)."""

from __future__ import annotations

import importlib.util
import os
import sys
from datetime import datetime
from pathlib import Path


def clock_line(now: datetime | None = None) -> str:
    # why: a session has no clock of its own and stamped times hours off (owner D1214-67c2)
    return (now or datetime.now()).astimezone().strftime("Now: %a %Y-%m-%d %H:%M %Z")


def main() -> int:
    sys.stdin.read()
    print(clock_line(), flush=True)
    tool = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()) / "factory/agent/eta.py"
    try:
        spec = importlib.util.spec_from_file_location("hart_eta_nudge", tool)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        return int(module.nudge())
    except Exception as err:  # why: a reminder never stops the owner's prompt; the error shows in the hook log
        print(f"eta_nudge: no reminder ({type(err).__name__}: {err})", file=sys.stderr)
        return 0


if __name__ == "__main__":
    sys.exit(main())
