"""PostToolUse on AskUserQuestion: owner picks get a D-id (decision 4 of archive/history/wiki/projects/housekeeping-rest.md)."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402


def main() -> int:
    raw = sys.stdin.read()
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd())
    try:
        hartlib.root.use("factory/agent", root=project)
        return int(importlib.import_module("decisions_pick").hook(raw))
    # why: a recorder, not a guard: the owner's answer has already reached the session, so a failure only reports
    except (OSError, ValueError, ImportError, AttributeError, KeyError, TypeError, RuntimeError) as err:
        print(f"owner_picks: no D-id recorded ({type(err).__name__}: {err})", file=sys.stderr)
        return 0


if __name__ == "__main__":
    sys.exit(main())
